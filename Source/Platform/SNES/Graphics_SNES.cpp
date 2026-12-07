#include "stdafx.hpp"
#include "Graphics_SNES.hpp"
#include "Resource_SNES.hpp"
#ifndef OPENFODDER_NO_MIXER
#include "Sound_SNES.hpp"
#endif

namespace {

struct CardData {
    size_t mMap;
    size_t mTiles;
    size_t mPalette;
    int mWidth = 32;
    int mHeight = 25;
    int mY = 1;
    size_t mColors = 128;
};

// Full-screen cards have one empty tile row before the ROM tilemap.
constexpr CardData Cards[] = {
    {0x1056c2, 0x105d04, 0x1fa31},
    {0x118000, 0x118642, 0x1fc6b},
    {0x108000, 0x108642, 0x1fb6c},
    {0x10bca2, 0x10c2e4, 0x1fba3},
    {0x115102, 0x11544c, 0x1faf5, 30, 14, 7, 48},
};

constexpr struct {
    size_t mOffset;
    size_t mSize;
} TextCards[] = {{0x29cbf, 24}, {0x29ce6, 93}, {0x29d52, 107}, {0x29dcc, 52}};
static_assert(std::size(Cards) == static_cast<size_t>(cGraphics_SNES::Card::License));


constexpr int ScreenWidth = 256;
constexpr int ScreenHeight = 224;
constexpr int TileSize = 8;
constexpr int TileBytes = 32;

cPalette ReadColor(const uint8* pColor) {
    const auto rgb = readLE<uint16>(pColor);
    cPalette color;
    color.mRed = (rgb & 31) << 1;
    color.mGreen = ((rgb >> 5) & 31) << 1;
    color.mBlue = ((rgb >> 10) & 31) << 1;
    return color;
}

uint8 TilePixel(const uint8* pTile, int pX, int pY) {
    const int bit = 7 - pX;
    const auto* row = pTile + pY * 2;
    return ((row[0] >> bit) & 1) | (((row[1] >> bit) & 1) << 1) |
           (((row[16] >> bit) & 1) << 2) | (((row[17] >> bit) & 1) << 3);
}

Uint32 SnesColor(SDL_Surface* pTarget, uint16 pColor) {
    const auto expand = [](unsigned pChannel) {
        return static_cast<Uint8>((pChannel << 3) | (pChannel >> 2));
    };
    return SDL_MapSurfaceRGB(pTarget, expand(pColor & 31), expand((pColor >> 5) & 31),
                             expand((pColor >> 10) & 31));
}

void DrawTile(SDL_Surface* pTarget, int pX, int pY, const uint8* pTile, uint16 pAttributes,
              const std::array<Uint32, 128>& pColors) {
    const auto palette = ((pAttributes >> 10) & 7) * 16;
    for (int y = 0; y < TileSize; ++y) {
        const int row = (pAttributes & 0x8000) ? TileSize - 1 - y : y;
        auto* pixels = reinterpret_cast<Uint32*>(static_cast<uint8*>(pTarget->pixels)
                                                + (pY + y) * pTarget->pitch) + pX;
        for (int x = 0; x < TileSize; ++x) {
            const unsigned color = TilePixel(pTile, pAttributes & 0x4000 ? 7 - x : x, row);
            if (color)
                pixels[x] = pColors[palette + color];
        }
    }
}

bool DrawCardPicture(SDL_Surface* pTarget, const cResources_SNES& pResources, const CardData& card) {
    std::array<Uint32, 128> colors{};
    const size_t count = card.mColors;
    const auto* rawColors = pResources.Read(card.mPalette, count * sizeof(uint16));
    if (!rawColors)
        return false;
    for (size_t i = 0; i < count; ++i)
        colors[i] = SnesColor(pTarget, readLE<uint16>(rawColors + i * sizeof(uint16)));
    SDL_FillSurfaceRect(pTarget, nullptr, colors.front());

    const auto* map = pResources.Read(card.mMap, card.mWidth * card.mHeight * sizeof(uint16));
    if (!map)
        return false;

    const int left = (ScreenWidth - card.mWidth * TileSize) / 2;
    for (int y = 0; y < card.mHeight; ++y) {
        for (int x = 0; x < card.mWidth; ++x) {
            const uint16 entry = readLE<uint16>(map + (y * card.mWidth + x) * sizeof(uint16));
            const auto* tile = pResources.Read(card.mTiles + (entry & 0x3ff) * TileBytes, TileBytes);
            if (tile && (entry & 0x3ff) != 0x3ff)
                DrawTile(pTarget, left + x * TileSize, (y + card.mY) * TileSize, tile, entry, colors);
        }
    }
    return true;
}

constexpr size_t MaskedStripeBytes = 5;
constexpr uint8 SidebarColorStart = 0x70;

BriefingBitmap ReadMaskedFrame(const cResources_SNES& pResources, size_t pFrame, uint8 pColorStart) {
    constexpr size_t directory = 0x2c635;
    constexpr size_t descriptorSize = 7;
    const auto* descriptor = pResources.Read(directory + pFrame * descriptorSize, descriptorSize);
    if (!descriptor)
        return {};
    const uint16 address = readLE<uint16>(descriptor);
    const int stripes = readLE<uint16>(descriptor + 3);
    const int height = readLE<uint16>(descriptor + 5);
    if (address < 0x8000 || stripes < 1 || stripes > 40 || height < 1 || height > ScreenHeight)
        return {};
    const size_t offset = (descriptor[2] & 0x7f) * 0x8000 + (address & 0x7fff);
    const auto* pixels = pResources.Read(offset, stripes * height * MaskedStripeBytes);
    if (!pixels)
        return {};

    const int width = stripes * TileSize;
    BriefingBitmap bitmap{width, height, std::vector<uint8>(width * height)};
    for (int stripe = 0; stripe < stripes * height; ++stripe) {
        const auto* row = pixels + stripe * MaskedStripeBytes;
        for (int x = 0; x < TileSize; ++x) {
            const int bit = TileSize - 1 - x;
            if ((row[0] >> bit) & 1)
                continue;
            uint8 pixel = 0;
            for (int plane = 0; plane < 4; ++plane)
                pixel |= ((row[plane + 1] >> bit) & 1) << plane;
            bitmap.mPixels[stripe * TileSize + x] = pColorStart + pixel;
        }
    }
    return bitmap;
}

void DrawMaskedRows(SDL_Surface* pTarget, int pX, int pY, const uint8* pSource,
                    size_t pStripes, int pHeight, const std::array<Uint32, 16>& pColors) {
    for (int y = 0; y < pHeight; ++y) {
        auto* pixels = reinterpret_cast<Uint32*>(static_cast<uint8*>(pTarget->pixels) +
                                                 (pY + y) * pTarget->pitch);
        for (size_t stripe = 0; stripe < pStripes; ++stripe) {
            const auto* row = pSource + (y * pStripes + stripe) * MaskedStripeBytes;
            for (int x = 0; x < TileSize; ++x) {
                const int column = pX + static_cast<int>(stripe) * TileSize + x;
                const int bit = TileSize - 1 - x;
                if (column >= pTarget->w || ((row[0] >> bit) & 1))
                    continue;
                unsigned color = 0;
                for (int plane = 0; plane < 4; ++plane)
                    color |= ((row[plane + 1] >> bit) & 1) << plane;
                pixels[column] = pColors[color];
            }
        }
    }
}

bool DrawTextCard(SDL_Surface* pTarget, const cResources_SNES& pResources, size_t pPage) {
    constexpr size_t graphicsDirectory = 0x2c635;
    constexpr size_t descriptorSize = 7;
    constexpr size_t firstLetter = 241;
    constexpr size_t stripes = 2;
    constexpr int letterHeight = 17;
    constexpr size_t rowBytes = stripes * MaskedStripeBytes;
    const auto* widths = pResources.Read(0x1f868, 128);
    const auto* palette = pResources.Read(0x1fce1, 32);
    const auto& text = TextCards[pPage];
    const auto* page = pResources.Read(text.mOffset, text.mSize);
    if (!widths || !palette || !page)
        return false;
    std::array<Uint32, 16> colors{};
    for (size_t i = 0; i < colors.size(); ++i)
        colors[i] = SnesColor(pTarget, readLE<uint16>(palette + i * sizeof(uint16)));
    SDL_FillSurfaceRect(pTarget, nullptr, SDL_MapSurfaceRGB(pTarget, 0, 0, 0));

    // Each line begins with its vertical coordinate and ends in FF.
    // A second FF ends the page.
    const auto* cursor = page;
    const auto* const end = page + text.mSize;
    while (cursor != end) {
        const int y = *cursor++;
        if (y == 0xff)
            return true;
        const auto* lineEnd = std::find(cursor, end, 0xff);
        if (lineEnd == end || y + letterHeight > ScreenHeight)
            return false;
        int width = 0;
        for (const auto* letter = cursor; letter != lineEnd; ++letter) {
            if (*letter != ' ' && (*letter < 'A' || *letter > 'Z'))
                return false;
            width += widths[*letter];
        }
        if (width > ScreenWidth)
            return false;
        int x = (ScreenWidth - width) / 2;
        for (const auto* letter = cursor; letter != lineEnd; ++letter) {
            if (*letter != ' ') {
                const auto* entry = pResources.Read(graphicsDirectory + (firstLetter + *letter - 'A') * descriptorSize,
                                                    descriptorSize);
                if (!entry || readLE<uint16>(entry + 3) != stripes || readLE<uint16>(entry + 5) != 20)
                    return false;
                const size_t address = (entry[2] & 0x7f) * 0x8000 + (readLE<uint16>(entry) & 0x7fff);
                const auto* bitmap = pResources.Read(address + rowBytes, rowBytes * letterHeight);
                if (!bitmap)
                    return false;
                DrawMaskedRows(pTarget, x, y, bitmap, stripes, letterHeight, colors);
            }
            x += widths[*letter];
        }
        cursor = lineEnd + 1;
    }
    return false;
}

} // namespace

bool cGraphics_SNES::LoadGameplaySprites(size_t pTerrain) {
    constexpr size_t typeDirectory = 0x1d7;
    constexpr size_t directoryEnd = 0x46c7;
    constexpr size_t terrainVariants = 0x9301;
    constexpr size_t descriptorSize = 24;
    constexpr int objectSize = 16;
    const auto* directory = mResources.Read(typeDirectory, GameplaySpriteTypes * 2);
    const auto* variant = mResources.Read(terrainVariants + pTerrain * 2, 2);
    if (!directory || !variant)
        return false;

    // The table stores the palette byte's offset within each frame record.
    const auto paletteByte = readLE<uint16>(variant);
    if (paletteByte < 7 || paletteByte >= descriptorSize || paletteByte % 4 != 3)
        return false;

    decltype(mGameplayFrames) frames;
    decltype(mGameplayPixels) pixels;
    for (size_t type = 0; type < frames.size();) {
        const size_t start = readLE<uint16>(directory + type * 2) & 0x7fff;
        // Several engine sprite types share the same animation.
        size_t next = type + 1;
        while (next < frames.size() && (readLE<uint16>(directory + next * 2) & 0x7fff) == start)
            ++next;
        const size_t end = next < frames.size() ? readLE<uint16>(directory + next * 2) & 0x7fff : directoryEnd;
        if (start < typeDirectory + GameplaySpriteTypes * 2 || end <= start ||
            end > directoryEnd || (end - start) % descriptorSize)
            return false;

        auto& animation = frames[type];
        animation.reserve((end - start) / descriptorSize);
        for (size_t offset = start; offset < end; offset += descriptorSize) {
            const auto* record = mResources.Read(offset, descriptorSize);
            if (!record)
                return false;
            const int width = record[0];
            const int height = record[1];
            const auto* pointer = record + paletteByte - 3;
            const uint16 address = readLE<uint16>(pointer);
            const size_t bank = pointer[2];
            const unsigned palette = pointer[3];
            if (!width || width % objectSize || !height || address < 0x8000 ||
                bank < 0x90 || bank > 0x97 || palette > 6 || (palette & 1))
                return false;

            // The OBJ graphics are stored in row-major 16x16 blocks. Each
            // block contains four consecutive 8x8 SNES planar tiles.
            const int blocksAcross = width / objectSize;
            const int blockRows = (height + objectSize - 1) / objectSize;
            const size_t romOffset = (bank & 0x7f) * 0x8000 + (address & 0x7fff);
            const auto* source = mResources.Read(romOffset, blocksAcross * blockRows * 4 * TileBytes);
            if (!source)
                return false;

            animation.push_back({static_cast<uint16>(pixels.size()), eGFX_IN_GAME, 0, 0,
                                 int16(width), int16(height), 0, int8(record[2]), int8(record[3])});
            auto& bitmap = pixels.emplace_back();
            bitmap.resize(width * height);
            const int colorStart = TerrainPaletteOffset + palette * 8;
            for (int y = 0; y < height; ++y) {
                for (int x = 0; x < width; ++x) {
                    const int block = (y / objectSize) * blocksAcross + x / objectSize;
                    const int tile = ((y / TileSize) & 1) * 2 + ((x / TileSize) & 1);
                    const auto pixel = TilePixel(source + (block * 4 + tile) * TileBytes, x % TileSize, y % TileSize);
                    if (pixel)
                        bitmap[y * width + x] = colorStart + pixel;
                }
            }
        }
        for (size_t alias = type + 1; alias < next; ++alias)
            frames[alias] = animation;
        type = next;
    }

    mGameplayFrames = std::move(frames);
    mGameplayPixels = std::move(pixels);
    mGameplayTerrain = static_cast<int>(pTerrain);
    return true;
}

bool cGraphics_SNES::LoadMapGraphics(cResources&, const cMapData& pMap, const MapGraphicsAssets& pAssets) {
    const int terrain = cResources_SNES::TerrainIndex(pMap.getTileType(), pMap.getTileSub());
    auto art = terrain >= 0 ? LoadTerrain(terrain) : IndexedMapArt{};
    if (art.mTiles.empty()) {
        g_Debugger->Error("Could not load " + mGame.mVersionCurrent->mShortName + " graphics for " + pAssets.mBaseFilename + ".");
        return false;
    }
    if (art.mTerrainColors.size() < mSidebarPalette.size() ||
        (terrain != mGameplayTerrain && !LoadGameplaySprites(terrain))) {
        g_Debugger->Error("Could not decode SNES gameplay sprites for " + pAssets.mBaseFilename + ".");
        return false;
    }
    // The HUD uses the fourth palette bank of the current terrain.
    std::copy_n(art.mTerrainColors.end() - mSidebarPalette.size(), mSidebarPalette.size(), mSidebarPalette.begin());
    LoadIndexedMapGraphics(std::move(art));
    return true;
}

const sSpriteSheet* cGraphics_SNES::GetSpriteFrame(eGFX_Types pSheet, int16 pType, int16 pFrame) const {
    if (pSheet != eGFX_IN_GAME)
        return cGraphics_Amiga::GetSpriteFrame(pSheet, pType, pFrame);
    static const sSpriteSheet invisible{0, eGFX_IN_GAME};
    // The cartridge skips this invisible map marker in the OBJ draw loop.
    if (pType < 0 || size_t(pType) >= mGameplayFrames.size() || pType == 0x7c)
        return &invisible;
    const auto& animation = mGameplayFrames[pType];
    return pFrame >= 0 && size_t(pFrame) < animation.size() ? &animation[pFrame] : &invisible;
}

SpriteSource cGraphics_SNES::GetSpriteFrameSource(const sSpriteSheet& pFrame) {
    if (pFrame.mLoadSegment != eGFX_IN_GAME)
        return cGraphics_Amiga::GetSpriteFrameSource(pFrame);
    if (pFrame.mColCount <= 0 || pFrame.mLoadOffset >= mGameplayPixels.size())
        return {};
    auto& pixels = mGameplayPixels[pFrame.mLoadOffset];
    return {pixels.empty() ? nullptr : pixels.data(), 0, nullptr, pFrame.mColCount};
}

void cGraphics_SNES::LoadUiSprites() {
    constexpr size_t sidebarPalette = 0x5e466;
    if (const auto* palette = mResources.Read(sidebarPalette, mSidebarPalette.size() * 2))
        for (size_t i = 0; i < mSidebarPalette.size(); ++i)
            mSidebarPalette[i] = ReadColor(palette + i * 2);

    for (size_t frame = 0; frame < mSidebarFrames.size(); ++frame)
        mSidebarFrames[frame] = ReadMaskedFrame(mResources, frame, SidebarColorStart);
}

void cGraphics_SNES::PaletteSet(cSurface* pTarget) {
    cGraphics_Amiga::PaletteSet(pTarget);
    (pTarget ? pTarget : mSurface)->paletteSet(mSidebarPalette.data(), SidebarColorStart, mSidebarPalette.size());
}

void cGraphics_SNES::DrawSidebarSpriteToBuffer(int16 pType, uint8* pDestination, size_t pCapacity) {
    // The engine reserves six entries between the rank icons and the
    // alphabet for desktop cursor sprites. The cartridge's HUD omits them.
    if (pType < 0 || (pType >= 35 && pType < 41))
        return;
    const size_t frame = pType < 35 ? pType : pType - 6;
    if (frame >= mSidebarFrames.size())
        return;
    const int width = frame >= 35 && frame < 143 ? 4 : SIDEBAR_WIDTH;
    DrawSidebarBitmap(mSidebarFrames[frame], pDestination, pCapacity, width);
}

std::optional<ConsoleServiceArt> cGraphics_SNES::LoadConsoleServiceArt(ServiceScreen pScreen) const {
    const bool promotions = pScreen == ServiceScreen::Promotions;
    // The service screens load a linear heading and nameplate, and a tilemap
    // for the trophy or poppy displayed at the sides of the roll.
    const size_t heading = promotions ? 0x38000 : 0x39400;
    constexpr size_t nameplate = 0x38e00;
    const size_t decorationMap = promotions ? 0x35345 : 0x362df;
    const int decorationRows = promotions ? 14 : 18;
    constexpr int decorationColumns = 10;
    const size_t decorationTiles = decorationMap + decorationColumns * decorationRows * 2 + 2;
    const auto* map = mResources.Read(decorationMap, decorationColumns * decorationRows * 2);
    const auto* colors = mResources.Read(0x2bdc0, 64);
    const auto* decorationColors = mResources.Read(promotions ? 0x2be04 : 0x2be48, 64);
    const auto* nameWidths = mResources.Read(0x1f6e8, 128);
    const auto* missionWidths = mResources.Read(0x1f748, 128);
    if (!map || !colors || !decorationColors || !nameWidths || !missionWidths)
        return ConsoleServiceArt{};

    ConsoleServiceArt art;
    // Give the side decorations 16 extra pixels each without narrowing the roll.
    art.mScreenSize = {ScreenWidth + 32, ScreenHeight};
    art.mRankOffset = 4;
    for (int i = 0; i < 32; ++i) {
        art.mPalette[16 + i] = ReadColor(colors + i * 2);
        art.mPalette[64 + i] = ReadColor(decorationColors + i * 2);
    }

    const auto readTiles = [&](size_t offset, int columns, int rows, int palette, const uint8* tilemap) {
        const int width = columns * TileSize;
        const int height = rows * TileSize;
        BriefingBitmap bitmap{width, height, std::vector<uint8>(width * height)};
        for (int ty = 0; ty < rows; ++ty) {
            for (int tx = 0; tx < columns; ++tx) {
                const int index = ty * columns + tx;
                const uint16 tile = tilemap ? readLE<uint16>(tilemap + index * 2) : index;
                const auto* data = mResources.Read(offset + (tile & 0x3ff) * TileBytes, TileBytes);
                if (!data)
                    continue;
                const int base = (palette + ((tile >> 10) & 7)) * 16;
                for (int y = 0; y < TileSize; ++y) {
                    for (int x = 0; x < TileSize; ++x) {
                        const int sourceX = tile & 0x4000 ? TileSize - 1 - x : x;
                        const int sourceY = tile & 0x8000 ? TileSize - 1 - y : y;
                        if (const auto pixel = TilePixel(data, sourceX, sourceY))
                            bitmap.mPixels[(ty * TileSize + y) * width + tx * TileSize + x] = base + pixel;
                    }
                }
            }
        }
        return bitmap;
    };

    art.mHeading = readTiles(heading, 28, 4, 2, nullptr);
    art.mNameplate = readTiles(nameplate, 16, 3, 1, nullptr);
    art.mDecoration = readTiles(decorationTiles, decorationColumns, decorationRows, 4, map);
    for (int i = 0; i < 26; ++i) {
        art.mNames['A' + i] = {ReadMaskedFrame(mResources, 305 + i, 16), nameWidths['A' + i]};
        art.mMission['A' + i] = {ReadMaskedFrame(mResources, 331 + i, 16), missionWidths['A' + i]};
        art.mMission['a' + i] = {ReadMaskedFrame(mResources, 381 + i, 16), missionWidths['a' + i]};
    }
    for (int i = 0; i < 10; ++i)
        art.mMission['0' + i] = {ReadMaskedFrame(mResources, 357 + i, 16), missionWidths['0' + i]};
    art.mMission[' '].mAdvance = missionWidths[' '];
    for (size_t i = 0; i < art.mRanks.size(); ++i)
        art.mRanks[i] = ReadMaskedFrame(mResources, 279 + i, 16);
    return art;
}

BriefingObjectivesLayout cGraphics_SNES::GetBriefingObjectivesLayout() const {
    return {{ScreenWidth, ScreenHeight}};
}

ConsoleBriefingArt cGraphics_SNES::LoadConsoleBriefingArt(eTileTypes pTileset) const {
    const int terrain = cResources_SNES::TerrainIndex(pTileset, eTileSub_0);
    if (terrain < 0)
        return {};

    const auto romAddress = [](const uint8* pointer) {
        return (pointer[2] & 0x7f) * 0x8000 + (readLE<uint16>(pointer) & 0x7fff);
    };
    const auto color = [](const uint8* data) -> cPalette {
        const auto rgb = readLE<uint16>(data);
        cPalette result;
        result.mRed = (rgb & 31) << 1;
        result.mGreen = ((rgb >> 5) & 31) << 1;
        result.mBlue = ((rgb >> 10) & 31) << 1;
        return result;
    };
    const auto pixelAt = [](const uint8* tile, int x, int y) {
        uint8 pixel = 0;
        for (int plane = 0; plane < 4; ++plane)
            pixel |= ((tile[y * 2 + plane % 2 + (plane / 2) * 16] >> (7 - x)) & 1) << plane;
        return pixel;
    };

    ConsoleBriefingArt art;
    art.mScreenSize = GetBriefingObjectivesLayout().mScreenSize;
    art.mCaptionY = 205;
    // These are the cartridge's terrain tables for sky, mountains, scenery, and foreground.
    constexpr size_t mapDirectories[] = {0x1dbd4, 0x1dbe6, 0x1dbf8, 0x1dc0a};
    constexpr int paletteBanks[] = {1, 3, 2, 4};
    constexpr int rows[] = {7, 11, 14, 6};
    constexpr int layerY[] = {24, 32, 88, 152};
    constexpr int columns = 40;
    const auto* paletteEntry = mResources.Read(0x1dbbc + terrain * 2, 2);
    const auto* helicopterEntry = mResources.Read(0x1dbc8 + terrain * 2, 2);
    if (!paletteEntry || !helicopterEntry)
        return {};
    const auto* palette = mResources.Read(0x10000 + readLE<uint16>(paletteEntry) + 2, 4 * 32);
    const auto* heliPalette = mResources.Read(0x10000 + readLE<uint16>(helicopterEntry) + 2, 32);
    if (!palette || !heliPalette)
        return {};
    for (int i = 0; i < 64; ++i)
        art.mPalette[16 + i] = color(palette + 2 * i);
    for (int i = 0; i < 16; ++i)
        art.mPalette[80 + i] = color(heliPalette + 2 * i);

    for (int layer = 0; layer < 4; ++layer) {
        const auto* entry = mResources.Read(mapDirectories[layer] + 3 * terrain, 3);
        if (!entry)
            return {};
        const size_t mapAddress = romAddress(entry);
        const int count = columns * rows[layer];
        const auto* map = mResources.Read(mapAddress, count * 2 + 2);
        if (!map)
            return {};
        const size_t tileAddress = mapAddress + count * 2 + 2;
        const auto tileCount = readLE<uint16>(map + count * 2);
        const auto* tiles = mResources.Read(tileAddress, tileCount * TileBytes);
        if (!tiles)
            return {};
        auto& target = art.mLayers[layer];
        target.mY = layerY[layer];
        auto& bitmap = target.mBitmap;
        bitmap.mWidth = columns * TileSize;
        bitmap.mHeight = rows[layer] * TileSize;
        bitmap.mPixels.resize(bitmap.mWidth * bitmap.mHeight);
        for (int tx = 0; tx < columns; ++tx) {
            for (int ty = 0; ty < rows[layer]; ++ty) {
                const auto attributes = readLE<uint16>(map + (tx * rows[layer] + ty) * 2);
                const auto tile = attributes & 0x3ff;
                if (tile >= tileCount)
                    return {};
                for (int y = 0; y < TileSize; ++y) {
                    for (int x = 0; x < TileSize; ++x) {
                        const auto pixel = pixelAt(tiles + tile * TileBytes,
                            attributes & 0x4000 ? 7 - x : x, attributes & 0x8000 ? 7 - y : y);
                        if (pixel)
                            bitmap.mPixels[(ty * TileSize + y) * bitmap.mWidth + tx * TileSize + x] =
                                uint8(paletteBanks[layer] * 16 + pixel);
                    }
                }
            }
        }
    }

    constexpr size_t helicopterTiles = 0x1deff;
    constexpr size_t rotorTiles = 0x1e2ff;
    for (size_t frame = 0; frame < art.mHelicopter.size(); ++frame) {
        auto& bitmap = art.mHelicopter[frame];
        bitmap = {64, 32, std::vector<uint8>(64 * 32)};
        for (int ty = 0; ty < 4; ++ty) {
            for (int tx = 0; tx < 8; ++tx) {
                const size_t address = (ty == 0 && tx < 4)
                    ? rotorTiles + (frame * 4 + tx) * TileBytes
                    : helicopterTiles + (ty * 8 + tx) * TileBytes;
                const auto* tile = mResources.Read(address, TileBytes);
                if (!tile)
                    return {};
                for (int y = 0; y < TileSize; ++y)
                    for (int x = 0; x < TileSize; ++x)
                        if (const auto pixel = pixelAt(tile, x, y))
                            bitmap.mPixels[(ty * TileSize + y) * bitmap.mWidth + tx * TileSize + x] = 80 + pixel;
            }
        }
    }

    LoadBriefingFont(art);
    return art;
}

void cGraphics_SNES::LoadBriefingFont(ConsoleBriefingFont& art) const {
    constexpr int fontPalette = 96;
    const auto* fontColors = mResources.Read(0x1d852, 32);
    const auto* largeWidths = mResources.Read(0x1f868, 96);
    const auto* smallWidths = mResources.Read(0x1f8c8, 96);
    if (!fontColors || !largeWidths || !smallWidths)
        return;
    for (int i = 0; i < 16; ++i)
        art.mPalette[fontPalette + i] = ReadColor(fontColors + 2 * i);
    art.mPalette[art.mLineColor] = art.mPalette[fontPalette + 6];
    const auto fontGlyph = [&](auto& font, unsigned char ch, int frame, int advance, bool large) {
        constexpr size_t descriptorSize = 7;
        const auto* entry = mResources.Read(0x2c635 + frame * descriptorSize, descriptorSize);
        if (!entry)
            return;
        const int stripes = readLE<uint16>(entry + 3);
        const int storedHeight = readLE<uint16>(entry + 5);
        if (stripes < 1 || stripes > 2 || storedHeight != (large ? 20 : 6))
            return;
        // The large tiles include the rules used by underlined captions.
        const int offset = large ? 3 : 0;
        const int height = large ? 13 : 6;
        const size_t offsetInRom = (entry[2] & 0x7f) * 0x8000 + (readLE<uint16>(entry) & 0x7fff);
        const auto* source = mResources.Read(offsetInRom + offset * stripes * MaskedStripeBytes,
            stripes * height * MaskedStripeBytes);
        if (!source)
            return;
        auto& glyph = font[ch];
        glyph.mAdvance = advance;
        auto& bitmap = glyph.mBitmap;
        bitmap = {stripes * 8, height, std::vector<uint8>(stripes * 8 * height)};
        for (int y = 0; y < height; ++y) {
            for (int x = 0; x < bitmap.mWidth; ++x) {
                const auto* stripe = source + (y * stripes + x / 8) * MaskedStripeBytes;
                const int bit = 7 - x % 8;
                if ((stripe[0] >> bit) & 1)
                    continue;
                uint8 pixel = 0;
                for (int plane = 0; plane < 4; ++plane)
                    pixel |= ((stripe[plane + 1] >> bit) & 1) << plane;
                bitmap.mPixels[y * bitmap.mWidth + x] = fontPalette + pixel;
            }
        }
    };
    for (int i = 0; i < 36; ++i) {
        const unsigned char ch = i < 26 ? 'A' + i : '0' + i - 26;
        fontGlyph(art.mLarge, ch, 241 + i, largeWidths[ch], true);
        fontGlyph(art.mSmall, ch, 204 + i, smallWidths[ch], false);
    }
    fontGlyph(art.mLarge, '\'', 277, largeWidths['\''], true);
    art.mLarge[' '].mAdvance = largeWidths[' '];
    art.mSmall[' '].mAdvance = smallWidths[' '];
}

void cGraphics_SNES::PlayIntro() {
    auto& window = *mGame.mWindow;
    if (!window.GetRenderer())
        return;

    const auto title = window.CreateTexture(LoadCard(Card::Title).get(), false);
    if (!title)
        return;

    mGame.mPhase_Aborted = false;
    constexpr Card cards[] = {Card::License, Card::Title, Card::CreditsDesign, Card::CreditsSound,
        Card::CreditsProduction, Card::Sensible, Card::Virgin, Card::PanelComp,
        Card::SiliconSketches, Card::Title};
    // The European cartridge advances the attract sequence at 50 Hz.
    constexpr uint64 cardDuration = 5720;
    constexpr uint64 fadeDuration = 320;
    bool startedMusic = false;
    for (const auto card : cards) {
        if (card == Card::Title && !startedMusic) {
            mGame.Music_Play(eMusicCue::Title);
            mGame.Music_SetFullVolume();
            startedMusic = true;
        }
        const auto art = card == Card::Title ? cWindow::Texture(nullptr, SDL_DestroyTexture) :
            window.CreateTexture(LoadCard(card).get(), false);
        auto* texture = card == Card::Title ? title.get() : art.get();
        if (texture && PlayIntroCard(texture, 256, 224, cardDuration, fadeDuration))
            break;
    }
    mGame.mPhase_Aborted = false;
    mGame.mMouseButtonStatus = false;
}

cGraphics_SNES::Surface cGraphics_SNES::LoadCard(Card pCard) const {
    Surface image(SDL_CreateSurface(ScreenWidth, ScreenHeight, SDL_PIXELFORMAT_RGBA32), SDL_DestroySurface);
    if (!image)
        return image;

    const auto index = static_cast<size_t>(pCard);
    if (index >= std::size(Cards)) {
        const size_t page = index - std::size(Cards);
        if (page >= std::size(TextCards) || !DrawTextCard(image.get(), mResources, page))
            return {nullptr, SDL_DestroySurface};
        return image;
    }

    if (!DrawCardPicture(image.get(), mResources, Cards[index]))
        return {nullptr, SDL_DestroySurface};
    return image;
}

ConsoleResultArt cGraphics_SNES::LoadConsoleResultArt(bool pWon) const {
    // The ending tilemaps and background palettes are in separate LoROM banks.
    const size_t map = pWon ? 0x100000 : 0x110000;
    const CardData card{map, map + 0x642, pWon ? size_t{0x150000} : size_t{0x158000}, 32, 25, 3, 64};
    ConsoleResultArt art;
    art.mPicture.reset(SDL_CreateSurface(ScreenWidth, ScreenHeight, SDL_PIXELFORMAT_RGBA32));
    if (!art.mPicture || !DrawCardPicture(art.mPicture.get(), mResources, card))
        return {};

    const auto* text = mResources.Read(pWon ? 0x1fd9f : 0x1fdb8, 25);
    const auto* widths = mResources.Read(0x1f868, 128);
    const auto* palette = mResources.Read(0x2a0ee, 32);
    if (!text || !widths || !palette)
        return {};
    const auto* end = std::find(text, text + 25, 0xff);
    if (end == text + 25)
        return {};
    int width = 0;
    for (const auto* ch = text; ch != end; ++ch) {
        if (*ch != ' ' && (*ch < 'A' || *ch > 'Z'))
            return {};
        width += widths[*ch];
    }
    art.mCaption.reset(SDL_CreateSurface(width + 16, 24, SDL_PIXELFORMAT_RGBA32));
    if (!art.mCaption)
        return {};
    std::array<Uint32, 16> colors{};
    for (size_t i = 0; i < colors.size(); ++i)
        colors[i] = SnesColor(art.mCaption.get(), readLE<uint16>(palette + i * sizeof(uint16)));
    SDL_FillSurfaceRect(art.mCaption.get(), nullptr, SDL_MapSurfaceRGB(art.mCaption.get(), 0, 0, 0));

    int x = 0;
    for (const auto* ch = text; ch != end; ++ch) {
        if (*ch != ' ') {
            constexpr size_t resultFirstLetter = 407;
            const auto glyph = ReadMaskedFrame(mResources, resultFirstLetter + *ch - 'A', 16);
            const auto rows = std::min(glyph.mHeight, art.mCaption->h);
            const auto columns = std::min(glyph.mWidth, art.mCaption->w - x);
            for (int y = 0; y < rows; ++y) {
                auto* row = reinterpret_cast<Uint32*>(static_cast<uint8*>(art.mCaption->pixels) +
                                                    y * art.mCaption->pitch);
                for (int i = 0; i < columns; ++i)
                    if (const auto pixel = glyph.mPixels[y * glyph.mWidth + i])
                        row[x + i] = colors[pixel & 15];
            }
        }
        x += widths[*ch];
    }
    return art;
}

ConsoleRecruitmentArt cGraphics_SNES::LoadRecruitmentArt() const {
    constexpr int columns = 26;
    constexpr int rows = 23;
    const auto* tiles = mResources.Read(0x3a200, columns * rows * TileBytes);
    const auto* map = mResources.Read(0x458c8, columns * rows * sizeof(uint16));
    const auto* palette = mResources.Read(0x2a08e, 64 * sizeof(uint16));
    if (!tiles || !map || !palette)
        return {};

    ConsoleRecruitmentArt art;
    art.mScreenSize = {ScreenWidth, ScreenHeight};
    art.mWidth = columns * TileSize;
    art.mHeight = rows * TileSize;
    art.mPixels.resize(art.mWidth * art.mHeight);
    for (size_t i = 0; i < 64; ++i) {
        const auto rgb = readLE<uint16>(palette + i * 2);
        art.mPalette[i].mRed = (rgb & 31) << 1;
        art.mPalette[i].mGreen = ((rgb >> 5) & 31) << 1;
        art.mPalette[i].mBlue = ((rgb >> 10) & 31) << 1;
    }

    for (int ty = 0; ty < rows; ++ty) {
        for (int tx = 0; tx < columns; ++tx) {
            const auto entry = readLE<uint16>(map + (ty * columns + tx) * 2);
            const auto index = entry & 0x3ff;
            if (index >= columns * rows)
                return {};
            const auto* tile = tiles + index * TileBytes;
            for (int y = 0; y < TileSize; ++y) {
                const int row = (entry & 0x8000) ? TileSize - 1 - y : y;
                for (int x = 0; x < TileSize; ++x) {
                    const int bit = (entry & 0x4000) ? x : TileSize - 1 - x;
                    uint8 pixel = 0;
                    for (int plane = 0; plane < 4; ++plane)
                        pixel |= ((tile[row * 2 + (plane % 2) + (plane / 2) * 16] >> bit) & 1) << plane;
                    if (pixel)
                        pixel |= ((entry >> 10) & 7) << 4;
                    art.mPixels[(ty * TileSize + y) * art.mWidth + tx * TileSize + x] = pixel;
                }
            }
        }
    }

    const auto readFrame = [&](int frame, unsigned bank, std::vector<uint8>& pixels) -> SDL_Point {
        const auto bitmap = ReadMaskedFrame(mResources, frame, bank * 16);
        pixels.insert(pixels.end(), bitmap.mPixels.begin(), bitmap.mPixels.end());
        return {bitmap.mWidth, bitmap.mHeight};
    };

    constexpr int firstFrame = 491;
    for (int frame = 0; frame < ConsoleRecruitmentArt::RecruitFrames; ++frame) {
        const auto size = readFrame(firstFrame + frame, 2, art.mPixels);
        if (size.x != ConsoleRecruitmentArt::RecruitWidth || size.y != ConsoleRecruitmentArt::RecruitHeight)
            return {};
    }

    art.mHillAtlas = art.mSidebarAtlas = art.mPixels.size();
    art.mPixels.resize(art.mHillAtlas + 320 * 256);
    int atlasX = 0;
    int atlasY = 0;
    int rowHeight = 0;
    const auto pack = [&](int frame, unsigned bank, int width = 0, int height = 0) -> SDL_Rect {
        std::vector<uint8> pixels;
        const auto size = readFrame(frame, bank, pixels);
        if (!size.x)
            return {};
        width = width ? std::min(width, size.x) : size.x;
        height = height ? std::min(height, size.y) : size.y;
        if (atlasX + width > 320) {
            atlasX = 0;
            atlasY += rowHeight;
            rowHeight = 0;
        }
        if (atlasY + height > 256)
            return {};

        auto* target = art.mPixels.data() + art.mHillAtlas + atlasY * 320 + atlasX;
        for (int y = 0; y < height; ++y)
            std::copy_n(pixels.data() + y * size.x, width, target + y * 320);
        const SDL_Rect region{atlasX, atlasY, width, height};
        atlasX += width;
        rowHeight = std::max(rowHeight, height);
        return region;
    };

    for (int i = 0; i < 36; ++i)
        art.mGuiFrames[0x0d].push_back(pack(407 + i, 2));
    art.mGuiFrames[0x0e].push_back(pack(443, 2));
    for (size_t i = 0; i < art.mGraves.size(); ++i)
        art.mGraves[i] = pack(446 + static_cast<int>(i), 2);
    for (size_t i = 0; i < art.mForeground.size(); ++i)
        art.mForeground[i] = pack(563 + static_cast<int>(i), 2);
    for (int i = 0; i < 12; ++i)
        art.mTruck.push_back(pack(566 + i, 2));

    for (int i = 0; i < 20; ++i)
        art.mSidebarFrames[9 + i] = pack(9 + i, 3);
    for (int i = 0; i < 26; ++i)
        art.mSidebarFrames[0x29 + i] = pack(35 + i, 3, 4, 7);
    for (int i = 0; i < 10; ++i) {
        art.mSidebarFrames[0x43 + i] = pack(97 + i, 3, 4, 7);
        art.mSidebarFrames[0x67 + i] = pack(61 + i, 3, 4, 7);
    }
    art.mSidebarFrames[0xa9] = pack(163, 3);
    art.mSidebarFrames[0xab] = pack(165, 3);
    art.mSidebarFrames[0xac] = pack(166, 3);
    art.mSidebarFrames[0xad] = pack(167, 3);
    art.mSidebarFrames[0xae] = pack(168, 3);

    return art;
}

IndexedMapArt cGraphics_SNES::LoadTerrain(size_t pTerrain) const {
    constexpr size_t tileCount = MapTileRuleCount;
    constexpr size_t metatileDirectory = 0x58346;
    constexpr size_t paletteDirectory = 0x5e406;
    constexpr size_t subtileBytes = 32;
    constexpr size_t metatileBytes = 8;
    constexpr size_t paletteStride = 0x80;
    constexpr size_t paletteSize = 64;
    const auto pixels = mResources.LoadTerrainTiles(pTerrain);
    if (!pixels || pixels->size() % subtileBytes != 0)
        return {};
    const auto* metatiles = mResources.Read(metatileDirectory + pTerrain * tileCount * metatileBytes,
        tileCount * metatileBytes);
    const auto* palette = mResources.Read(paletteDirectory + pTerrain * paletteStride, paletteSize * 2);
    if (!metatiles || !palette)
        return {};

    std::vector<uint8> tiles(tileCount * 16 * 16);
    for (size_t i = 0; i < tileCount; ++i) {
        for (size_t quadrant = 0; quadrant < 4; ++quadrant) {
            const uint16 entry = readLE<uint16>(metatiles + i * metatileBytes + quadrant * 2);
            const size_t subtile = entry & 0x7ff;
            if (subtile >= pixels->size() / subtileBytes)
                return {};
            const auto* packed = pixels->data() + subtile * subtileBytes;
            auto* destination = tiles.data() + i * 256 + (quadrant / 2) * 128 + (quadrant % 2) * 8;
            for (size_t y = 0; y < 8; ++y) {
                for (size_t x = 0; x < 8; ++x) {
                    const size_t sourceX = (entry & 0x4000) ? 7 - x : x;
                    const size_t sourceY = (entry & 0x8000) ? 7 - y : y;
                    const auto pair = packed[sourceY * 4 + sourceX / 2];
                    const auto index = (sourceX % 2) ? (pair & 15) : (pair >> 4);
                    destination[y * 16 + x] = TerrainPaletteOffset + index;
                }
            }
        }
    }

    IndexedMapArt art;
    art.mTiles = std::move(tiles);
    art.mTerrainColors.resize(paletteSize);
    art.mTerrainColorStart = TerrainPaletteOffset;
    for (size_t i = 0; i < paletteSize; ++i)
        art.mTerrainColors[i] = ReadColor(palette + i * 2);
    return art;
}

namespace {

class MouseCapture {
    SDL_Window* mWindow;
    bool mRelative;
    bool mCursor;

public:
    explicit MouseCapture(SDL_Window* pWindow)
        : mWindow(pWindow), mRelative(SDL_GetWindowRelativeMouseMode(pWindow)), mCursor(SDL_CursorVisible()) {
        SDL_SetWindowRelativeMouseMode(mWindow, false);
        SDL_ShowCursor();
    }
    ~MouseCapture() {
        SDL_SetWindowRelativeMouseMode(mWindow, mRelative);
        if (!mCursor)
            SDL_HideCursor();
    }
};

enum class Page { Options, Controls };

} // namespace

void cGraphics_SNES::ShowRecruitmentOptions() {
    auto& game = mGame;
    if (!game.mWindow->GetRenderer() || !BriefingFont())
        return;

    const auto sceneSize = GetBriefingObjectivesLayout().mScreenSize;
    const MouseCapture mouseCapture(game.mWindow->GetWindow());
    const auto* version = game.mVersionCurrent;
    const auto resources = game.mResources;
    auto& controls = mResources.Controls();
    game.mWindow->SetSceneSize(sceneSize);
    game.mConsoleFrontendActive = true;
    const auto leave = [&game, version]() {
        if (game.mVersionCurrent == version)
            game.mWindow->SetScreenSize(version->GetScreenSize());
        game.mConsoleFrontendActive = false;
        game.mPhase_Aborted = false;
        game.mPhase_Aborted2 = false;
        game.mPhase_EscapeKeyAbort = false;
        game.mMouseButtonStatus = 0;
        game.mMouse_EventLastButtonsPressed = 0;
        game.mMouse_Button_Left_Toggle = 0;
        game.mMouse_Exit_Loop = false;
    };

    Page page = Page::Options;
    size_t option = 0;
    SDL_Scancode* binding = nullptr;
    const auto drawText = [&](std::string_view text, int y, bool underlined = false, int center = 128) {
        const std::string label(text);
        const int width = game.String_MeasureWidth(mFont_Underlined_Width, label);
        game.String_Print_Large(label, underlined, std::max(0, (2 * center - width) / 2), y);
    };
    const auto outline = [&](SDL_Rect rect) {
        game.Briefing_DrawBox(rect.x, rect.y, rect.w - 1, rect.h - 1, cSurface::BriefingFontLineColor);
    };
    while (!game.mExit) {
        SDL_Scancode key = SDL_SCANCODE_UNKNOWN;
        std::optional<cPosition> click;
        game.mWindow->Cycle();
        for (const auto& event : *game.mWindow->EventGet()) {
            if (event.mType == eEvent_KeyDown)
                key = static_cast<SDL_Scancode>(event.mButton);
            if (event.mType == eEvent_MouseLeftDown)
                click = event.mPosition;
        }
        game.eventsProcess();
        const bool enter = key == SDL_SCANCODE_RETURN || key == SDL_SCANCODE_KP_ENTER;
        const bool back = key == SDL_SCANCODE_ESCAPE;
        if (back) {
            game.mPhase_Aborted = false;
            game.mPhase_Aborted2 = false;
            game.mPhase_EscapeKeyAbort = false;
            if (binding)
                binding = nullptr;
            else if (page == Page::Options)
                return leave();
            else
                page = Page::Options;
            continue;
        }
        if (game.SettingsShortcut_Run(false)) {
            // F1 can replace the graphics and resource backends while the picker is open.
            if (game.mVersionCurrent != version || game.mResources != resources)
                return leave();
            continue;
        }

        const auto pointer = [&]() {
            const cWindow::Scene scene(*game.mWindow, sceneSize.getWidth(), sceneSize.getHeight());
            return scene.Pointer(click);
        }();
        const SDL_Point mouse{static_cast<int>(pointer.x), static_cast<int>(pointer.y)};
        const auto clicked = [&](SDL_Rect rect) { return click && SDL_PointInRect(&mouse, &rect); };
        const auto button = [&](std::string_view text, SDL_Rect rect, bool focused = false) {
            outline(rect);
            if (focused)
                outline({rect.x - 2, rect.y - 2, rect.w + 4, rect.h + 4});
            drawText(text, rect.y + (rect.h - 13) / 2, false, rect.x + rect.w / 2);
            return clicked(rect);
        };
        game.mSurface->clearBuffer();
        game.mSurface->paletteNew_SetToBlack();
        if (!game.mGraphics->ApplyBriefingFontPalette(*game.mSurface))
            return leave();

        if (page == Page::Options) {
            drawText("OPTIONS", 3, true);
            const std::string_view labels[]{"KEY DEFINE", controls.mStereo ? "STEREO ON" : "STEREO OFF", "EXIT"};
            if (key == SDL_SCANCODE_UP)
                option = (option + std::size(labels) - 1) % std::size(labels);
            else if (key == SDL_SCANCODE_DOWN)
                option = (option + 1) % std::size(labels);
            for (size_t i = 0; i < std::size(labels); ++i) {
                if (!button(labels[i], {68, 39 + static_cast<int>(i) * 40, 121, 18}, i == option) &&
                    !(enter && i == option))
                    continue;
                option = i;
                switch (i) {
                case 0: page = Page::Controls; break;
                case 1:
                    controls.mStereo = !controls.mStereo;
#ifndef OPENFODDER_NO_MIXER
                    if (auto* sound = dynamic_cast<cSound_SNES*>(game.mSound.get()))
                        sound->SetStereo(controls.mStereo);
#endif
                    break;
                case 2: return leave();
                }
            }
        } else {
            drawText("DEFINE KEYS", 3, true);
            drawText("MOVE", 41, false, 98);
            drawText("SHOOT", 81, false, 98);
            drawText("MAP", 121, false, 98);
            drawText("WEAPON", 161, false, 98);
            const bool move = button(controls.mSwapMouseButtons ? "R" : "L", {154, 39, 25, 18});
            const bool shoot = button(controls.mSwapMouseButtons ? "L" : "R", {154, 79, 25, 18});
            if (move || shoot)
                controls.mSwapMouseButtons = !controls.mSwapMouseButtons;
            const auto keyLabel = [](SDL_Scancode scancode) -> std::string_view {
                return scancode == SDL_SCANCODE_SPACE ? "SP" : SDL_GetScancodeName(scancode);
            };
            if (button(keyLabel(controls.mMap), {154, 119, 25, 18},
                       binding == &controls.mMap))
                binding = &controls.mMap;
            if (button(keyLabel(controls.mWeapon), {154, 159, 25, 18},
                       binding == &controls.mWeapon))
                binding = &controls.mWeapon;
            if (binding) {
                drawText("PRESS A LETTER OR SPACE", 191);
                if ((key >= SDL_SCANCODE_A && key <= SDL_SCANCODE_Z) || key == SDL_SCANCODE_SPACE) {
                    auto& other = binding == &controls.mMap ? controls.mWeapon : controls.mMap;
                    if (other == key)
                        other = *binding;
                    *binding = key;
                    binding = nullptr;
                }
            }
        }
        game.mSurface->Save();
        game.PresentFrame(*game.mSurface, FrameView::Viewport);
        SDL_Delay(10);
    }
    return leave();
}
