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
#include "MapTileDrawing.hpp"
#include "Map/Random.hpp"

void cFodder::Map_Add_Structure(const sStructure &pStructure, int16 pTileX, int16 pTileY)
{
    for (const auto &Piece : pStructure.mTiles)
    {
        MapTile_Set(pTileX + Piece.mX, pTileY + Piece.mY, Piece.mTileID);
    }

    // Add the sprites
    for (const auto &Sprite : pStructure.mSprites)
    {

        auto Sheet = mGraphics->GetSpriteFrame(eGFX_IN_GAME, Sprite.mSpriteID, 0);

        // - 0x40 because no sidebar
        Sprite_Add(Sprite.mSpriteID, ((pTileX) * 16) + (Sprite.mX - Sheet->mModX) - 0x40,
                   ((pTileY) * 16) + (Sprite.mY - Sheet->mModY));
    }
}

void cFodder::Map_Load_Sprites()
{
    Sprite_Clear_All();

    mSprites = mMapLoaded->getSprites();

    // Keep the last five slots available for phase text and engine bookkeeping.
    // Crowded maps also need working space for sprites spawned during play.
    const size_t configured = mParams->mSpritesMax;
    const size_t capacity = mSprites.size() + 5 > configured
        ? mSprites.size() + sFodderParameters::MIN_SPRITES_MAX
        : configured;
    mSprites.resize(capacity);

    Squad_Set_Squad_Leader();
    Map_Count_Sprites();
}

void cFodder::Map_Count_Sprites()
{
    uint16 HumanCount = 0;
    int16 dword_37ABC = 0x0A;

    mTroops_Enemy_Count = 0;
    mHostage_Count = 0;

    for (auto &Sprite : mSprites)
    {

        if (Sprite.mPosX == -1 || Sprite.mPosX == -32768)
            continue;

        Sprite.mSheetIndex = 0x7C;
        Sprite.field_32 = (HumanCount / 8);

        if (Sprite.mSpriteType == eSprite_Enemy_Leader || Sprite.mSpriteType == eSprite_Hostage)
        {

            ++mHostage_Count;
        }

        if (Sprite.mSpriteType == eSprite_Player)
        {
            ++HumanCount;
            Sprite.mWeaponFireTimer = 0;
        }
        else
        {
            if (Sprite.mSpriteType == eSprite_Enemy_Rocket)
            {
                Sprite.mPersonType = eSprite_PersonType_AI;
                ++mTroops_Enemy_Count;
            }
            else
            {
                if (Sprite.mSpriteType == eSprite_Enemy)
                    ++mTroops_Enemy_Count;
            }

            dword_37ABC += 0x0A;
            if (Sprite.mAIAggression > 4)
                dword_37ABC = 0;

            Sprite.mWeaponFireTimer = dword_37ABC;
        }
    }
}

void cFodder::Map_Create(sMapParams pParams)
{
    if (mVersionCurrent && mVersionCurrent->isAmigaPower())
        pParams.mTileSub = eTileSub_1;

    mMapLoaded = std::make_shared<cRandomMap>(pParams);

    mMap = mMapLoaded->getData();

    mMapTile_Ptr = (int32)((0x60 - 8) - (mMapLoaded->getWidth() * 2));
    mMapTile_DrawX = 0;
    mMapTile_DrawY = 0;

    // Clear current sprites
    Sprite_Clear_All();

    // Load the map specific resources
    Map_Load_Resources();
}

void cFodder::Map_Load()
{
    mMapLoaded = mGame_Data.mCampaign.getCMap(mGame_Data.mPhase_Current);
    if (!mMapLoaded)
    {
        const auto &platform = mVersionCurrent->mShortName;
        g_Debugger->Error("Could not load " + mGame_Data.mPhase_Current->mMapFilename +
                          " from " + platform + " campaign data.");
        Exit(1);
    }
    mMap = mMapLoaded->getData();

    if (!mMap->size())
        return;

    Map_Load_Resources();
}

void cFodder::Map_Collect_TileTracks()
{
    mMapTileTracks.clear();

    const int width = mMapLoaded->getWidth();
    const int height = mMapLoaded->getHeight();
    if (width <= 0 || height <= 0 || mMap->size() < MapTileDrawing::MapHeaderBytes)
        return;

    const auto *tiles = mMap->data() + MapTileDrawing::MapHeaderBytes;
    const size_t availableTiles = (mMap->size() - MapTileDrawing::MapHeaderBytes) / MapTileDrawing::TileEntryBytes;
    const size_t tileCount = std::min(static_cast<size_t>(width) * height, availableTiles);

    // The Amiga scan stops after recording ten nonzero markers.
    constexpr size_t maxTracks = 10;
    for (size_t index = 0; index < tileCount && mMapTileTracks.size() < maxTracks; ++index)
    {
        const uint16 tile = readLE<uint16>(tiles + index * MapTileDrawing::TileEntryBytes);
        const uint8 track = tile >> 13;
        if (track != 0)
            mMapTileTracks.emplace_back(static_cast<uint16>(index % width),
                                        static_cast<uint16>(index / width), track);
    }
}

void cFodder::Map_Load_Resources(bool pKeepTileRules)
{
    const auto tileFilename = [&](size_t offset)
    {
        return std::string(mMap->begin() + offset, mMap->begin() + offset + 11);
    };
    const auto baseFilename = tileFilename(0);
    const auto subFilename = tileFilename(0x10);
    const std::string baseStem = baseFilename.substr(0, 7);
    const std::string subStem = subFilename.substr(0, 7);

    MapGraphicsAssets assets;
    assets.mBaseFilename = baseFilename;
    assets.mSubFilename = subFilename;
    assets.mTerrainPalette = baseStem + ".pal";
    assets.mHelicopterSheet = baseStem.substr(0, 3) + "copt";
    assets.mArmySheet = subStem.substr(0, 3) + "army";

    const auto loadGraphics = [&]() {
        return mGraphics->LoadMapGraphics(*mResources, *mMapLoaded, assets);
    };

    if (!loadGraphics())
    {
        // Retail campaigns keep the same game when selecting compatible resources.
        const auto &campaign = mGame_Data.mCampaign;
        const auto *mapVersion = mVersionCurrent;
        const bool allowDemo = !campaign.isRandom();
        auto game = mCustom_Mode == eCustomMode_None ? campaign.GetRetailGame() : std::nullopt;
        if (mMainMenuActive)
            game = mapVersion->mGame;
        const auto tryVersion = [&](const sGameVersion *version) {
            if (!version || version == mapVersion || version == mVersionCurrent)
                return false;
            VersionSwitch(version, /*pReloadMapGraphics=*/false);
            return loadGraphics();
        };
        const bool defaultCompatible = mVersionDefault && mVersionDefault->mPlatform == mapVersion->mPlatform &&
            (!game || mVersionDefault->mGame == *game) && (allowDemo || !mVersionDefault->isDemo());

        if (!defaultCompatible || !tryVersion(mVersionDefault))
        {
            const auto *version = mVersions->GetForTileset(mMapLoaded->getTileType(),
                                                           mMapLoaded->getTileSub(), allowDemo, game, mapVersion->mPlatform);
            if (!tryVersion(version))
            {
                if (game)
                {
                    const auto &name = mMainMenuActive ? mapVersion->mName : campaign.getName();
                    g_Debugger->Error("Could not load compatible " + name + " graphics for " + baseFilename + ".");
                    Exit(1);
                }
                DataNotFound();
                return;
            }
        }

        mVersionReturnAfterPhase = true;
    }

    mGraphics->PaletteSet();
    if (pKeepTileRules)
        return;

    std::memset(mTile_Hit, 0, sizeof mTile_Hit);
    std::memset(mTile_BHit, 0, sizeof mTile_BHit);
    std::fill(std::begin(mTile_Destroy_Swap), std::end(mTile_Destroy_Swap), -1);

    const auto loadTileRules = [&](const std::string &stem, size_t firstTile, size_t endTile)
    {
        const auto load = [&](const char *extension, auto &table, bool wordData)
        {
            const auto data = mResources->fileGet(stem + extension);
            const size_t capacity = (std::min(endTile, std::size(table)) - firstTile) * sizeof(table[0]);
            const size_t size = std::min(data->size(), capacity);
            const size_t copySize = wordData ? size & ~size_t{1} : size;
            if (copySize == 0)
                return;
            auto *destination = reinterpret_cast<uint8 *>(&table[firstTile]);
            std::memcpy(destination, data->data(), copySize);
            if (wordData)
                tool_EndianSwap(destination, copySize);
        };

        load(".hit", mTile_Hit, true);
        load(".bht", mTile_BHit, false);
        load(".swp", mTile_Destroy_Swap, true);
    };

    loadTileRules(baseStem, 0, MapSubBankFirstTile);
    loadTileRules(subStem, MapSubBankFirstTile, std::size(mTile_Hit));
}

void cFodder::MapTile_UpdateFromCamera()
{
    mMapTile_SpeedX = mCamera_TileSpeedX;
    mMapTile_SpeedY = mCamera_TileSpeedY;
    mMapTile_TargetX = mCameraX;
    mMapTile_TargetY = mCameraY;
    mMapTile_MoveDirectionX = mCamera_MoveDirectionX;
    mMapTile_MoveDirectionY = mCamera_MoveDirectionY;
}

void cFodder::Map_Overview_Prepare()
{
    if (mParams->mUnitTesting)
        return;

    mSurfaceMapOverview.reset();
    const int columns = mMapLoaded->getWidth();
    const int rows = mMapLoaded->getHeight();
    if (columns <= 0 || rows <= 0)
        return;

    const int sideTiles = std::max(columns, rows);
    const auto sidePixels = static_cast<uint64>(sideTiles) * MapTileDrawing::TileSize;
    constexpr uint64 maxPixels = 0x7FFFFFFE;
    if (sidePixels > maxPixels / sidePixels)
        return;

    mSurfaceMapLeft = sideTiles / 2 - columns / 2;
    mSurfaceMapTop = sideTiles / 2 - rows / 2;
    mSurfaceMapOverview = std::make_unique<cSurface>(sidePixels, sidePixels);
    mGraphics->DrawMapOverview(*mSurfaceMapOverview, mSurfaceMapLeft, mSurfaceMapTop);
}

int16 cFodder::Map_Sprite_Check_Around_Position(sSprite *pSprite)
{
    constexpr std::pair<int16, int16> offsets[] = {{-13, 10}, {-13, 20}, {-7, 10}, {-7, 20}};
    for (auto [offsetY, offsetX] : offsets)
    {
        const int16 terrain = Map_Terrain_Get_Type_And_Walkable(pSprite, offsetY, offsetX);
        if (terrain != 0)
            return terrain;
    }

    return 0;
}

int16 cFodder::Map_Get_Distance_BetweenSprites_Within_Window(const sSprite *pSprite, const sSprite *pSprite2)
{
    auto X1 = pSprite->mPosX;
    auto Y1 = pSprite->mPosY;

    auto X2 = pSprite2->mPosX;
    auto Y2 = pSprite2->mPosY;

    return Map_Get_Distance_BetweenPoints_Within_Window(X1, Y1, X2, Y2);
}

namespace
{
constexpr int16 distanceOutsideLimit = 1000;

int16 DistanceWithinLimit(int16 &x, const int16 &y, int16 &x2, int16 &y2, int limit, int16 outsideDistance)
{
    x2 -= x;
    if (x2 < 0)
        x2 = -x2;

    if (x2 >= limit)
    {
        x = outsideDistance;
        return outsideDistance;
    }

    y2 -= y;
    if (y2 < 0)
        y2 = -y2;

    if (y2 >= limit)
    {
        x = outsideDistance;
        return outsideDistance;
    }

    int scaleShift = 0;
    while (x2 > 31 || y2 > 31)
    {
        x2 >>= 1;
        y2 >>= 1;
        ++scaleShift;
    }

    y2 <<= 5;
    y2 |= x2;
    // Clear x before reading the index in case x and y2 alias.
    x = 0;
    x = mMap_Distance_Calculations[y2];
    x <<= scaleShift;
    return x;
}
}

int16 cFodder::Map_Get_Distance_BetweenPoints_Within_Window(int16 &pX, int16 pY, int16 &pX2, int16 &pY2)
{
    return DistanceWithinLimit(pX, pY, pX2, pY2, getWindowWidth(), distanceOutsideLimit);
}

int16 cFodder::Map_PathCheck_CalculateTo(int16 &pX1, int16 &pY1, int16 &pX2, int16 &pY2)
{
    pX1 >>= 4;
    pY1 >>= 4;
    pX2 >>= 4;
    pY2 >>= 4;

    int16 Data18 = 2;

    int16 RowBytes = mMapLoaded->getWidth();
    RowBytes <<= 1;

    mCheckPattern_Position.mX = pX1;
    mCheckPattern_Position.mY = pY1;

    Map_PathCheck_BuildPath(pX1, pY1, pX2, pY2, Data18, RowBytes);

    return Map_PathCheck_IsWalkable(pX1);
}

void cFodder::Map_PathCheck_BuildPath(int16 &pX1, int16 &pY1, int16 &pX2, int16 &pY2, int16 &pColumnWidth, int16 &pRowWidth)
{
    int16 deltaX = pX2 - pX1;
    int16 deltaY = pY2 - pY1;
    const int16 targetX = pX2;

    int16 horizontalStep;
    if (deltaX < 0)
    {
        horizontalStep = -pColumnWidth;
        deltaX = -deltaX;
        pColumnWidth = -1;
    }
    else
    {
        horizontalStep = pColumnWidth;
        pColumnWidth = 1;
    }

    int16 verticalStep;
    if (deltaY < 0)
    {
        verticalStep = -pRowWidth;
        deltaY = -deltaY;
        pRowWidth = -1;
    }
    else
    {
        verticalStep = pRowWidth;
        pRowWidth = 1;
    }

    // Use pX2 as the error accumulator. Start with a horizontal step on a flat path.
    pX2 = deltaY == 0 ? -1 : 0;
    mMap_PathToDest.clear();

    while (pX1 != targetX || pY1 != pY2)
    {
        if (pX2 >= 0)
        {
            pY1 += pRowWidth;
            pX2 -= deltaX;
            mMap_PathToDest.push_back(verticalStep);
        }
        else
        {
            pX1 += pColumnWidth;
            pX2 += deltaY;
            mMap_PathToDest.push_back(horizontalStep);
        }
    }
}

int16 cFodder::Map_PathCheck_IsWalkable(int16 &pTileHit)
{
    const int32 startTile = mCheckPattern_Position.mY * mMapLoaded->getWidth() + mCheckPattern_Position.mX;
    const auto *mapStart = mMap->data();
    const auto *mapEnd = mapStart + mMap->size();
    const auto *mapTile = mapStart + MapTileDrawing::MapHeaderBytes + startTile * MapTileDrawing::TileEntryBytes;

    for (size_t index = 0; index < mMap_PathToDest.size(); ++index)
    {
        int16 step = mMap_PathToDest[index];
        // When two nonzero steps are consecutive, check terrain after both steps.
        if (step != 0 && index + 1 < mMap_PathToDest.size() && mMap_PathToDest[index + 1] != 0)
        {
            mapTile += step;
            step = mMap_PathToDest[++index];
        }
        mapTile += step;

        const uint16 tileId = mapTile > mapStart && mapTile < mapEnd ? readLE<uint16>(mapTile) : 0;
        pTileHit = mTile_Hit[tileId & 0x1FF];
        if (pTileHit >= 0)
        {
            pTileHit &= 0x0F;
            if (mTiles_NotWalkable[pTileHit])
            {
                pTileHit = -1;
                return -1;
            }
        }
    }

    pTileHit = 0;
    return 0;
}

/**
 * Calculate the distance between two points on the map
 *
 * @return Distance between points
 */
int16 cFodder::Map_Get_Distance_BetweenPoints(int16 &pPosX, int16 &pPosY, int16 &pPosX2, int16 &pDistanceMax, int16 &pPosY2)
{
    pPosX2 -= pPosX;
    if (pPosX2 < 0)
        pPosX2 = -pPosX2;

    if (pPosX2 >= pDistanceMax)
    {
        pPosX = distanceOutsideLimit;
        return distanceOutsideLimit;
    }

    pPosY2 -= pPosY;
    if (pPosY2 < 0)
        pPosY2 = -pPosY2;

    if (pPosY2 >= pDistanceMax)
    {
        pPosX = distanceOutsideLimit;
        return distanceOutsideLimit;
    }

    // The caller's limit becomes the scale shift once both deltas pass the cutoff.
    pDistanceMax = 0;
    while (pPosX2 > 31 || pPosY2 > 31)
    {
        pPosX2 >>= 1;
        pPosY2 >>= 1;
        ++pDistanceMax;
    }

    pPosY2 <<= 5;
    pPosY2 |= pPosX2;
    // Clear pPosX before reading the index in case pPosX and pPosY2 alias.
    pPosX = 0;
    pPosX = mMap_Distance_Calculations[pPosY2];
    pPosX <<= pDistanceMax;
    return pPosX;
}

int32 cFodder::Map_Get_Distance_BetweenPositions(cPosition pPos1, cPosition pPos2, int32 pDistanceMax)
{
    pPos2.mX -= pPos1.mX;
    if (pPos2.mX < 0)
        pPos2.mX = -pPos2.mX;

    if (pPos2.mX >= pDistanceMax)
        return distanceOutsideLimit;

    pPos2.mY -= pPos1.mY;
    if (pPos2.mY < 0)
        pPos2.mY = -pPos2.mY;

    if (pPos2.mY >= pDistanceMax)
        return distanceOutsideLimit;

    int scaleShift = 0;
    while (pPos2.mX > 31 || pPos2.mY > 31)
    {
        pPos2.mX >>= 1;
        pPos2.mY >>= 1;
        ++scaleShift;
    }

    const int index = (pPos2.mY << 5) | pPos2.mX;
    if (static_cast<size_t>(index) >= std::size(mMap_Distance_Calculations) - 1)
        return distanceOutsideLimit;

    return mMap_Distance_Calculations[index] << scaleShift;
}

/**
 *
 * @param pY
 * @param pX        Returns Terrain Type
 *
 * @return False if can walk
 */
int16 cFodder::Map_Terrain_Get_Type_And_Walkable(int16 &pY, int16 &pX)
{
    int16 Data10 = pY;
    int16 Data14 = pX;

    return Map_Terrain_Get(pY, pX, Data10, Data14);
}

/**
 *
 * @param pSprite
 * @param pY
 * @param pX        Returns Terrain Type
 *
 * @return False if can walk
 */
int16 cFodder::Map_Terrain_Get_Type_And_Walkable(sSprite *pSprite, int16 &pY, int16 &pX)
{
    pY += pSprite->mPosY;
    if (pY >= 0)
    {

        int16 Data14 = pY;
        pX += pSprite->mPosX;
        if (pX >= 0)
        {
            int16 Data10 = pX;

            return Map_Terrain_Get(pY, pX, Data10, Data14);
        }
    }

    pY = -1;
    pX = 0;

    return 0;
}

int16 cFodder::Tile_GetTerrainFeature(const int16 pTileID, int16 pX, int16 pY)
{
    // There is two tables, the HIT and the BHIT
    // HIT contains the type of terrain used by a tile, a value < 0 indicates
    // the tile contains two terrain types.
    // This is determined by looking up the terrain type and row
    //  then checking if a bit is set for the column.
    //  The bit being set, means we use the upper 4 bits as the terrain type
    //  Not being set, means we use the lower 4 bits

    int16 TerrainType = mTile_Hit[pTileID];

    if (TerrainType < 0)
    {
        pX >>= 1;
        pX &= 0x07;

        int16 TilePixel = 7;
        TilePixel -= pX;

        // Y
        pY >>= 1;
        pY &= 0x07;

        int8 RowTerrainType = mTile_BHit[pTileID][pY];

        // If the bit for this X position is set, we use the UpperBits for the terrain type
        if (RowTerrainType & (1 << TilePixel))
            TerrainType >>= 4;
    }

    return (TerrainType & 0x0F);
}

namespace
{
int16 ReadTerrainTileId(const cMapData &map, const std::vector<uint8> &data, unsigned int x, unsigned int y)
{
    const unsigned int column = x / MapTileDrawing::TileSize;
    const unsigned int row = y / MapTileDrawing::TileSize;
    const int width = map.getWidth();

    // Preserve the linear lookup at column == width.
    if (column > static_cast<unsigned int>(width) || row > static_cast<unsigned int>(map.getHeight()))
        return -1;

    const int64 tile = static_cast<int64>(row) * width + column;
    const int64 byteOffset = MapTileDrawing::MapHeaderBytes + tile * MapTileDrawing::TileEntryBytes;
    if (byteOffset + MapTileDrawing::TileEntryBytes > static_cast<int64>(data.size()))
        return -1;

    return readLE<uint16>(data.data() + byteOffset) & 0x1FF;
}
}

int16 cFodder::Map_Terrain_Get(int16 &pY, int16 &pX, int16 &pData10, int16 &pData14)
{
    const int16 tileId = ReadTerrainTileId(*mMapLoaded, *mMap, pX, pY);
    if (tileId < 0)
        return 0;

    const int16 terrainType = Tile_GetTerrainFeature(tileId, pData10, pData14);
    pY = mTiles_NotWalkable[terrainType];
    pX = terrainType;
    return mTiles_NotWalkable[terrainType];
}

int16 cFodder::Map_Terrain_Get(unsigned int pX, unsigned int pY)
{
    const int16 tileId = ReadTerrainTileId(*mMapLoaded, *mMap, pX, pY);
    if (tileId < 0)
        return -1;

    return Tile_GetTerrainFeature(tileId, pX % MapTileDrawing::TileSize, pY % MapTileDrawing::TileSize);
}

int16 cFodder::Map_Terrain_GetMoveable_WithCache(const int8 *pMovementData, int16 &pX, int16 &pY, int16 &pData10, int16 &pData14)
{
    pData10 = pX;
    pData14 = pY;

    return Map_Terrain_Get_Moveable(pMovementData, pX, pY);
}

int16 cFodder::Map_Terrain_Get_Moveable(const int8 *pMovementData, int16 &pX, int16 &pY)
{
    uint32 DataC = pY;
    uint32 Data8 = pX;

    if (pY < 0)
        DataC = 0;
    if (pX < 0)
        Data8 = 0;

    DataC >>= 4;

    DataC *= mMapLoaded->getWidth();
    Data8 >>= 4;

    DataC += Data8;
    DataC <<= 1;

    if (mMap->data() + 0x60 + DataC >= mMap->data() + mMap->size())
        return pMovementData[0];

    int16 Data0 = readLE<uint16>(mMap->data() + 0x60 + DataC);
    Data0 &= 0x1FF;

    int16 Data4 = mTile_Hit[Data0];

    if (Data4 >= 0)
    {
        Data4 &= 0x0F;
        return pMovementData[Data4];
    }

    Data8 = Data4;
    Data4 &= 0x0F;

    Data0 = pMovementData[Data4];
    Data8 >>= 4;
    Data8 &= 0x0F;

    Data0 |= pMovementData[Data8];

    pX = Data8;
    pY = DataC;
    return Data0;
}

void cFodder::Map_Distance_Within_DoubleWindow(int16 &pX, int16 &pY, int16 &pX2, int16 &pY2)
{
    const int distanceLimit = getWindowWidth() * 2;
    DistanceWithinLimit(pX, pY, pX2, pY2, distanceLimit, static_cast<int16>(distanceLimit));
}

bool cFodder::MapTile_Update_Position()
{
    MapTile_Update_Y();
    MapTile_Update_X();

    int16 TileColumns = mMapTile_DrawX - mMapTile_Column_CurrentScreen;
    int16 TileRows = mMapTile_DrawY - mMapTile_Row_CurrentScreen;

    mMapTile_Column_CurrentScreen = mMapTile_DrawX;
    mMapTile_Row_CurrentScreen = mMapTile_DrawY;

    if (TileColumns)
    {
        if (TileColumns < 0)
            MapTile_Move_Left(-TileColumns);
        else
            MapTile_Move_Right(TileColumns);
    }

    if (TileRows)
    {
        if (TileRows < 0)
            MapTile_Move_Up(-TileRows);
        else
            MapTile_Move_Down(TileRows);
    }

    if (TileColumns || TileRows)
    {
        // if (!mStartParams->mDisableVideo)
        //     mGraphics->DrawVisibleMap();
        return true;
    }

    return false;
}

void cFodder::MapTile_Move_Right(int16 pPanTiles)
{
    for (; pPanTiles > 0; --pPanTiles)
    {

        ++mMapTile_ColumnOffset;
        mMapTile_ColumnOffset &= 0x0F;
        if (!mMapTile_ColumnOffset)
        {
            mMapTile_Ptr += 2;
            ++mMapTile_MovedHorizontal;
        }
    }
}

void cFodder::MapTile_Move_Left(int16 pPanTiles)
{
    for (; pPanTiles > 0; --pPanTiles)
    {

        --mMapTile_ColumnOffset;
        mMapTile_ColumnOffset &= 0x0F;
        if (mMapTile_ColumnOffset == 0x0F)
        {
            mMapTile_Ptr -= 2;
            --mMapTile_MovedHorizontal;
        }
    }
}

void cFodder::MapTile_Move_Down(int16 pPanTiles)
{
    for (; pPanTiles > 0; --pPanTiles)
    {

        ++mMapTile_RowOffset;
        mMapTile_RowOffset &= 0x0F;
        if (!mMapTile_RowOffset)
        {
            mMapTile_Ptr += (mMapLoaded->getWidth() << 1);
            ++mMapTile_MovedVertical;
        }
    }
}

void cFodder::MapTile_Move_Up(int16 pPanTiles)
{
    for (; pPanTiles > 0; --pPanTiles)
    {

        --mMapTile_RowOffset;
        mMapTile_RowOffset &= 0x0F;
        if (mMapTile_RowOffset == 0x0F)
        {
            mMapTile_Ptr -= (mMapLoaded->getWidth() << 1);
            --mMapTile_MovedVertical;
        }
    }
}

void cFodder::MapTile_Update_Y()
{
    int16 Data0 = mMapTile_MoveDirectionY;

    if (Data0 < 0)
        Data0 = -1;
    else
        Data0 = 1;
    // Direction Change?
    if (Data0 != mMapTile_MoveDirectionY_Previous)
    {
        mMapTile_MoveDirectionY_Previous = Data0;
        Data0 = mMapTile_SpeedY >> 16;
        int16 Data4 = mMapTile_SpeedY_Previous;

        Data0 >>= 4;
        Data4 >>= 4;
        if (Data4 != Data0)
            return;
    }

    mCamera_MovePauseY = 0;
    mMapTile_DrawY = mMapTile_TargetY >> 16;
    mMapTile_SpeedY_Previous = mMapTile_SpeedY >> 16;
}

void cFodder::MapTile_Update_X()
{
    int16 Data0 = mMapTile_MoveDirectionX;

    if (Data0 < 0)
        Data0 = -1;
    else
        Data0 = 1;

    if (Data0 != mMapTile_MoveDirectionX_Previous)
    {
        mMapTile_MoveDirectionX_Previous = Data0;
        Data0 = mMapTile_SpeedX >> 16;
        int16 Data4 = mMapTile_SpeedX_Previous;
        Data0 >>= 4;
        Data4 >>= 4;
        if (Data0 != Data4)
            return;
    }

    mCamera_MovePauseX = 0;
    mMapTile_DrawX = mMapTile_TargetX >> 16;
    mMapTile_SpeedX_Previous = mMapTile_SpeedX >> 16;
}

namespace
{
int64 CameraTileByteOffset(const cMapData &map, int32 cameraOffset, size_t x, size_t y)
{
    const int width = map.getWidth();
    if (x > static_cast<size_t>(width) || y > static_cast<size_t>(map.getHeight()))
        return -1;

    const int64 tile = (static_cast<int64>(y) + 1) * width + static_cast<int64>(x);
    return cameraOffset + tile * MapTileDrawing::TileEntryBytes;
}
}

int32 cFodder::MapTile_Get(const size_t pTileX, const size_t pTileY)
{
    const int64 byteOffset = CameraTileByteOffset(*mMapLoaded, mMapTile_Ptr, pTileX, pTileY);
    if (byteOffset < 0 || byteOffset + MapTileDrawing::TileEntryBytes > static_cast<int64>(mMap->size()))
        return -1;

    return readLE<int16>(mMap->data() + byteOffset);
}

/**
 * Sets a map tile to a certain ID, positioned based on the current camera
 */
void cFodder::MapTile_Set(const size_t pTileX, const size_t pTileY, const size_t pTileID)
{
    const int64 byteOffset = CameraTileByteOffset(*mMapLoaded, mMapTile_Ptr, pTileX, pTileY);
    if (byteOffset < 0 || byteOffset + MapTileDrawing::TileEntryBytes > static_cast<int64>(mMap->size()))
        return;

    writeLEWord(mMap->data() + byteOffset, static_cast<uint16>(pTileID));
}

void cFodder::Map_Destroy_Tiles()
{
    if (mMap_Destroy_Tiles_Countdown)
    {
        --mMap_Destroy_Tiles_Countdown;
        return;
    }

    for (const auto tile : mMap_Destroy_Tiles)
    {
        // A negative Y forces an explosion even for an indestructible tile.
        const bool forceExplosion = tile.mY < 0;
        const int32 pixelY = forceExplosion ? -tile.mY : tile.mY;
        mMap_Destroy_Tile_X = tile.mX;
        mMap_Destroy_Tile_Y = pixelY;

        const int32 column = tile.mX >> 4;
        const int32 row = pixelY >> 4;
        const int32 tileIndex = row * mMapLoaded->getWidth() + column;
        const size_t byteOffset = MapTileDrawing::MapHeaderBytes + tileIndex * MapTileDrawing::TileEntryBytes;
        if (byteOffset >= mMap->size())
            continue;

        auto *mapTile = mMap->data() + byteOffset;
        const uint16 tileId = readLE<uint16>(mapTile) & 0x1FF;
        if (tileId >= std::size(mTile_Destroy_Swap))
            continue;

        const int16 replacementTile = mTile_Destroy_Swap[tileId];
        if (replacementTile < 0)
            continue;

        if (!forceExplosion)
        {
            const int16 *indestructible = mTiles_Indestructible[mMapLoaded->getTileType()];
            while (*indestructible >= 0 && *indestructible != tileId)
                ++indestructible;
            if (*indestructible >= 0)
                continue;
        }

        // Keep the queue intact so this explosion can be retried.
        if (Sprite_Create_Building_Explosion_Wrapper(mMap_Destroy_Tile_X, mMap_Destroy_Tile_Y))
            return;

        mMap_Destroy_Tiles_Countdown = 1;
        writeLEWord(mapTile, replacementTile);
        mMap_Destroy_Tile_LastTile = replacementTile;

        const auto processed = std::find(mMap_Destroy_Tiles.begin(), mMap_Destroy_Tiles.end(), tile);
        mMap_Destroy_Tiles.erase(mMap_Destroy_Tiles.begin(), processed + 1);
        return;
    }

    mMap_Destroy_Tiles.clear();
}

/**
 * Check the distance between the provided sprite, and the squad leader
 *
 * @param pSprite
 * @param pData0
 *
 * @return 0 if within range, 1 if not
 */
int16 cFodder::Map_Get_Distance_Between_Sprite_And_Squadleader(sSprite *pSprite, int16 &pData0)
{
    int16 Data4, Data8, DataC, Data10;

    // Current Squad in vehicle?
    if (mSquad_CurrentVehicle)
        return 1;

    // No Squad Leader?
    if (mSquad_Leader == INVALID_SPRITE_PTR || mSquad_Leader == 0)
        return 1;

    // Vehicle?
    if (mSquad_Leader->mInVehicle)
        return 1;

    // Anim playing?
    if (mSquad_Leader->mAnimState)
        return 1;

    pData0 = pSprite->mPosX;

    Data4 = pSprite->mPosY;
    Data8 = mSquad_Leader->mPosX;
    DataC = mSquad_Leader->mPosY;
    Data10 = 0x20;

    DataC += 2;

    Map_Get_Distance_BetweenPoints(pData0, Data4, Data8, Data10, DataC);
    if (pData0 >= 6)
        return 1;

    Data4 = 0;
    return 0;
}

void cFodder::MapTiles_ResetScrollState()
{
    mMapTile_ColumnOffset = 0;
    mMapTile_RowOffset = 0;

    // 0x60 - SidebarWidth - MapWidth
    mMapTile_Ptr = (0x60 - 8) - (mMapLoaded->getWidth() << 1);

    // No sidebar in OFED
#ifdef _OFED
    mMapTile_Ptr += 8;
#endif

    mMapTile_MovedHorizontal = 0;
    mMapTile_MovedVertical = 0;
    mMapTile_Column_CurrentScreen = 0;
    mMapTile_Row_CurrentScreen = 0;
}
