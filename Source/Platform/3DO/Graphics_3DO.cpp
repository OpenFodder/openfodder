#include "stdafx.hpp"
#include "Graphics_3DO.hpp"
#include "ILBM.hpp"
#include "MapTileDrawing.hpp"

namespace {

BriefingBitmap ReadPlanarRegion(const sImage& pImage, SDL_Rect pRegion) {
	constexpr int stride = 40;
	const int planeSize = stride * pImage.mDimension.mHeight;
	BriefingBitmap bitmap{pRegion.w, pRegion.h, {}};
	bitmap.mPixels.reserve(pRegion.w * pRegion.h);
	for (int y = pRegion.y; y < pRegion.y + pRegion.h; ++y) {
		for (int x = pRegion.x; x < pRegion.x + pRegion.w; ++x) {
			uint8 color = 0;
			for (int plane = 0; plane < 8; ++plane) {
				const auto byte = (*pImage.mData)[plane * planeSize + y * stride + x / 8];
				color |= ((byte >> (7 - x % 8)) & 1) << plane;
			}
			bitmap.mPixels.push_back(color);
		}
	}
	return bitmap;
}

}

bool cGraphics_3DO::LoadMapGraphics(cResources&, const cMapData&, const MapGraphicsAssets& pAssets) {
	auto art = LoadMapArt(pAssets);
	if (art.mTiles.empty()) {
		g_Debugger->Error("Could not load " + mGame.mVersionCurrent->mShortName + " graphics for " + pAssets.mBaseFilename + ".");
		return false;
	}
	LoadIndexedMapGraphics(std::move(art));
	return true;
}

IndexedMapArt cGraphics_3DO::LoadMapArt(const MapGraphicsAssets& pAssets) const {
	constexpr size_t tileBytes = MapTileDrawing::TileSize * MapTileDrawing::TileSize;
	const auto base = mResources.fileGet(pAssets.mBaseFilename);
	const auto sub = mResources.fileGet(pAssets.mSubFilename);
	if (base->size() != MapSubBankFirstTile * tileBytes || sub->empty() || sub->size() > (MapTileRuleCount - MapSubBankFirstTile) * tileBytes ||
		sub->size() % tileBytes)
		return {};

	IndexedMapArt art;
	art.mArmy = LoadSheet(pAssets.mArmySheet + ".lbm", 336);
	art.mCopt = LoadSheet(pAssets.mHelicopterSheet + ".lbm", 337);
	if (art.mArmy.mData->empty() || art.mCopt.mData->empty())
		return {};

	art.mTiles.reserve(base->size() + sub->size());
	art.mTiles.insert(art.mTiles.end(), base->begin(), base->end());
	art.mTiles.insert(art.mTiles.end(), sub->begin(), sub->end());
	// Coded 8-bit tiles pack the brightness multiplier above the palette index.
	// The disc's ILBM palette lists all eight shades of each color together.
	for (auto& pixel : art.mTiles)
		pixel = static_cast<uint8>((pixel << 3) | (pixel >> 5));
	return art;
}

void cGraphics_3DO::LoadUiSprites() {
    if (!mImagePStuff.mData->empty())
        return;

    mImagePStuff = LoadSheet("PSSTUFF.LBM", 256);
    auto* pixels = CacheSpriteSheet(mImagePStuff);
    if (!pixels) {
        mImagePStuff = {};
        return;
    }

    std::array<cPalette, 256> palette{};
    RemapIndexedPalette(mImagePStuff.mPalette, palette.data(), mUiColors.size() + 1, {pixels});
    std::copy_n(palette.begin() + 1, mUiColors.size(), mUiColors.begin());
    for (auto& pixel : *pixels)
        if (pixel)
            pixel += UiColorStart - 1;
}

void cGraphics_3DO::PaletteSet(cSurface* pTarget) {
    cGraphics_Amiga::PaletteSet(pTarget);
    if (!mImagePStuff.mData->empty())
        (pTarget ? pTarget : mSurface)->paletteSet(mUiColors.data(), UiColorStart, static_cast<uint32>(mUiColors.size()));
}

BriefingObjectivesLayout cGraphics_3DO::GetBriefingObjectivesLayout() const {
    return {{320, 240}, 40, 42, 39};
}

ConsoleBriefingArt cGraphics_3DO::LoadConsoleBriefingArt(eTileTypes pTileset) const {
	const char* terrain[] = {"jun", "des", "ice", "mor", "int"};
	if (static_cast<size_t>(pTileset) >= std::size(terrain))
		return {};
	const std::string name = terrain[pTileset];
	const auto landscape = LoadSheet(name + "play.lbm", 300);
	const auto helicopter = LoadSheet(name + "heli.lbm", 34);
	if (landscape.mData->empty() || helicopter.mData->empty())
		return {};

	ConsoleBriefingArt art;
	art.mScreenSize = GetBriefingObjectivesLayout().mScreenSize;
	art.mCaptionY = 216;
	// The foreground ends on the same scanline as the main landscape.
	art.mLayers = {{
		{ReadPlanarRegion(landscape, {0, 0, 320, 64}), 24},
		{ReadPlanarRegion(landscape, {0, 176, 320, 74}), 44},
		{ReadPlanarRegion(landscape, {0, 65, 320, 111}), 84},
		{ReadPlanarRegion(landscape, {0, 252, 320, 48}), 147}
	}};
	for (int i = 0; i < 4; ++i)
		art.mHelicopter[i] = ReadPlanarRegion(helicopter, {64 * i, 0, 64, 34});

	constexpr int helicopterPalette = 208;
	constexpr int fontPalette = 239;
	cGraphics::RemapIndexedPalette(landscape.mPalette, art.mPalette.data(), helicopterPalette,
		{&art.mLayers[0].mBitmap.mPixels, &art.mLayers[1].mBitmap.mPixels,
		 &art.mLayers[2].mBitmap.mPixels, &art.mLayers[3].mBitmap.mPixels});
	cGraphics::RemapIndexedPalette(helicopter.mPalette, art.mPalette.data() + helicopterPalette,
		fontPalette - helicopterPalette,
		{&art.mHelicopter[0].mPixels, &art.mHelicopter[1].mPixels,
		 &art.mHelicopter[2].mPixels, &art.mHelicopter[3].mPixels});
	for (auto& frame : art.mHelicopter)
		for (auto& pixel : frame.mPixels)
			if (pixel)
				pixel += helicopterPalette;

	LoadBriefingFont(art);
	return art;
}

void cGraphics_3DO::LoadBriefingFont(ConsoleBriefingFont& art) const {
	const auto fonts = LoadSheet("PSSTUFF.LBM", 256);
	if (fonts.mData->empty())
		return;
	constexpr int fontPalette = 239;
	const auto fontGlyph = [&](auto& font, unsigned char character, SDL_Rect region, int advance) {
		auto bitmap = ReadPlanarRegion(fonts, region);
		for (size_t i = 0; i < bitmap.mPixels.size(); ++i) {
			auto& pixel = bitmap.mPixels[i];
			const int shade = fonts.mPalette[pixel].mRed;
			pixel = shade ? static_cast<uint8>(fontPalette + shade / 4) : 0;
		}
		font[character] = {std::move(bitmap), advance};
	};
	for (int i = 0; i < 16; ++i) {
		auto& shade = art.mPalette[fontPalette + i];
		shade.mRed = shade.mGreen = shade.mBlue = 4 * i + 3;
	}
	// The disc executable's helicopter and hill font advance tables.
	constexpr int largeWidths[] = {
		15, 14, 13, 14, 12, 12, 14, 14, 8, 13, 15, 12, 16, 14, 15, 14, 15, 15, 12, 14, 16, 14, 16, 14, 14, 12,
		11, 8, 13, 8, 10, 9, 10, 9, 10, 10};
	constexpr int smallWidths[] = {
		8, 8, 8, 8, 8, 8, 8, 8, 3, 7, 8, 8, 10, 8, 8, 8, 8, 8, 8, 9, 8, 8, 10, 8, 9, 7,
		8, 4, 8, 8, 8, 8, 8, 8, 8, 8};
	for (int i = 0; i < static_cast<int>(std::size(largeWidths)); ++i) {
		const unsigned char ch = i < 26 ? 'A' + i : '0' + i - 26;
		const int column = i < 20 ? i : i - 20 + (i >= 26);
		fontGlyph(art.mLarge, ch, {16 * column, i < 20 ? 202 : 222, 16, 16}, largeWidths[i]);
		fontGlyph(art.mSmall, ch, {144 + 16 * (i % 11), 160 + 6 * (i / 11), 16, 6}, smallWidths[i]);
	}
	fontGlyph(art.mLarge, '\'', {288, 222, 16, 16}, 7);
	art.mLarge[' '].mAdvance = 8;
	art.mSmall[' '].mAdvance = 6;
}

std::optional<ConsoleServiceArt> cGraphics_3DO::LoadConsoleServiceArt(ServiceScreen pScreen) const {
	const auto decorations = LoadSheet("MORPHBIG.LBM", 336);
	const auto font = LoadSheet("RANKFONT.LBM", 256);
	if (decorations.mData->empty() || font.mData->empty())
		return ConsoleServiceArt{};

	const bool promotions = pScreen == ServiceScreen::Promotions;
	ConsoleServiceArt art;
	art.mScreenSize = {320, 240};
	std::copy(std::begin(font.mPalette), std::end(font.mPalette), art.mPalette.begin());
	art.mHeading = ReadPlanarRegion(font, {0, promotions ? 186 : 214, 215, 28});
	art.mDecoration = ReadPlanarRegion(decorations, {promotions ? 240 : 0, 0, 80, 144});
	art.mNameplate = ReadPlanarRegion(font, {112, 18, 152, 22});
	art.mRankOffset = 10;

	const auto setGlyph = [&](auto& glyph, SDL_Rect region) {
		glyph.mBitmap = ReadPlanarRegion(font, region);
		int columns = 0;
		for (int y = 0; y < region.h; ++y)
			for (int x = 0; x < region.w; ++x)
				if (glyph.mBitmap.mPixels[y * region.w + x])
					columns = std::max(columns, x + 1);
		glyph.mAdvance = columns + 1;
	};
	for (int i = 0; i < 26; ++i) {
		const int lower = i + 26;
		setGlyph(art.mNames['A' + i], {16 * (i % 20), i < 20 ? 40 : 51, 16, 11});
		setGlyph(art.mMission['A' + i], {16 * (i % 20), 63 + 15 * (i / 20), 16, 13});
		setGlyph(art.mMission['a' + i], {16 * (lower % 20), 63 + 15 * (lower / 20), 16, 13});
	}
	for (int i = 0; i < 10; ++i)
		setGlyph(art.mMission['0' + i], {16 * (i < 8 ? 12 + i : i - 1), i < 8 ? 93 : 170, 16, 13});
	art.mMission[' '].mAdvance = 8;
	for (int i = 0; i < static_cast<int>(art.mRanks.size()); ++i)
		art.mRanks[i] = ReadPlanarRegion(font, {16 * i, 0, 16, 17});
	return art;
}

ConsoleRecruitmentArt cGraphics_3DO::LoadRecruitmentArt() const {
	const auto sheet = LoadSheet("HILLS.LBM", 256);
	if (sheet.mData->empty())
		return {};

	ConsoleRecruitmentArt art;
	art.mScreenSize = {320, 240};
	art.mWidth = 272;
	art.mHeight = 184;
	std::copy(std::begin(sheet.mPalette), std::end(sheet.mPalette), art.mPalette.begin());
	const auto copy = [&](const sImage& image, int x, int y, int width, int height, const uint8* lookup = nullptr) {
		constexpr int stride = 40;
		constexpr int planeSize = stride * 256;
		for (int row = y; row < y + height; ++row) {
			for (int column = x; column < x + width; ++column) {
				uint8 pixel = 0;
				for (int plane = 0; plane < 8; ++plane) {
					const auto byte = (*image.mData)[plane * planeSize + row * stride + column / 8];
					pixel |= ((byte >> (7 - column % 8)) & 1) << plane;
				}
				art.mPixels.push_back(lookup ? lookup[pixel] : pixel);
			}
		}
	};
	copy(sheet, 48, 29, art.mWidth, art.mHeight);
	for (int group = 0; group < 8; ++group)
		for (int frame = 0; frame < 3; ++frame)
			copy(sheet, frame * 16, 15 + group * 13, 16, 13);

	art.mHillAtlas = art.mPixels.size();
	copy(sheet, 0, 0, 320, 256);
	const auto registerFrames = [&](int type, int count) {
		const auto* frames = mSpriteSheetTypes_Recruit_Amiga[type];
		for (int frame = 0; frame < count; ++frame) {
			const auto& sprite = frames[frame];
			art.mGuiFrames[type].push_back({(sprite.mLoadOffset % 40) * 8, sprite.mLoadOffset / 40,
			                               (sprite.mColCount - 1) * 16, sprite.mRowCount});
		}
	};
	registerFrames(0x0D, 36); // Recruitment alphabet and digits.
	registerFrames(0x0E, 1);  // Colon.
	registerFrames(0x11, 1);  // Disk artwork.
	registerFrames(0x16, 1);  // Load.
	registerFrames(0x17, 2);  // Save and unavailable save.
	registerFrames(0x12, 3); // Foreground overlaps on the recruit path.
	registerFrames(0x13, 12); // Recruitment officer animation.
	std::copy(art.mGuiFrames[0x12].begin(), art.mGuiFrames[0x12].end(), art.mForeground.begin());
	art.mTruck = art.mGuiFrames[0x13];
	for (size_t i = 0; i < art.mGraves.size(); ++i)
		art.mGraves[i] = {48 + 16 * static_cast<int>(i), 14, 16, 13};
	art.mShowDiskIcons = true;

	const auto sidebar = LoadSheet("PSSTUFF.LBM", 256);
	if (!sidebar.mData->empty()) {
		std::array<uint8, 256> lookup{};
		std::array<bool, 256> occupied{};
		for (const auto pixel : art.mPixels)
			occupied[pixel] = true;
		occupied[0] = true;
		for (int color = 1; color < 256; ++color) {
			const auto& expected = sidebar.mPalette[color];
			int nearest = 1;
			int best = 3 * 64 * 64;
			int vacant = 0;
			for (int candidate = 1; candidate < 256; ++candidate) {
				if (!occupied[candidate]) {
					if (!vacant)
						vacant = candidate;
					continue;
				}
				const auto& rgb = art.mPalette[candidate];
				const int red = expected.mRed - rgb.mRed;
				const int green = expected.mGreen - rgb.mGreen;
				const int blue = expected.mBlue - rgb.mBlue;
				const int distance = red * red + green * green + blue * blue;
				if (distance < best) {
					best = distance;
					nearest = candidate;
				}
			}
			if (best && vacant) {
				art.mPalette[vacant] = expected;
				occupied[vacant] = true;
				nearest = vacant;
			}
			lookup[color] = static_cast<uint8>(nearest);
		}
		art.mSidebarAtlas = art.mPixels.size();
		art.mUsePStuffLayout = true;
		copy(sidebar, 0, 0, 320, 256, lookup.data());
	}
	return art;
}

std::unique_ptr<SDL_Surface, decltype(&SDL_DestroySurface)> cGraphics_3DO::LoadCel(const std::string& pFilename) const {
	using Surface = std::unique_ptr<SDL_Surface, decltype(&SDL_DestroySurface)>;
	const auto file = mResources.fileGet(pFilename);
	const auto* header = file->data();
	constexpr size_t ccbSize = 80;
	constexpr size_t chunkHeaderSize = 8;
	if (file->size() < ccbSize + chunkHeaderSize ||
		std::memcmp(header, "CCB ", 4) != 0 || readBEDWord(header + 4) != ccbSize)
		return Surface(nullptr, SDL_DestroySurface);

	const auto flags = readBEDWord(header + 12);
	constexpr uint32 packed = 1 << 9;
	constexpr uint32 preambleInCCB = 1 << 22;
	const auto width = readBEDWord(header + 72);
	const auto height = readBEDWord(header + 76);
	if (!(flags & packed) || !width || width > 320 || !height || height > 240)
		return Surface(nullptr, SDL_DestroySurface);

	const auto* chunk = header + ccbSize;
	const auto chunkSize = readBEDWord(chunk + 4);
	const size_t inlinePreambleSize = flags & preambleInCCB ? 0 : 4;
	if (std::memcmp(chunk, "PDAT", 4) != 0 ||
		chunkSize < chunkHeaderSize + inlinePreambleSize || chunkSize > file->size() - ccbSize)
		return Surface(nullptr, SDL_DestroySurface);
	const auto* source = chunk + chunkHeaderSize;
	const auto preamble = readBEDWord(inlinePreambleSize ? source : header + 64);
	// Bit 4 selects uncoded pixels and the low three bits select 16-bit RGB555.
	if ((preamble & 0x17) != 0x16 || ((preamble >> 6) & 0x3ff) + 1 != height)
		return Surface(nullptr, SDL_DestroySurface);

	Surface image(SDL_CreateSurface(width, height, SDL_PIXELFORMAT_XRGB1555), SDL_DestroySurface);
	if (!image)
		return image;

	const auto* row = source + inlinePreambleSize;
	const auto* end = chunk + chunkSize;
	for (uint32 y = 0; y < height; ++y) {
		if (end - row < 2)
			return Surface(nullptr, SDL_DestroySurface);
		// Packed 16-bit rows store the distance to the next row in words minus two.
		const size_t rowSize = (readBEWord(row) + 2u) * 4u;
		if (rowSize > static_cast<size_t>(end - row))
			return Surface(nullptr, SDL_DestroySurface);
		const auto* next = row + rowSize;
		auto* pixel = reinterpret_cast<uint16*>(static_cast<uint8*>(image->pixels) + y * image->pitch);
		auto* const rowEnd = pixel + width;
		std::fill(pixel, rowEnd, 0);
		for (const auto* cursor = row + 2; cursor < next && pixel < rowEnd;) {
			const uint8 packet = *cursor++;
			const auto type = packet >> 6;
			const auto count = (packet & 63) + 1;
			if (type == 0)
				break;
			const auto bytes = type == 1 ? 2 * count : type == 3 ? 2 : 0;
			if (count > rowEnd - pixel || bytes > next - cursor)
				return Surface(nullptr, SDL_DestroySurface);
			switch (type) {
			case 1:
				for (int x = 0; x < count; ++x)
					pixel[x] = readBEWord(cursor + 2 * x) & 0x7fff;
				break;
			case 3:
				std::fill_n(pixel, count, readBEWord(cursor) & 0x7fff);
				break;
			}
			pixel += count;
			cursor += bytes;
		}
		row = next;
	}
	return image;
}

std::unique_ptr<SDL_Surface, decltype(&SDL_DestroySurface)> cGraphics_3DO::LoadRawScreen(const std::string& pFilename) const {
	using Surface = std::unique_ptr<SDL_Surface, decltype(&SDL_DestroySurface)>;
	const auto file = mResources.fileGet(pFilename);
	constexpr size_t headerSize = 12;
	constexpr int width = 320;
	constexpr int height = 224;
	if (file->size() != headerSize + width * height * sizeof(uint16) ||
		std::memcmp(file->data(), "RAW RGB ", 8) != 0 ||
		readBEWord(file->data() + 8) != width || readBEWord(file->data() + 10) != height)
		return Surface(nullptr, SDL_DestroySurface);

	Surface image(SDL_CreateSurface(width, height, SDL_PIXELFORMAT_XRGB1555), SDL_DestroySurface);
	if (!image)
		return image;

	const auto* source = file->data() + headerSize;
	for (int y = 0; y < height; ++y) {
		auto* row = reinterpret_cast<uint16*>(static_cast<uint8*>(image->pixels) + y * image->pitch);
		for (int x = 0; x < width; ++x) {
			row[x] = readBEWord(source) & 0x7fff;
			source += sizeof(uint16);
		}
	}
	return image;
}

sImage cGraphics_3DO::LoadSheet(const std::string& pFilename, uint16 pHeight) const {
	auto image = ILBM::Decode(*mResources.fileGet(pFilename), ILBM::PalettePrecision::Full);
	if (image.mDimension.mWidth != 320 || image.mDimension.mHeight != pHeight || image.mPlanes != 8)
		return {};
	return image;
}
