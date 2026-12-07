/*
 *  Open Fodder
 *  ---------------
 *
 *  Copyright (C) 2008-2026 Open Fodder
 *
 *  This program is free software; you can redistribute it and/or modify
 *  it under the terms of the GNU General Public License as published by
 *  the Free Software Foundation; either version 3 of the License, or
 *  (at your option) any later version.
 *
 *  This program is distributed in the hope that it will be useful,
 *  but WITHOUT ANY WARRANTY; without even the implied warranty of
 *  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 *  GNU General Public License for more details.
 *
 *  You should have received a copy of the GNU General Public License along
 *  with this program; if not, write to the Free Software Foundation, Inc.,
 *  51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
 *
 */
 
#include "stdafx.hpp"
#include <utility>
#include "FontData_Special.hpp"
#include <numeric>
#include "MapTileDrawing.hpp"
#include <cmath>

void LoadAmigaPalette(cPalette* pDestination, const uint8* pSource, size_t pColors) {
	for (size_t index = 0; index < pColors; ++index) {
		const uint16 color = readBEWord(pSource + index * 2);
		auto& rgb = pDestination[index];
		rgb.mRed = ((color >> 8) & 0xF) << 2;
		rgb.mGreen = ((color >> 4) & 0xF) << 2;
		rgb.mBlue = (color & 0xF) << 2;
	}
}

void sImage::LoadAmigaRgbPalette(const uint8* pSource, size_t pBytes) {
	const size_t colors = std::min(pBytes / 3, std::size(mPalette));
	for (size_t index = 0; index < colors; ++index, pSource += 3) {
		auto& color = mPalette[index];
		color.mRed = (pSource[0] >> 4) << 2;
		color.mGreen = (pSource[1] >> 4) << 2;
		color.mBlue = (pSource[2] >> 4) << 2;
	}
}

cGraphics::cGraphics(cFodder& pGame, SpriteTables pSpriteTables, SidebarLayout pSidebarLayout)
	: mSurface(pGame.mSurface), mGame(pGame), mSpriteTables(pSpriteTables),
	  mSidebarLayout(pSidebarLayout) {
}

cGraphics::SpriteTable cGraphics::GetSpriteTable(eGFX_Types pSheet) const {
	switch (pSheet) {
	case eGFX_IN_GAME: return GameplaySpriteTable();
	case eGFX_FONT: return mSpriteTables.mFont;
	case eGFX_RECRUIT: return mSpriteTables.mRecruitment;
	case eGFX_HILL: return mSpriteTables.mHill;
	case eGFX_BRIEFING: return mSpriteTables.mBriefing;
	case eGFX_SERVICE: return mSpriteTables.mService;
	default:
		std::cout << "Unknown sprite sheet\n";
		exit(1);
	}
}

const sSpriteSheet* cGraphics::GetSpriteFrame(eGFX_Types pSheet, int16 pSpriteType, int16 pFrame) const {
	return &GetSpriteTable(pSheet)[pSpriteType][pFrame];
}

std::string cGraphics::EnsureExtension(const std::string& pFilename, const char* pExtension) const {
	if (pFilename.find('.') != std::string::npos)
		return pFilename;
	return pFilename + pExtension;
}

bool SpriteDraw::ClipRows(int pTop, int pBottom, int pSourceStride) {
	if (mY < pTop) {
		const int skippedRows = pTop - mY;
		if (mRows <= skippedRows)
			return false;

		mSource.mData += skippedRows * pSourceStride;
		mRows -= skippedRows;
		mY = pTop;
	}

	const int rowsBelow = mY + mRows - 1 - pBottom;
	if (rowsBelow > 0) {
		if (mY > pBottom)
			return false;
		mRows -= rowsBelow;
	}
	return true;
}

bool cGraphics::ClipSpriteRows(SpriteDraw& pDraw, int pSourceStride) {
	return pDraw.ClipRows(0, mGame.mWindow->GetScreenSize().getHeight() + 31, pSourceStride);
}

int cGraphics::RoundedRightOverhang(int pPixels) {
	// The original right clip advances to the next 16-pixel group when bit 3 is set.
	return (pPixels & 8) ? (pPixels + 8) & ~15 : pPixels;
}

void cGraphics::DrawVisibleMap() {
	MapTileDrawing::Region region{ *mGame.mMap, mGame.mMapTile_Ptr, mGame.mMapLoaded->getWidth(),
		mGame.getWindowColumns() + 2, mGame.getWindowRows() + 2, {}, {} };
	region.mCrop.mX = mGame.mMapTile_ColumnOffset;
	region.mCrop.mY = mGame.mMapTile_RowOffset;
	DrawMapTiles(region, *mSurface, MapTileDrawing::Pass::Viewport);
	mSurface->Save();
}

void cGraphics::DrawMapOverview(cSurface& pTarget, int pLeftTile, int pTopTile) {
	const int columns = mGame.mMapLoaded->getWidth();
	const int rows = mGame.mMapLoaded->getHeight();
	MapTileDrawing::Region region{ *mGame.mMap, MapTileDrawing::MapHeaderBytes, columns, columns, rows, {}, {} };
	region.mDestination.mX = pLeftTile * MapTileDrawing::TileSize;
	region.mDestination.mY = pTopTile * MapTileDrawing::TileSize;
	pTarget.clearBuffer();
	DrawMapTiles(region, pTarget, MapTileDrawing::Pass::Overview);
	pTarget.Save();
}

void cGraphics::CopySidebarToSurface(int16 pStartY, cSurface* pSurface) {
	cSurface* target = pSurface ? pSurface : mSurface;
	const auto surfaceStride = target->GetWidth();
	if (pStartY < 0 || surfaceStride < 16 + SIDEBAR_WIDTH)
		return;

	const auto& pixels = mGame.mSidebar.FrontPixels();
	const int rowOffset = mSidebarLayout.mShiftSurfaceCopy ? pStartY : 0;
	const int availableRows = static_cast<int>(pixels.size() / SIDEBAR_WIDTH) - rowOffset;
	const int rows = std::min(static_cast<int>(target->GetHeight()) - 17 - pStartY, availableRows);
	if (rows <= 0)
		return;

	const uint8* source = pixels.data() + rowOffset * SIDEBAR_WIDTH;
	uint8* destination = target->GetSurfaceBuffer() + (16 + rowOffset) * surfaceStride + 16;
	for (int row = 0; row < rows; ++row) {
		std::memcpy(destination, source, SIDEBAR_WIDTH);
		destination += surfaceStride;
		source += SIDEBAR_WIDTH;
	}
}

void cGraphics::PrepareRecruitmentScreen() {
	LoadConsoleRecruitmentArt();
	const auto screen = RecruitmentScreenSize();
	if (HasConsoleRecruitmentHud()) {
		mGame.mWindow->SetSceneSize(screen);
	} else {
		mGame.mWindow->SetScreenSize(screen);
		LoadRecruitmentGraphics();
	}
}

void cGraphics::DrawRecruitmentScreen() {
	if (HasConsoleRecruitmentHud()) {
		Recruit_Draw_HomeAway();
	} else if (HasRecruitmentSheet()) {
		Recruit_Draw_Hill();
		mGame.Recruit_Copy_Sprites();
	}
	DrawConsoleRecruitmentBackground();
	PaletteSet();
}

void cGraphics::LoadConsoleRecruitmentArt() {
	mConsoleRecruitment = LoadRecruitmentArt();
	if (!mConsoleRecruitment.mPixels.empty()) {
		const auto palette = mConsoleRecruitment.mPalette;
		RemapIndexedPalette(palette.data(), mConsoleRecruitment.mPalette.data(), 0xB0,
			{&mConsoleRecruitment.mPixels});
	}
}

cDimension cGraphics::RecruitmentScreenSize() const {
	const auto& size = mConsoleRecruitment.mScreenSize;
	if (!size.mWidth)
		return mGame.mVersionCurrent->GetScreenSize();
	return {size.mWidth, std::min<uint32>(size.mHeight, static_cast<uint32>(mSurface->GetHeight() - 16))};
}

void cGraphics::DrawConsoleRecruitmentBackground() {
	const auto& art = mConsoleRecruitment;
	if (art.mPixels.empty())
		return;

	// Use the common Boot Hill coordinates, including the surface border.
	constexpr int left = 64;
	constexpr int top = 40;
	const int stride = static_cast<int>(mSurface->GetWidth());
	const int rows = std::min(art.mHeight, static_cast<int>(mSurface->GetHeight()) - top);
	for (int y = 0; y < rows; ++y) {
		auto* destination = mSurface->GetSurfaceBuffer() + (top + y) * stride + left;
		const auto* source = art.mPixels.data() + y * art.mWidth;
		std::copy_n(source, std::min(art.mWidth, stride - left), destination);
	}
	ApplyConsoleRecruitmentPalette(*mSurface);
}

void cGraphics::ApplyConsoleRecruitmentPalette(cSurface& pTarget) {
	if (mGame.mRecruit_Screen_Active && !mConsoleRecruitment.mPixels.empty())
		pTarget.paletteSet(mConsoleRecruitment.mPalette.data(), 0, 0xB0);
}

bool cGraphics::DrawConsoleRecruitmentActor(int pType, int pFrame, int pX, int pY) {
	const auto& art = mConsoleRecruitment;
	if (art.mPixels.empty())
		return false;
	pX = 48 + (pX - 48) * art.mWidth / 272;
	if (pType == 9 && pFrame >= 0 && static_cast<size_t>(pFrame) < art.mForeground.size()) {
		const auto& region = art.mForeground[pFrame];
		const auto* pixels = art.mPixels.data() + art.mHillAtlas + region.y * 320 + region.x;
		DrawRecruitmentPixels(pixels, 320, region.w, region.h, pX, pY, *mSurface);
		return true;
	}
	if (pType < 0x0a)
		return true;

	using Art = ConsoleRecruitmentArt;
	const int frame = pType - 0x0a;
	const int uniform = frame / 6;
	const bool left = frame % 6 >= 4;
	const int sprite = uniform * 6 + (left ? 3 : 0) + (frame & 1);
	if (sprite >= Art::RecruitFrames)
		return true;
	const auto depth = std::upper_bound(art.mRecruitDepthRows.begin(), art.mRecruitDepthRows.end(), pY)
		- art.mRecruitDepthRows.begin();
	const auto index = depth * Art::RecruitFrames + sprite;
	const auto* pixels = art.mPixels.data() + art.mWidth * art.mHeight + index * Art::RecruitPixels;
	DrawRecruitmentPixels(pixels, Art::RecruitWidth, Art::RecruitWidth, Art::RecruitHeight, pX, pY, *mSurface);
	return true;
}

void cGraphics::DrawRecruitmentPixels(const uint8* pPixels, int pStride, int pWidth, int pHeight,
	                                 int pX, int pY, cSurface& pTarget) const {
	const int stride = static_cast<int>(pTarget.GetWidth());
	const int height = static_cast<int>(pTarget.GetHeight());
	for (int y = 0; y < pHeight; ++y) {
		const int row = pY + 16 + y;
		if (row < 16 || row >= height - 16)
			continue;
		for (int x = 0; x < pWidth; ++x) {
			const int column = pX + 16 + x;
			const auto pixel = pPixels[y * pStride + x];
			if (pixel && column >= 16 && column < stride - 16)
				pTarget.GetSurfaceBuffer()[row * stride + column] = pixel;
		}
	}
}

bool cGraphics::DrawConsoleRecruitmentSprite(eGFX_Types pSheet, int pType, int pFrame,
	                                        int pX, int pY, cSurface* pTarget) {
	const auto& art = mConsoleRecruitment;
	if (!mGame.mRecruit_Screen_Active || !art.mHillAtlas)
		return false;

	SDL_Rect sprite;
	if (pSheet == eGFX_HILL && pType >= 0 && pType < 9) {
		pX = 48 + (pX - 48) * art.mWidth / 272;
		sprite = pFrame >= 0 && static_cast<size_t>(pFrame) < art.mGraveFrames.size()
			? art.mGraveFrames[pFrame][pType] : art.mGraves[pType];
	} else if (pSheet == eGFX_HILL && pType == 0x22 && pFrame >= 0 && static_cast<size_t>(pFrame) < art.mTruck.size()) {
		sprite = art.mTruck[pFrame];
	} else if (pSheet == eGFX_RECRUIT) {
		if (!art.mShowDiskIcons && (pType == 0x11 || pType >= 0x16))
			return true;
		if (pType == 0x0d && pFrame >= 36)
			return true;
		if (mGame.mVersionCurrent->isPC() && (pType == 0x18 || pType == 0x19))
			pType -= 2;
		if (pType < 0 || static_cast<size_t>(pType) >= art.mGuiFrames.size() ||
			pFrame < 0 || static_cast<size_t>(pFrame) >= art.mGuiFrames[pType].size())
			return false;
		sprite = art.mGuiFrames[pType][pFrame];
	} else {
		return false;
	}
	if (!sprite.w || !sprite.h)
		return false;
	const auto* pixels = art.mPixels.data() + art.mHillAtlas + sprite.y * 320 + sprite.x;
	DrawRecruitmentPixels(pixels, 320, sprite.w, sprite.h, pX, pY, pTarget ? *pTarget : *mSurface);
	mGame.mGUI_Draw_LastHeight = std::max<int16>(mGame.mGUI_Draw_LastHeight, sprite.h);
	return true;
}

void cGraphics::DrawSidebarSprite(int16 pSpriteType, size_t pX, size_t pY) {
	const auto target = mGame.mSidebar.DrawDestination(pX, pY);
	if (!target.mPixels)
		return;

	const auto& art = mConsoleRecruitment;
	if (mGame.mRecruit_Screen_Active && art.mSidebarAtlas &&
		pSpriteType >= 0 && static_cast<size_t>(pSpriteType) < std::size(mSpriteSheet_PStuff)) {
		SDL_Rect sprite = art.mSidebarFrames[pSpriteType];
		if (art.mUsePStuffLayout) {
			const auto& original = mSpriteSheet_PStuff[pSpriteType];
			sprite = {original.mX & ~15, original.mY & 0xff, original.mColumns, original.mRows};
		}
		const int x = sprite.x;
		const int y = sprite.y;
		const int width = std::min<int>(sprite.w, SIDEBAR_WIDTH);
		const int rows = std::min(256 - y, SidebarRowsToDraw(target.mCapacity, sprite.h, width, SIDEBAR_WIDTH));
		if (width > 0 && x >= 0 && x + width <= 320) {
			const auto* source = art.mPixels.data() + art.mSidebarAtlas + y * 320 + x;
			for (int row = 0; row < rows; ++row)
				for (int column = 0; column < width; ++column)
					if (const auto pixel = source[row * 320 + column])
						target.mPixels[row * SIDEBAR_WIDTH + column] = pixel;
			return;
		}
	}

	DrawSidebarSpriteToBuffer(pSpriteType, target.mPixels, target.mCapacity);
}

int cGraphics::SidebarRowsToDraw(size_t pCapacity, int pRows, int pRowPixels, int pStride) {
	if (pRows <= 0 || pRowPixels <= 0 || pStride <= 0 || pCapacity < static_cast<size_t>(pRowPixels))
		return 0;

	const size_t availableRows = 1 + (pCapacity - pRowPixels) / pStride;
	return std::min<size_t>(pRows, availableRows);
}

void cGraphics::DrawSidebarBitmap(const BriefingBitmap& pBitmap, uint8* pDestination, size_t pCapacity, int pMaxWidth) {
	if (!pCapacity)
		return;

	// Capacity starts at the draw position and ends at the last full row.
	const int rowWidth = (pCapacity - 1) % SIDEBAR_WIDTH + 1;
	const int width = std::min({pBitmap.mWidth, rowWidth, pMaxWidth});
	const int rows = SidebarRowsToDraw(pCapacity, pBitmap.mHeight, width, SIDEBAR_WIDTH);
	for (int y = 0; y < rows; ++y)
		for (int x = 0; x < width; ++x)
			if (const auto pixel = pBitmap.mPixels[y * pBitmap.mWidth + x])
				pDestination[y * SIDEBAR_WIDTH + x] = pixel;
}

std::vector<uint8> cGraphics::CaptureSidebarRows(uint16 pRow, int pRows) const {
	return mGame.mSidebar.CaptureFrontRows(pRow + mSidebarLayout.mRecruitRowOffset,
		std::max(0, pRows) * mSidebarLayout.mRecruitRowScale);
}

void cGraphics::RestoreSidebarRows(uint16 pRow, const std::vector<uint8>& pPixels) {
	mGame.mSidebar.RestoreFrontRows(pRow + mSidebarLayout.mRecruitRowOffset, pPixels);
}

void cGraphics::DrawConsoleServiceHeader(const ConsoleServiceArt& pArt) {
	const int width = pArt.mScreenSize.getWidth();
	const auto& heading = pArt.mHeading;
	const auto& decoration = pArt.mDecoration;

	mSurface->paletteSet(pArt.mPalette.data());
	DrawRecruitmentPixels(heading.mPixels.data(), heading.mWidth, heading.mWidth, heading.mHeight,
		(width - heading.mWidth) / 2, pArt.mHeadingY, *mSurface);
	DrawRecruitmentPixels(decoration.mPixels.data(), decoration.mWidth, decoration.mWidth, decoration.mHeight,
		0, pArt.mDecorationY, *mSurface);
	DrawRecruitmentPixels(decoration.mPixels.data(), decoration.mWidth, decoration.mWidth, decoration.mHeight,
		width - decoration.mWidth, pArt.mDecorationY, *mSurface);
}

void cGraphics::DrawConsoleServiceRow(const ConsoleServiceArt& pArt, std::string_view pText, int pY, int pRank) {
	const int screenWidth = pArt.mScreenSize.getWidth();
	const int screenHeight = pArt.mScreenSize.getHeight();
	const auto draw = [&](const BriefingBitmap& bitmap, int x, int y) {
		const int firstRow = std::max(pArt.mRollTop - y, 0);
		const int lastRow = std::min(screenHeight - y, bitmap.mHeight);
		if (firstRow < lastRow && bitmap.mWidth > 0) {
			DrawRecruitmentPixels(bitmap.mPixels.data() + firstRow * bitmap.mWidth,
				bitmap.mWidth, bitmap.mWidth, lastRow - firstRow, x, y + firstRow, *mSurface);
		}
	};

	const bool name = pRank >= 0;
	const auto& font = name ? pArt.mNames : pArt.mMission;
	if (name) {
		pText = pText.substr(0, pText.find(' '));
		const auto& plate = pArt.mNameplate;
		const auto& rank = pArt.mRanks[std::min<int>(pRank, pArt.mRanks.size() - 1)];
		const int left = (screenWidth - plate.mWidth) / 2;
		draw(plate, left, pY);
		draw(rank, left + pArt.mRankOffset, pY + 3);
		draw(rank, left + plate.mWidth - pArt.mRankOffset - rank.mWidth, pY + 3);
		pY += 5;
	}

	int width = 0;
	for (unsigned char ch : pText)
		width += font[ch < font.size() ? ch : ' '].mAdvance;
	int x = (screenWidth - width) / 2;
	for (unsigned char ch : pText) {
		const auto& glyph = font[ch < font.size() ? ch : ' '];
		draw(glyph.mBitmap, x, pY);
		x += glyph.mAdvance;
	}
}

const ConsoleBriefingFont* cGraphics::BriefingFont() {
    if (mBriefingFont)
        return mBriefingFont->mSmall['A'].mAdvance ? &*mBriefingFont : nullptr;

    auto& fontArt = mBriefingFont.emplace();
    LoadBriefingFont(fontArt);
    if (!fontArt.mSmall['A'].mAdvance)
        return nullptr;
    const auto palette = fontArt.mPalette;
    std::array<uint8, 256> remap{};
    uint8 next = cSurface::BriefingFontPaletteStart;
    for (auto* font : {&fontArt.mLarge, &fontArt.mSmall}) {
        (*font)['I'].mAdvance += 2;
        for (auto& glyph : *font) {
            for (auto& pixel : glyph.mBitmap.mPixels) {
                if (!pixel)
                    continue;
                if (!remap[pixel]) {
                    if (next >= cSurface::BriefingFontPaletteStart + cSurface::BriefingFontPaletteSize) {
                        fontArt = {};
                        return nullptr;
                    }
                    fontArt.mPalette[next] = palette[pixel];
                    remap[pixel] = next++;
                }
                pixel = remap[pixel];
            }
        }
    }

    // Console briefing sheets omit some punctuation used by the settings menu.
    for (unsigned char character = 33; character < 127; ++character) {
        auto& entry = fontArt.mSmall[character];
        if (entry.mAdvance)
            continue;
        const auto* shape = GetBriefingSpecialGlyph(character);
        if (!shape)
            continue;
        const int width = shape->mWidth;
        const int height = shape->mHeight + shape->mYOffset;
        entry = {{width, height, std::vector<uint8>(width * height)}, width + 1};
        for (int row = 0; row < shape->mHeight; ++row)
            for (int column = 0; column < width; ++column)
                if (shape->mRows[row] & (0x80 >> column))
                    entry.mBitmap.mPixels[(row + shape->mYOffset) * width + column] = cSurface::BriefingFontLineColor;
    }
    return &fontArt;
}

bool cGraphics::ApplyBriefingFontPalette(cSurface& pTarget, bool pUseNow) {
    const auto* font = BriefingFont();
    if (!font)
        return false;

    pTarget.SetBriefingFontPalette(font->mPalette.data() + cSurface::BriefingFontPaletteStart,
        font->mPalette[font->mLineColor]);
    if (pUseNow)
        pTarget.surfaceSetToPaletteNew();
    return true;
}

int cGraphics::DrawBriefingGlyph(const ConsoleBriefingFont::Glyph& pGlyph, int pX, int pY, cSurface* pTarget) {
    const auto& bitmap = pGlyph.mBitmap;
    DrawRecruitmentPixels(bitmap.mPixels.data(), bitmap.mWidth, std::min(bitmap.mWidth, pGlyph.mAdvance),
        bitmap.mHeight, pX, pY, pTarget ? *pTarget : *mSurface);
    return bitmap.mHeight;
}

void cGraphics::DrawConsoleBriefingText(const ConsoleBriefingArt& pArt, std::string_view pText,
	int pY, bool pLarge, bool pUnderline, int pOffset, int pMaxWidth, eTextAlign pAlign) {
	const auto& font = pLarge ? pArt.mLarge : pArt.mSmall;
	const auto glyph = [&](unsigned char pChar) -> const ConsoleBriefingArt::Glyph& {
		const auto& entry = font[pChar < 128 ? std::toupper(pChar) : ' '];
		return entry.mAdvance > 0 ? entry : font[' '];
	};
	std::vector<int> offsets;
	offsets.reserve(pText.size());
	int width = 0;
	int previousRight = -1;
	bool previousIsI = false;
	int inkHeight = 0;
	for (const auto letter : pText) {
		const auto& entry = glyph(letter);
		const auto& bitmap = entry.mBitmap;
		const int columns = std::min(bitmap.mWidth, entry.mAdvance);
		int left = columns;
		int right = -1;
		for (int row = 0; row < bitmap.mHeight; ++row) {
			for (int column = 0; column < columns; ++column) {
				if (bitmap.mPixels[row * bitmap.mWidth + column]) {
					left = std::min(left, column);
					right = std::max(right, column);
				}
			}
		}
		const bool isI = letter == 'I' || letter == 'i';
		int x = width;
		if (previousRight >= 0 && right >= 0) {
			// Some of the native advances leave adjacent serifs or shadows touching.
			const int gap = isI || previousIsI ? 3 : 1;
			x = std::max(width, previousRight + gap + 1 - left);
		}
		if (pMaxWidth > 0 && x + entry.mAdvance > pMaxWidth)
			break;
		offsets.push_back(x);
		previousRight = right >= 0 ? x + right : -1;
		previousIsI = isI;
		inkHeight = std::max(inkHeight, bitmap.mHeight);
		width = x + entry.mAdvance;
	}
	int start = pArt.mScreenSize.getWidth() / 2 + pOffset;
	if (pAlign == eTextAlign::Centre)
		start = (pArt.mScreenSize.getWidth() - width) / 2 + pOffset;
	else if (pAlign == eTextAlign::Right)
		start -= width;
	for (size_t i = 0; i < offsets.size(); ++i) {
		const auto& entry = glyph(pText[i]);
		const auto& bitmap = entry.mBitmap;
		DrawRecruitmentPixels(bitmap.mPixels.data(), bitmap.mWidth, std::min(bitmap.mWidth, entry.mAdvance),
			bitmap.mHeight, start + offsets[i], pY, *mSurface);
	}
	if (pUnderline && width > 0) {
		const std::vector<uint8> line(width, pArt.mLineColor);
		DrawRecruitmentPixels(line.data(), width, width, 1, start, pY - 2, *mSurface);
		DrawRecruitmentPixels(line.data(), width, width, 1, start, pY + std::max(16, inkHeight + 1), *mSurface);
	}
}

bool cGraphics::PrepareBriefingAnimation(eTileTypes pTileset, bool pSkipBriefing) {
	mPreparedBriefing.reset();
	const auto& version = *mGame.mVersionCurrent;
	const bool native = GetBriefingObjectivesLayout().mScreenSize.mWidth != 0;
	if (native ? pSkipBriefing : !version.hasBriefingScreen())
		return false;

	// This transition may start without a mouse update from the previous screen.
	SDL_HideCursor();
	auto size = version.GetScreenSize();
	if (native) {
		auto art = LoadConsoleBriefingArt(pTileset);
		if (!art.mScreenSize.mWidth)
			return false;
		size = {art.mScreenSize.mWidth,
			std::min(art.mScreenSize.mHeight, static_cast<unsigned>(mSurface->GetHeight() - 32))};
		art.mCaptionY -= static_cast<int>(art.mScreenSize.mHeight - size.mHeight);
		mPreparedBriefing.emplace(std::move(art));
	}

	mSurface->clearBuffer();
	mGame.mWindow->SetSceneSize(size);
	if (!native)
		LoadBriefingGraphics(pTileset);
	return true;
}

cSurface* cGraphics::PrepareMenuPalette(cSurface& pTarget, bool pIncludeDesktop) {
	if (!pIncludeDesktop && !BriefingFont())
		return nullptr;
	PaletteSet(&pTarget);
	if (!ApplyBriefingFontPalette(pTarget))
		pTarget.surfaceSetToPaletteNew();
	return &pTarget;
}

namespace {
constexpr uint8 SaveDialogShadow = 0x1E;
constexpr uint8 SaveDialogMuted = 0x1F;
}

cGraphics::SaveDialogLayout cGraphics::PrepareSaveDialog(bool pSaveDialog, bool pEnterName) {
	PaletteSet();
	const bool useBriefingFont = pSaveDialog && ApplyBriefingFontPalette(*mSurface);
	const size_t desktopYOffset = mGame.mVersionCurrent->isAmiga() ? 25 : 0;
	const SaveDialogLayout layout{useBriefingFont, useBriefingFont && pEnterName ? 6 : desktopYOffset};

	if (!useBriefingFont)
		return layout;

	const auto* font = BriefingFont();
	const auto& ink = font->mPalette[font->mLineColor];
	const auto shade = [&](int divisor) {
		cPalette color;
		color.mRed = ink.mRed / divisor;
		color.mGreen = ink.mGreen / divisor;
		color.mBlue = ink.mBlue / divisor;
		return color;
	};
	const cPalette borders[]{shade(5), shade(2)};
	mSurface->paletteSet(borders, SaveDialogShadow, std::size(borders));
	return layout;
}

std::pair<uint8, uint8> cGraphics::SaveDialogColors(uint8 pShadow, uint8 pBorder) const {
	if (mSurface->HasBriefingFontPalette())
		return {SaveDialogShadow, pBorder == 0xB3 ? SaveDialogMuted : cSurface::BriefingFontLineColor};
	return {pShadow, pBorder};
}

void cGraphics::PlayBriefingAnimation(bool pShowHelicopter, eTileTypes pTileset,
	std::string pTop, std::string pBottom) {
	if (auto art = std::exchange(mPreparedBriefing, std::nullopt))
		PlayConsoleBriefing(*art, pShowHelicopter, pTop, pBottom);
	else
		PlayDesktopBriefing(pShowHelicopter, pTileset, std::move(pTop), std::move(pBottom));
}

void cGraphics::PlayConsoleBriefing(const ConsoleBriefingArt& pArt, bool pShowHelicopter,
	const std::string& pTop, const std::string& pBottom) {
	mSurface->paletteSet(pArt.mPalette.data());
	mSurface->palette_FadeTowardNew();
	int rotor = 0;
	const auto drawLayers = [&](const BriefingLayerPositions& positions) {
		mSurface->clearBuffer();
		const int offsets[] = {positions.mFar, positions.mBack, positions.mMiddle, positions.mFront};
		const auto drawLayer = [&](int i) {
			const auto& layer = pArt.mLayers[i];
			const auto& bitmap = layer.mBitmap;
			if (!bitmap.mWidth)
				return;
			const int scroll = offsets[i] % bitmap.mWidth;
			DrawRecruitmentPixels(bitmap.mPixels.data(), bitmap.mWidth, bitmap.mWidth, bitmap.mHeight,
				-scroll, layer.mY, *mSurface);
			DrawRecruitmentPixels(bitmap.mPixels.data(), bitmap.mWidth, bitmap.mWidth, bitmap.mHeight,
				bitmap.mWidth - scroll, layer.mY, *mSurface);
		};
		drawLayer(0);
		drawLayer(1);
		drawLayer(2);
		if (pShowHelicopter) {
			const auto& heli = pArt.mHelicopter[rotor++ % pArt.mHelicopter.size()];
			DrawRecruitmentPixels(heli.mPixels.data(), heli.mWidth, heli.mWidth, heli.mHeight,
				mGame.mBriefingHelicopter_ScreenX * pArt.mScreenSize.mWidth / 320,
				mGame.mBriefingHelicopter_ScreenY, *mSurface);
		}
		drawLayer(3);
	};
	RunBriefing(pTop, pBottom, pArt.mCaptionY, BriefingSkipInput::ExitLoop, drawLayers, &pArt);
}

void cGraphics::RunBriefing(const std::string& pTop, const std::string& pBottom, int pBottomY,
	BriefingSkipInput pSkipInput, const std::function<void(const BriefingLayerPositions&)>& pDrawLayers,
	const ConsoleBriefingArt* pArt) {
	constexpr int captionStopX = 12;
	int captionOffset = 320;
	mGame.mString_GapCharID = 0x25;
	mGame.String_CalculateWidth(320, mFont_Underlined_Width, pTop);
	const int topX = mGame.mGUI_Temp_X;
	mGame.String_CalculateWidth(320, mFont_Underlined_Width, pBottom);
	const int bottomX = mGame.mGUI_Temp_X - 4;

	do {
		if (mSurface->isPaletteAdjusting())
			mSurface->palette_FadeTowardNew();

		if (mGame.Briefing_Helicopter_Check() && !pArt)
			mImageMissionIntro.CopyPalette(mPalette, std::size(mPalette));
		const float scale = mGame.mBriefingHelicopter_TimeScale;
		if (captionOffset != captionStopX)
			captionOffset = std::max(captionStopX, captionOffset - static_cast<int>(4 * scale));
		const auto positions = AdvanceBriefingLayers(scale);

		if (pArt) {
			pDrawLayers(positions);
			DrawConsoleBriefingText(*pArt, pTop, 2, true, true, captionStopX - captionOffset);
			DrawConsoleBriefingText(*pArt, pBottom, pBottomY, true, true, captionOffset - captionStopX);
		} else {
			mGame.String_Print(eGFX_BRIEFING, mFont_Underlined_Width, 1, topX + captionStopX - captionOffset, 1, pTop);
			mGame.String_Print(eGFX_BRIEFING, mFont_Underlined_Width, 1, bottomX + captionOffset, pBottomY, pBottom);
			pDrawLayers(positions);
		}
		mGame.Video_Sleep(cFodder::FramePacing::Display);

		// Network peers must play the entire briefing to stay synchronised.
		const bool skipPressed = pSkipInput == BriefingSkipInput::MouseButtons
			? mGame.mMouseButtonStatus != 0 : mGame.mMouse_Exit_Loop;
		if (!mGame.mStartParams->mNetworkEnabled && (skipPressed || mGame.mPhase_Aborted)) {
			mGame.mBriefingHelicopter_NotDone = 0;
			mSurface->paletteNew_SetToBlack();
			mGame.mMouse_Exit_Loop = false;
			mGame.mPhase_Aborted = 0;
		}
	} while (mGame.mBriefingHelicopter_NotDone || mSurface->isPaletteAdjusting());
}

cGraphics::BriefingLayerPositions cGraphics::AdvanceBriefingLayers(float pTimeScale) {
	constexpr int layerWidth = 320;
	const int step = static_cast<int32>(0x8000 * pTimeScale);
	std::array<int, 4> x;
	for (size_t layer = 0; layer < mBriefingScroll.size(); ++layer) {
		auto& offset = mBriefingScroll[layer];
		offset -= step * (1 << layer);
		if (offset < 0)
			offset += layerWidth << 16;
		x[layer] = layerWidth - (offset >> 16);
	}
	return { x[0], x[1], x[2], x[3] };
}

void cGraphics::RemapIndexedPalette(const cPalette* source, cPalette* destination, size_t colorLimit,
    std::initializer_list<std::vector<uint8>*> images, bool reserveCursor) {
    std::array<size_t, 256> useCount{};
    for (const auto* pixels : images)
        for (const auto pixel : *pixels)
            ++useCount[pixel];

    std::array<uint8, 256> indices;
    std::iota(indices.begin(), indices.end(), 0);
    std::stable_sort(indices.begin() + 1, indices.end(), [&](uint8 a, uint8 b) {
        return useCount[a] > useCount[b];
    });

    std::array<uint8, 256> lookup{};
    destination[0] = source[0];
    size_t next = 1;
    for (const auto index : indices) {
        if (!index || !useCount[index])
            continue;
        const auto& color = source[index];
        int bestDistance = std::numeric_limits<int>::max();
        size_t nearest = 1;
        for (size_t i = 1; i < next; ++i) {
            if (reserveCursor && i >= 0x40 && i < 0x60)
                continue;
            const auto& candidate = destination[i];
            const int red = color.mRed - candidate.mRed;
            const int green = color.mGreen - candidate.mGreen;
            const int blue = color.mBlue - candidate.mBlue;
            const int distance = red * red + green * green + blue * blue;
            if (distance < bestDistance) {
                bestDistance = distance;
                nearest = i;
            }
        }
        if (reserveCursor && next == 0x40)
            next = 0x60;
        if (bestDistance && next < colorLimit) {
            nearest = next++;
            destination[nearest] = color;
        }
        lookup[index] = static_cast<uint8>(nearest);
    }
    for (auto* pixels : images)
        for (auto& pixel : *pixels)
            pixel = lookup[pixel];
}
