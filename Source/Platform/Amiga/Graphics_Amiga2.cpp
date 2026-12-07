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

void cGraphics_Amiga2::LoadGameplaySpriteSheets(cResources& pResources, const MapGraphicsAssets& pAssets) {
    mSpriteSheet_InGame2 = LoadRawSpriteSheet(pResources, pAssets.mHelicopterSheet, 0x151);
    mSpriteSheet_InGame1 = LoadRawSpriteSheet(pResources, pAssets.mArmySheet, 0x150);
}

void cGraphics_Amiga2::LoadBriefingGraphics(const eTileTypes pTileset) {
    const auto& tileset = mTileTypes[pTileset].mName;
    mImageMissionIntro = LoadSceneImage(*mGame.mResources, tileset + "PLAY");
    if (!mImageMissionIntro.mData->empty()) {
        mImageMissionIntro.mPlanes = 3;
        mImageMissionIntro.mDimension.mHeight = 300;
    }
    PrepareBriefingImage(tileset);
}

cGraphics::SpriteTable cGraphics_Amiga2::GameplaySpriteTable() const {
    return mSpriteSheetTypes_InGame_Amiga_CF2;
}

sImage cGraphics_Amiga2::LoadSceneImage(cResources& pResources, const std::string& pBasename) {
    sImage image;
    image.mData = pResources.fileGet(pBasename + ".RAW");
    if (image.mData->empty())
        return image;

    image.mPlanes = image.mData->size() == 51400 ? 5 : 4;
    image.mDimension = { 320, 256 };
    const auto palette = pResources.fileGet(EnsureExtension(pBasename, ".PAL"));
    image.LoadAmigaRgbPalette(palette->data(), palette->size());
    return image;
}

sImage cGraphics_Amiga2::LoadRawSpriteSheet(cResources& pResources, const std::string& pFilename, uint16 pHeight) {
    auto image = LoadSceneImage(pResources, pFilename);
    const size_t rowBytes = image.mDimension.mWidth / 8;
    if (image.mData->empty() || image.mData->size() < rowBytes * pHeight * image.mPlanes)
        return {};

    image.mDimension.mHeight = pHeight;
    return image;
}

void cGraphics_Amiga2::LoadUiSprites() {
    mImagePStuff = LoadSceneImage(*mGame.mResources, "PSTUFF");
    PreparePStuff();
}

void cGraphics_Amiga2::LoadServiceGraphics() {

    mImageService = LoadSceneImage(*mGame.mResources, "morphbig");
    mImageService.CopyPalette(mPalette, 64);
    mImageService.mDimension.mHeight = 0x150;
    mImageService.mPlanes = 5;

    mSpriteSheet_RankFont = LoadSceneImage(*mGame.mResources, "rankfont");
    CacheSpriteSheet(mImageService);
    CacheSpriteSheet(mSpriteSheet_RankFont);
}

void cGraphics_Amiga2::LoadAndDrawImage(const std::string& pFilename, unsigned int, size_t pBackColor) {
    auto image = LoadSceneImage(*mGame.mResources, pFilename);
    image.mDimension = { 320, 257 };
    image.CopyPalette(mPalette, 32);
    DrawLoadedImage(image, pBackColor);
}

void cGraphics_Amiga2::Recruit_Draw_Hill() {
    DrawRecruitHill();
}
