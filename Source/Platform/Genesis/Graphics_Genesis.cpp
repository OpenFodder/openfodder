#include "stdafx.hpp"
#include "Graphics_Genesis.hpp"
#include "Resource_Genesis.hpp"

namespace {

constexpr size_t TileBytes = 32;
constexpr size_t TerrainDirectory = 0x41d8;
constexpr size_t SpriteBanks = 0x4200;
constexpr size_t PaletteDirectory = 0x3d94;
constexpr uint8 PaletteStart = 0x20;
constexpr uint8 SidebarColor = 0xe0;

enum class IntroCardType { Logo, Text, Picture };

struct IntroCard {
    IntroCardType mType;
    size_t mOffset;
    size_t mPaletteOrTextSize;
    int mColumns = 0;
    int mRows = 0;
    int mX = 0;
    int mY = 0;
    uint16 mTileAttributes = 0;
};

constexpr IntroCard IntroCards[] = {
    {IntroCardType::Logo,    0x608,    0x5c0,   12, 4, 112, 80},
    {IntroCardType::Text,    0x19cdc,  0x24},
    {IntroCardType::Picture, 0x122316, 0x12f3b0, 40, 25, 0, 16},
    {IntroCardType::Text,    0x19d0c,  0x52},
    {IntroCardType::Text,    0x19d6a,  0x6c},
    {IntroCardType::Text,    0x19de2,  0x34},
    {IntroCardType::Picture, 0x1242c8, 0x12f436, 40, 25, 0, 16},
    {IntroCardType::Picture, 0x126a9a, 0x12f49c, 40, 25, 0, 16},
    {IntroCardType::Picture, 0x128d2c, 0x12f4c2, 32, 22, 32, 24, 1},
    {IntroCardType::Picture, 0x12c02e, 0x12f4e8, 32, 25, 32, 16, 1},
    {IntroCardType::Picture, 0x122316, 0x12f3b0, 40, 25, 0, 16},
};

uint8 Pixel(const uint8* pRow, int pX) {
    return (pRow[pX / 2] >> (pX % 2 ? 0 : 4)) & 15;
}

cPalette ReadColor(uint16 pWord) {
    cPalette color;
    color.mRed = ((pWord >> 1) & 7) * 9;
    color.mGreen = ((pWord >> 5) & 7) * 9;
    color.mBlue = ((pWord >> 9) & 7) * 9;
    return color;
}

void ReadPalette(const cResources_Genesis& pResources, size_t pOffset, cPalette* pPalette) {
    // The ROM's CRAM lists consist of a start index, a count, and 9-bit RGB words.
    while (const auto* header = pResources.Read(pOffset, 4)) {
        const size_t first = readBEWord(header);
        const size_t count = readBEWord(header + 2);
        if (first >= 64 || count > 64 - first)
            break;
        pOffset += 4;
        const auto* data = pResources.Read(pOffset, count * 2);
        if (!data)
            break;
        for (size_t i = 0; i < count; ++i)
            pPalette[first + i] = ReadColor(readBEWord(data + i * 2));
        pOffset += count * 2;
    }
}

void DrawTile(const uint8* pTile, uint16 pAttributes, uint8* pTarget, int pStride, uint8 pPaletteStart,
              bool pTransparent = false) {
    const unsigned color = pPaletteStart + ((pAttributes >> 9) & 0x30);
    for (int y = 0; y < 8; ++y) {
        const auto* row = pTile + (pAttributes & 0x1000 ? 7 - y : y) * 4;
        for (int x = 0; x < 8; ++x) {
            const auto pixel = Pixel(row, pAttributes & 0x0800 ? 7 - x : x);
            pTarget[y * pStride + x] = pTransparent && !pixel ? 0 : color + pixel;
        }
    }
}

BriefingBitmap ReadPicture(const cResources_Genesis& pResources, size_t pOffset, int pColumns, int pRows,
                           uint16 pTileAttributes = 0, bool pTransparent = false) {
    const size_t entries = size_t(pColumns) * pRows;
    const auto* map = pResources.Read(pOffset, entries * 2 + 2);
    if (!map)
        return {};
    const size_t tileCount = readBEWord(map + entries * 2);
    const auto* tiles = pResources.Read(pOffset + entries * 2 + 2, tileCount * TileBytes);
    if (!tiles)
        return {};

    BriefingBitmap image{pColumns * 8, pRows * 8, std::vector<uint8>(entries * 64)};
    for (int x = 0; x < pColumns; ++x) {
        for (int y = 0; y < pRows; ++y) {
            const uint16 attributes = readBEWord(map + (x * pRows + y) * 2);
            const size_t tile = attributes & 0x07ff;
            if (tile >= tileCount)
                continue;
            DrawTile(tiles + tile * TileBytes, attributes + pTileAttributes,
                     image.mPixels.data() + y * 8 * image.mWidth + x * 8, image.mWidth, 0, pTransparent);
        }
    }
    return image;
}

BriefingBitmap ReadUiFrame(const cResources_Genesis& pResources, size_t pFrame, uint8 pColorStart) {
    constexpr size_t descriptions = 0x133f6;
    constexpr size_t pointers = 0xd6a84;
    constexpr size_t pixels = 0xd7398;
    const auto* descriptor = pResources.Read(descriptions + pFrame * 6, 6);
    if (!descriptor)
        return {};
    const auto index = readBEWord(descriptor);
    const int width = readBEWord(descriptor + 2);
    const int height = readBEWord(descriptor + 4);
    if (width <= 0 || width > 48 || height <= 0 || height > 64 || index % 4)
        return {};
    const int rowBytes = ((width + 15) / 16) * 10;
    const auto* data = pResources.Read(pixels + pResources.ReadPointer(pointers + index), size_t(rowBytes) * height);
    if (!data)
        return {};
    BriefingBitmap bitmap{width, height, std::vector<uint8>(size_t(width) * height)};
    for (int y = 0; y < height; ++y) {
        const auto* row = data + y * rowBytes;
        for (int x = 0; x < width; ++x) {
            const auto* chunk = row + (x / 16) * 10;
            const int column = x % 16;
            if (!(readBEWord(chunk) & (0x8000 >> column)))
                bitmap.mPixels[y * width + x] = pColorStart + Pixel(chunk + 2, column);
        }
    }
    return bitmap;
}

} // namespace

IndexedMapArt cGraphics_Genesis::LoadMapArt(size_t pTerrain, eTileSub pSub) const {
    const auto offset = mResources.ReadPointer(TerrainDirectory + pTerrain * 4);
    const auto* header = mResources.Read(offset, 2);
    if (!header)
        return {};
    const auto patternOffset = offset + 2 + readBEWord(header);
    const size_t firstSub = pTerrain == 0 && pSub == eTileSub_1 ? MapTileRuleCount : MapSubBankFirstTile;
    const size_t end = firstSub + MapTileRuleCount - MapSubBankFirstTile;
    const auto* metatiles = mResources.Read(offset + 2, end * 8);
    if (!metatiles || offset + 2 + end * 8 > patternOffset)
        return {};

    IndexedMapArt art;
    art.mTiles.resize(MapTileRuleCount * 16 * 16);
    art.mTerrainColorStart = PaletteStart;
    art.mTerrainColors.resize(64);
    ReadPalette(mResources, mResources.ReadPointer(PaletteDirectory + pTerrain * 4), art.mTerrainColors.data());
    for (size_t i = 0; i < MapTileRuleCount; ++i) {
        const size_t id = i < MapSubBankFirstTile ? i : firstSub + i - MapSubBankFirstTile;
        for (int quadrant = 0; quadrant < 4; ++quadrant) {
            const uint16 attributes = readBEWord(metatiles + id * 8 + quadrant * 2);
            const auto* tile = mResources.Read(patternOffset + (attributes & 0x07ff) * TileBytes, TileBytes);
            if (!tile)
                return {};
            auto* out = art.mTiles.data() + i * 256 + (quadrant / 2) * 128 + (quadrant % 2) * 8;
            DrawTile(tile, attributes, out, 16, PaletteStart);
        }
    }
    return art;
}

bool cGraphics_Genesis::LoadMapGraphics(cResources&, const cMapData& pMap, const MapGraphicsAssets& pAssets) {
    const auto terrain = cResources_Genesis::TerrainIndex(pMap.getTileType());
    auto art = terrain >= 0 ? LoadMapArt(terrain, pMap.getTileSub()) : IndexedMapArt{};
    if (art.mTiles.empty()) {
        g_Debugger->Error("Could not load " + mGame.mVersionCurrent->mShortName + " graphics for " + pAssets.mBaseFilename + ".");
        return false;
    }
    if (terrain != mGameplayTerrain)
        LoadGameplaySprites(terrain);
    LoadIndexedMapGraphics(std::move(art));
    return true;
}

void cGraphics_Genesis::LoadGameplaySprites(size_t pTerrain) {
    constexpr size_t frameDirectory = 0xe5d4;
    constexpr size_t endOfFrames = 0x1056c;
    constexpr size_t frameBytes = 10;
    constexpr size_t spritePixels = 0xab104;
    const auto bank = mResources.ReadPointer(SpriteBanks + pTerrain * 4);

    std::array<size_t, GameplayTypes> animations{};
    std::vector<size_t> boundaries{endOfFrames};
    for (size_t type = 0; type < animations.size(); ++type) {
        const auto address = mResources.ReadPointer(frameDirectory + type * 4);
        if (address >= frameDirectory + GameplayTypes * 4 && address < endOfFrames) {
            animations[type] = address;
            boundaries.push_back(address);
        }
    }
    std::sort(boundaries.begin(), boundaries.end());

    mGameplayPixels.clear();
    for (size_t type = 0; type < animations.size(); ++type) {
        auto& frames = mGameplayFrames[type];
        frames.clear();
        const auto first = animations[type];
        if (!first)
            continue;
        const auto end = *std::upper_bound(boundaries.begin(), boundaries.end(), first);
        for (size_t address = first; address + frameBytes <= end; address += frameBytes) {
            const auto* descriptor = mResources.Read(address, frameBytes);
            const int columns = readBEWord(descriptor + 4);
            const int height = readBEWord(descriptor + 6);
            const int width = columns * 8;
            if (columns < 1 || columns > 16 || height < 1 || height > 128)
                break;
            const auto packedAddress = mResources.ReadPointer(bank + readBEDWord(descriptor));
            const auto* pixels = mResources.Read(spritePixels + (packedAddress & 0xffffff), size_t(width) * height / 2);
            if (!pixels)
                break;

            const uint8 color = PaletteStart + ((packedAddress >> 25) & 0x30);
            frames.push_back({static_cast<uint16>(mGameplayPixels.size()), eGFX_IN_GAME, 0, 0,
                int16(width), int16(height), 0, static_cast<int8>(descriptor[8]), static_cast<int8>(descriptor[9])});
            auto& bitmap = mGameplayPixels.emplace_back(size_t(width) * height);
            for (int x = 0; x < width; ++x) {
                for (int y = 0; y < height; ++y) {
                    const auto* row = pixels + (x / 8 * height + y) * 4;
                    if (const auto pixel = Pixel(row, x % 8))
                        bitmap[y * width + x] = color + pixel;
                }
            }
        }
    }
    mGameplayTerrain = static_cast<int>(pTerrain);
}

const sSpriteSheet* cGraphics_Genesis::GetSpriteFrame(eGFX_Types pSheet, int16 pType, int16 pFrame) const {
    if (pSheet != eGFX_IN_GAME && pSheet != eGFX_IN_GAME2)
        return cGraphics_Amiga::GetSpriteFrame(pSheet, pType, pFrame);
    static const sSpriteSheet invisible{0, eGFX_IN_GAME};
    if (pType < 0 || pType == 0x7c || size_t(pType) >= mGameplayFrames.size())
        return &invisible;
    const auto& animation = mGameplayFrames[pType];
    return pFrame >= 0 && size_t(pFrame) < animation.size() ? &animation[pFrame] : &invisible;
}

SpriteSource cGraphics_Genesis::GetSpriteFrameSource(const sSpriteSheet& pFrame) {
    if (pFrame.mLoadSegment != eGFX_IN_GAME)
        return cGraphics_Amiga::GetSpriteFrameSource(pFrame);
    if (pFrame.mColCount <= 0 || pFrame.mLoadOffset >= mGameplayPixels.size())
        return {};
    return {mGameplayPixels[pFrame.mLoadOffset].data(), 0, nullptr, pFrame.mColCount};
}

void cGraphics_Genesis::PlayIntro() {
    auto& window = *mGame.mWindow;
    if (mGame.mParams->mDisableVideo || !window.GetRenderer())
        return;

    mGame.Music_Play(eMusicCue::Title);
    mGame.Music_SetFullVolume();
    for (size_t card = 0; card < std::size(IntroCards) && !mGame.mExit; ++card) {
        const bool logo = IntroCards[card].mType == IntroCardType::Logo;
        const auto texture = window.CreateTexture(LoadIntroCard(card).get(), false);
        if (texture && PlayIntroCard(texture.get(), 320, 224, logo ? 3000 : 5800, logo ? 0 : 400))
            break;
    }
}

cGraphics_Genesis::Surface cGraphics_Genesis::LoadIntroCard(size_t pCard) const {
    Surface surface(nullptr, SDL_DestroySurface);
    if (pCard >= std::size(IntroCards))
        return surface;
    const auto& card = IntroCards[pCard];
    if (card.mType == IntroCardType::Text)
        return LoadTextCard(card.mOffset, card.mPaletteOrTextSize);

    BriefingBitmap picture;
    if (card.mType == IntroCardType::Logo) {
        const auto* tiles = mResources.Read(card.mOffset, card.mColumns * card.mRows * TileBytes);
        if (!tiles)
            return surface;
        picture = {card.mColumns * 8, card.mRows * 8, std::vector<uint8>(card.mColumns * card.mRows * 64)};
        for (int x = 0; x < card.mColumns; ++x)
            for (int y = 0; y < card.mRows; ++y)
                DrawTile(tiles + (x * card.mRows + y) * TileBytes, 0,
                         picture.mPixels.data() + y * 8 * picture.mWidth + x * 8, picture.mWidth, 0);
    } else {
        picture = ReadPicture(mResources, card.mOffset, card.mColumns, card.mRows, card.mTileAttributes);
    }
    if (picture.mPixels.empty())
        return surface;
    surface.reset(SDL_CreateSurface(320, 224, SDL_PIXELFORMAT_RGBA32));
    if (!surface)
        return surface;

    std::array<cPalette, 64> palette{};
    ReadPalette(mResources, card.mPaletteOrTextSize, palette.data());
    const auto black = SDL_MapSurfaceRGB(surface.get(), 0, 0, 0);
    SDL_FillSurfaceRect(surface.get(), nullptr, black);
    for (int y = 0; y < picture.mHeight; ++y) {
        auto* output = reinterpret_cast<uint32*>(static_cast<uint8*>(surface->pixels) + (y + card.mY) * surface->pitch);
        for (int x = 0; x < picture.mWidth; ++x) {
            const auto& color = palette[picture.mPixels[y * picture.mWidth + x]];
            output[x + card.mX] = SDL_MapSurfaceRGB(surface.get(), color.mRed << 2, color.mGreen << 2, color.mBlue << 2);
        }
    }
    return surface;
}

ConsoleResultArt cGraphics_Genesis::LoadConsoleResultArt(bool pWon) const {
    constexpr size_t winPage = 0x19f3e;
    constexpr size_t lossPage = 0x1a00a;
    ConsoleResultArt art;
    art.mPicture = LoadTextCard(pWon ? winPage : lossPage, 27);
    return art;
}

cGraphics_Genesis::Surface cGraphics_Genesis::LoadTextCard(size_t pOffset, size_t pSize) const {
    const auto empty = [] { return Surface(nullptr, SDL_DestroySurface); };
    const auto* line = mResources.Read(pOffset, pSize);
    const auto* widths = mResources.Read(0x1652c, 128);
    if (!line || !widths)
        return empty();
    const auto* end = line + pSize;

    Surface image(SDL_CreateSurface(320, 224, SDL_PIXELFORMAT_RGBA32), SDL_DestroySurface);
    if (!image)
        return image;
    auto* surface = image.get();
    std::array<cPalette, 64> palette{};
    ReadPalette(mResources, 0xf17e8, palette.data());
    std::array<Uint32, 64> colors{};
    for (size_t i = 0; i < colors.size(); ++i)
        colors[i] = SDL_MapSurfaceRGB(surface, palette[i].mRed << 2, palette[i].mGreen << 2, palette[i].mBlue << 2);
    SDL_FillSurfaceRect(surface, nullptr, SDL_MapSurfaceRGB(surface, 0, 0, 0));

    // The intro and result pages use the same ROM font as the large briefing captions.
    while (line != end && *line != 0xff) {
        const int y = *line++;
        const auto* last = std::find(line, end, 0xff);
        if (last == end)
            return empty();
        int width = 0;
        for (auto* letter = line; letter != last; ++letter) {
            if (*letter != ' ' && (*letter < 'A' || *letter > 'Z'))
                return empty();
            width += widths[*letter];
        }
        if (width > surface->w)
            return empty();
        int x = (surface->w - width) / 2;
        for (auto* letter = line; letter != last; ++letter) {
            if (*letter != ' ') {
                const auto glyph = ReadUiFrame(mResources, 0xf4 + *letter - 'A', 48);
                // These pages use the letter shapes without the briefing rules.
                for (int row = 2; row < glyph.mHeight - 2 && y + row - 2 < surface->h; ++row) {
                    auto* target = reinterpret_cast<Uint32*>(static_cast<uint8*>(surface->pixels) +
                                                            (y + row - 2) * surface->pitch);
                    for (int column = 0; column < glyph.mWidth && x + column < surface->w; ++column)
                        if (const auto pixel = glyph.mPixels[row * glyph.mWidth + column])
                            target[x + column] = colors[pixel];
                }
            }
            x += widths[*letter];
        }
        line = last + 1;
    }
    return image;
}

ConsoleRecruitmentArt cGraphics_Genesis::LoadRecruitmentArt() const {
    ConsoleRecruitmentArt art;
    auto hill = ReadPicture(mResources, 0x119532, 34, 23);
    if (hill.mPixels.empty())
        return art;
    art.mWidth = hill.mWidth;
    art.mHeight = hill.mHeight;
    art.mScreenSize = {320, 224};
    art.mPixels = std::move(hill.mPixels);
    const size_t actorOffset = art.mPixels.size();
    // The cartridge switches to the next size at these Boot Hill screen rows.
    art.mRecruitDepthRows = {83, 147};
    const int depths = art.mRecruitDepthRows.size() + 1;
    art.mPixels.resize(actorOffset + depths * art.RecruitFrames * art.RecruitPixels);
    for (int depth = 0; depth < depths; ++depth) {
        for (int frame = 0; frame < art.RecruitFrames; ++frame) {
            const auto sprite = ReadUiFrame(mResources, 0x1ee + (depths - 1 - depth) * art.RecruitFrames + frame, 48);
            const size_t offset = actorOffset + (depth * art.RecruitFrames + frame) * art.RecruitPixels;
            for (int row = 0; row < std::min(sprite.mHeight, art.RecruitHeight); ++row)
                std::copy_n(sprite.mPixels.data() + row * sprite.mWidth, std::min(sprite.mWidth, art.RecruitWidth),
                            art.mPixels.data() + offset + row * art.RecruitWidth);
        }
    }

    constexpr int atlasWidth = 320;
    art.mHillAtlas = art.mPixels.size();
    const auto addSprite = [&](size_t frame, int row, uint8 paletteStart) {
        const auto sprite = ReadUiFrame(mResources, frame, paletteStart);
        art.mPixels.resize(art.mHillAtlas + atlasWidth * (row + sprite.mHeight));
        for (int y = 0; y < sprite.mHeight; ++y)
            std::copy_n(sprite.mPixels.data() + y * sprite.mWidth, sprite.mWidth,
                        art.mPixels.data() + art.mHillAtlas + (row + y) * atlasWidth);
        return SDL_Rect{0, row, sprite.mWidth, sprite.mHeight};
    };
    int row = 0;
    const auto pack = [&](size_t frame, uint8 paletteStart = 48) {
        const auto rect = addSprite(frame, row, paletteStart);
        row += rect.h;
        return rect;
    };
    art.mGraveFrames.resize(5);
    for (size_t depth = 0; depth < art.mGraveFrames.size(); ++depth) {
        auto& graves = art.mGraveFrames[depth];
        for (size_t rank = 0; rank < graves.size(); ++rank)
            graves[rank] = pack(0x1c1 + (art.mGraveFrames.size() - depth - 1) * graves.size() + rank);
    }

    // The cartridge's foreground pieces cover recruits at the three bends.
    for (size_t bend = 0; bend < art.mForeground.size(); ++bend)
        art.mForeground[bend] = pack(0x236 + bend, 32);
    for (size_t frame = 0x239; frame <= 0x244; ++frame)
        art.mTruck.push_back(pack(frame));
    for (size_t glyph = 0; glyph < 36; ++glyph)
        art.mGuiFrames[0x0d].push_back(pack(0x19a + glyph));
    art.mGuiFrames[0x0e].push_back(pack(0x1be));
    art.mGuiFrames[0x16].push_back(pack(0x1bf));
    art.mGuiFrames[0x17] = {pack(0x1c0), pack(0x1c0)};
    art.mShowDiskIcons = true;
    ReadPalette(mResources, 0x11fd10, art.mPalette.data());
    ReadPalette(mResources, 0xf17e8, art.mPalette.data());
    return art;
}

std::optional<ConsoleServiceArt> cGraphics_Genesis::LoadConsoleServiceArt(ServiceScreen pScreen) const {
    const bool promotions = pScreen == ServiceScreen::Promotions;
    constexpr int plateColumns = 16;
    constexpr int plateHeight = 22;
    constexpr int plateWidth = plateColumns * 8;
    constexpr int plateColumnBytes = plateHeight * 4;
    const auto* plate = mResources.Read(0xf180e, plateColumns * plateColumnBytes);
    const auto* nameWidths = mResources.Read(0x163ac, 128);
    const auto* missionWidths = mResources.Read(0x1640c, 128);
    if (!plate || !nameWidths || !missionWidths)
        return ConsoleServiceArt{};

    ConsoleServiceArt art;
    art.mHeading = ReadPicture(mResources, promotions ? 0xf4ae0 : 0xf2ce4, 28, 4, 0x4000, true);
    art.mDecoration = ReadPicture(mResources, promotions ? 0xf3bc6 : 0xf1e9a, 10, promotions ? 14 : 18,
                                  0, true);
    if (art.mHeading.mPixels.empty() || art.mDecoration.mPixels.empty())
        return ConsoleServiceArt{};
    art.mScreenSize = {320, 224};
    art.mHeadingY = 32;
    art.mDecorationY = promotions ? 96 : 80;
    art.mRollTop = 64;
    ReadPalette(mResources, promotions ? 0xf1e14 : 0xf1d8e, art.mPalette.data());

    // The scroll plane uses the fourth palette bank for its nameplates and text.
    constexpr uint8 rollPalette = 48;
    art.mNameplate = {plateWidth, plateHeight, std::vector<uint8>(plateWidth * plateHeight)};
    for (int column = 0; column < plateColumns; ++column) {
        for (int y = 0; y < plateHeight; ++y) {
            const auto* row = plate + column * plateColumnBytes + y * 4;
            for (int x = 0; x < 8; ++x)
                if (const auto pixel = Pixel(row, x))
                    art.mNameplate.mPixels[y * plateWidth + column * 8 + x] = rollPalette + pixel;
        }
    }
    for (size_t i = 0; i < 26; ++i) {
        art.mNames['A' + i] = {ReadUiFrame(mResources, 0x134 + i, rollPalette), nameWidths['A' + i]};
        art.mMission['A' + i] = {ReadUiFrame(mResources, 0x14e + i, rollPalette), missionWidths['A' + i]};
        art.mMission['a' + i] = {ReadUiFrame(mResources, 0x180 + i, rollPalette), missionWidths['a' + i]};
    }
    for (size_t i = 0; i < 10; ++i)
        art.mMission['0' + i] = {ReadUiFrame(mResources, 0x168 + i, rollPalette), missionWidths['0' + i]};
    art.mMission[' '].mAdvance = missionWidths[' '];
    for (size_t i = 0; i < art.mRanks.size(); ++i)
        art.mRanks[i] = ReadUiFrame(mResources, 0x11a + i, rollPalette);
    return art;
}

void cGraphics_Genesis::LoadUiSprites() {
    std::array<cPalette, 64> palette{};
    ReadPalette(mResources, 0xf17e8, palette.data());
    std::copy_n(palette.begin() + 48, mSidebarPalette.size(), mSidebarPalette.begin());
    for (size_t frame = 0; frame < mSidebarFrames.size(); ++frame)
        mSidebarFrames[frame] = ReadUiFrame(mResources, frame, SidebarColor);
}

void cGraphics_Genesis::PaletteSet(cSurface* pTarget) {
    cGraphics_Amiga::PaletteSet(pTarget);
    (pTarget ? pTarget : mSurface)->paletteSet(mSidebarPalette.data(), SidebarColor, mSidebarPalette.size());
}

void cGraphics_Genesis::DrawSidebarSpriteToBuffer(int16 pType, uint8* pDestination, size_t pCapacity) {
    if (pType < 0 || pType >= 209 || (pType >= 0x23 && pType < 0x29))
        return;
    // The desktop adds three squad-banner slots. Subsequent rank, font and
    // icon slots follow the cartridge in order.
    size_t index = pType;
    if (pType >= 9)
        index -= 3;
    else if (pType >= 6)
        index = std::array<size_t, 3>{3, 5, 4}[pType - 6];
    if (index >= mSidebarFrames.size())
        return;
    const bool letter = pType >= 0x29 && pType <= 0x94;
    DrawSidebarBitmap(mSidebarFrames[index], pDestination, pCapacity, letter ? 4 : SIDEBAR_WIDTH);
}

BriefingObjectivesLayout cGraphics_Genesis::GetBriefingObjectivesLayout() const {
    return {{320, 224}};
}

ConsoleBriefingArt cGraphics_Genesis::LoadConsoleBriefingArt(eTileTypes pTileset) const {
    const auto terrain = cResources_Genesis::TerrainIndex(pTileset);
    if (terrain < 0)
        return {};
    ConsoleBriefingArt art;
    art.mScreenSize = GetBriefingObjectivesLayout().mScreenSize;
    art.mCaptionY = 203;

    const auto entry = mResources.ReadPointer(0xf8aa4 + terrain * 4);
    ReadPalette(mResources, mResources.ReadPointer(entry + 16), art.mPalette.data());
    // The raster interrupt replaces CRAM banks 2 and 3 below the sky and
    // mountains. Keep both sets of colours in the indexed surface.
    constexpr uint8 lowerPalette = 64;
    const auto* lower = mResources.Read(mResources.ReadPointer(entry + 20), 64);
    if (lower) {
        for (int i = 0; i < 32; ++i)
            art.mPalette[lowerPalette + i] = ReadColor(readBEWord(lower + i * 2));
    }
    constexpr int rows[] = {7, 11, 14, 6};
    constexpr int top[] = {24, 32, 88, 152};
    constexpr uint16 banks[] = {0x4000, 0x6000, 0xc000, 0xe000};
    for (int layer = 0; layer < 4; ++layer) {
        auto& target = art.mLayers[layer];
        target.mY = top[layer];
        target.mBitmap = ReadPicture(mResources, mResources.ReadPointer(entry + layer * 4),
            40, rows[layer], banks[layer], layer != 0);
        if (layer >= 2) {
            for (auto& pixel : target.mBitmap.mPixels)
                if (pixel >= 32)
                    pixel += lowerPalette - 32;
        }
    }

    const auto* tiles = mResources.Read(0x118ff2, 42 * TileBytes);
    if (tiles) {
        for (size_t frame = 0; frame < art.mHelicopter.size(); ++frame) {
            auto& helicopter = art.mHelicopter[frame];
            helicopter = {64, 32, std::vector<uint8>(64 * 32)};
            for (int column = 0; column < 8; ++column)
                for (int row = 0; row < 3; ++row)
                    DrawTile(tiles + (column * 3 + row) * TileBytes, 0, helicopter.mPixels.data() +
                             (row + 1) * 8 * 64 + column * 8, 64, 16, true);
            for (int column = 0; column < 6; ++column) {
                const auto tile = 24 + (frame % 3) * 6 + column;
                DrawTile(tiles + tile * TileBytes, 0, helicopter.mPixels.data() + column * 8, 64, 16, true);
            }
        }
    }

    LoadBriefingFont(art);
    return art;
}

void cGraphics_Genesis::LoadBriefingFont(ConsoleBriefingFont& art) const {
    art.mLineColor = 0x7f;
    constexpr uint8 fontStart = 96;
    std::array<cPalette, 64> textPalette{};
    ReadPalette(mResources, 0xf17e8, textPalette.data());
    std::copy_n(textPalette.begin() + 48, 16, art.mPalette.begin() + fontStart);
    art.mPalette[art.mLineColor] = textPalette[54];
    const auto loadGlyph = [&](auto& font, unsigned char ch, size_t frame, int emptyAdvance, bool trimRules) {
        auto bitmap = ReadUiFrame(mResources, frame, fontStart);
        // Large glyphs carry their own overline and underline. The shared
        // text renderer draws these across the entire caption when needed.
        if (trimRules && bitmap.mHeight > 4) {
            const auto border = bitmap.mWidth * 2;
            bitmap.mPixels.erase(bitmap.mPixels.end() - border, bitmap.mPixels.end());
            bitmap.mPixels.erase(bitmap.mPixels.begin(), bitmap.mPixels.begin() + border);
            bitmap.mHeight -= 4;
        }
        int right = -1;
        for (int y = 0; y < bitmap.mHeight; ++y)
            for (int x = 0; x < bitmap.mWidth; ++x)
                if (bitmap.mPixels[y * bitmap.mWidth + x])
                    right = std::max(right, x);
        font[ch] = {std::move(bitmap), right < 0 ? emptyAdvance : right + 2};
    };
    for (unsigned char ch = 'A'; ch <= 'Z'; ++ch) {
        loadGlyph(art.mSmall, ch, 0xcf + ch - 'A', 6, false);
        loadGlyph(art.mLarge, ch, 0xf4 + ch - 'A', 9, true);
    }
    for (unsigned char ch = '0'; ch <= '9'; ++ch) {
        loadGlyph(art.mSmall, ch, 0xe9 + ch - '0', 6, false);
        loadGlyph(art.mLarge, ch, 0x10e + ch - '0', 9, true);
    }
    loadGlyph(art.mSmall, '.', 0xf3, 4, false);
    art.mSmall[' '].mAdvance = 6;
    art.mLarge[' '].mAdvance = 9;
}
