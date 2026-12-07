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
#include "ILBM.hpp"
#include <algorithm>

namespace {

sImage DecodeRawScreen(const std::vector<uint8>& pFile) {
	sImage image;
	image.mDimension = { 320, 257 };
	image.mPlanes = pFile.size() == 51464 ? 5 : 4;
	const size_t colors = size_t{1} << image.mPlanes;
	const size_t paletteBytes = colors * 2;
	const size_t pixelBytes = 40 * 257 * image.mPlanes;
	if (pFile.size() < paletteBytes + pixelBytes)
		return {};

	image.LoadPalette_Amiga(pFile.data(), colors);
	image.mData->assign(pFile.begin() + paletteBytes, pFile.end());
	return image;
}

} // namespace

void cGraphics_Amiga::LoadUiSprites() {
    if (mGame.mVersionCurrent->isConsole())
        return;
	mImagePStuff = LoadIlbm(*mGame.mResources, "pstuff.lbm");
	PreparePStuff();
}

void cGraphics_Amiga::PreparePStuff() {
	mImageFonts = mImagePStuff;
	CacheSpriteSheet(mImagePStuff);
}

void cGraphics_Amiga::LoadSpriteFont() {
    if (mGame.mVersionCurrent->isConsole())
        return;

	mImageFonts.mData = g_Resource->fileGet("FONT.RAW");
	if (mImageFonts.mData->empty()) {
		mIndexedSpriteSheets.erase(mImageFonts.GetHeader());
		return;
	}

	// Load the palette
	mImageFonts.LoadPalette_Amiga(mImageFonts.mData->data(), 16);

	// Remove the palette
	mImageFonts.mData->erase(mImageFonts.mData->begin(), mImageFonts.mData->begin() + 0x20);


	//
	mImageFonts.mDimension.mWidth = 0x140;
	mImageFonts.mDimension.mHeight = 0x100;
	mImageFonts.mPlanes = 4;
	CacheSpriteSheet(mImageFonts);

}

void cGraphics_Amiga::LoadAndDrawImage(const std::string& pFilename, unsigned int, size_t pBackColor) {
	const auto file = g_Resource->fileGet(EnsureExtension(pFilename, ".raw"));
	if (!file)
		return;

	auto image = ILBM::IsForm(*file) ? ILBM::Decode(*file) : DecodeRawScreen(*file);
	if (image.mData->empty())
		return;

	image.CopyPalette(mPalette, size_t{1} << image.mPlanes);
	DrawLoadedImage(image, pBackColor);
}

void cGraphics_Amiga::DrawLoadedImage(sImage& pImage, size_t pBackColor) {
	const SpriteSource source{ pImage.mData->data(), 0, pImage.GetHeader() };
	mSurface->clearBuffer(pBackColor);
	DrawImageRegion({ source, 16, 16, static_cast<int16>(pImage.mDimension.mWidth >> 3),
		static_cast<int16>(pImage.mDimension.mHeight) });
}

void cGraphics_Amiga::UseDemoCursorPalette(bool pEnabled) {
	mCursorPalette = pEnabled ? 0x10 : 0xE0;
}

void cGraphics_Amiga::LoadP2CursorPalette() {
	if (mP2CursorPaletteLoaded)
		return;

	// Load the base tileset palette (afxbase.pal). Not all versions have it,
	// so try the current version first, then search all installed versions.
	tSharedBuffer palFile;
	const std::string filename = "afxbase.pal";

	// Fast path: current version
	palFile = g_Resource->fileGet(filename);

	// Fallback: search all installed versions
	if (!palFile || palFile->empty()) {
		auto versions = g_ResourceMan->GetAvailable();
		for (auto* ver : versions) {
			std::string path = g_ResourceMan->GetFilePath(ver, filename);
			if (path.empty())
				continue;
			palFile = g_ResourceMan->FileRead(path);
			if (palFile && !palFile->empty())
				break;
		}
	}

	if (!palFile || palFile->empty())
		return;

	LoadAmigaPalette(mP2CursorPalette, palFile->data(), std::min(palFile->size() / 2, std::size(mP2CursorPalette)));
	mP2CursorPaletteLoaded = true;
}

void cGraphics_Amiga::ApplyMapPalette(cSurface& pTarget) {
	pTarget.paletteSet(mPalette, 0, mIndexedTerrain.empty() ? 64 : 0xB0);
	pTarget.paletteSet(mImagePStuff.mPalette, 0xE0, 16);
	pTarget.paletteSet(mImageHillBackground.mPalette, 0xD0, 16);
	pTarget.paletteSet(mImageFonts.mPalette, 0xF0, 16);
}

void cGraphics_Amiga::PaletteSetOverview(cSurface& pTarget) {
    if (mGame.mVersionCurrent->isConsole())
        PaletteSet(&pTarget);
    else
        ApplyMapPalette(pTarget);
	pTarget.surfaceSetToPaletteNew();
}

void cGraphics_Amiga::PaletteBriefingSet() {

	mSurface->paletteSet(mImageMissionIntro.mPalette, 0, 0xFF);
	mSurface->paletteSet(mImageFonts.mPalette, 0xF0, 16);
}

void cGraphics_Amiga::PaletteSet(cSurface* pTarget) {
	if (!pTarget)
		pTarget = mSurface;

	ApplyMapPalette(*pTarget);
	pTarget->paletteSet(mImageHillBackground.mPalette, 0xB0, 16); // Save and load screens
	if (mP2CursorPaletteLoaded) {
		pTarget->paletteSet(mP2CursorPalette, 0x40, 32, true);
		pTarget->paletteSet(mP2CursorPalette, 0x40, 32);
	}
    if (mGame.mVersionCurrent->isConsole()) {
        cPalette cursor;
        cursor.mRed = cursor.mGreen = cursor.mBlue = 63;
        pTarget->paletteSet(&cursor, 0xEF, 1);
    }
    ApplyConsoleRecruitmentPalette(*pTarget);
}

sImage cGraphics_Amiga::LoadIlbm(cResources& pResources, const std::string& pFilename) {
	const auto file = pResources.fileGet(pFilename);
	return file ? ILBM::Decode(*file) : sImage{};
}

sImage cGraphics_Amiga::LoadSceneImage(cResources& pResources, const std::string& pBasename) {
	return LoadIlbm(pResources, pBasename + ".lbm");
}

void cGraphics_Amiga::LoadIndexedMapGraphics(IndexedMapArt art) {
    if (!art.mArmy.mData->empty() && !art.mCopt.mData->empty()) {
        mSpriteSheet_InGame1 = std::move(art.mArmy);
        mSpriteSheet_InGame2 = std::move(art.mCopt);
        CacheSpriteSheet(mSpriteSheet_InGame1);
        CacheSpriteSheet(mSpriteSheet_InGame2);
        auto& armyPixels = mIndexedSpriteSheets.at(mSpriteSheet_InGame1.GetHeader()).mPixels;
        auto& coptPixels = mIndexedSpriteSheets.at(mSpriteSheet_InGame2.GetHeader()).mPixels;

        mIndexedTerrain = std::move(art.mTiles);
        RemapIndexedPalette(mSpriteSheet_InGame1.mPalette, mPalette, 0xB0,
            { &mIndexedTerrain, &armyPixels, &coptPixels }, mP2CursorPaletteLoaded);
        return;
    }

    mIndexedTerrain = std::move(art.mTiles);
    std::copy(art.mTerrainColors.begin(), art.mTerrainColors.end(), mPalette + art.mTerrainColorStart);
}

bool cGraphics_Amiga::LoadMapGraphics(cResources& pResources, const cMapData&, const MapGraphicsAssets& pAssets) {
    const auto base = pResources.fileGet(pAssets.mBaseFilename);
    const auto sub = pResources.fileGet(pAssets.mSubFilename);
    if (base->empty() || sub->empty())
        return false;

    mIndexedTerrain.clear();
    mTerrainTiles.clear();
    mTerrainTiles.reserve(base->size() + sub->size());
    mTerrainTiles.insert(mTerrainTiles.end(), base->begin(), base->end());
    mTerrainTiles.insert(mTerrainTiles.end(), sub->begin(), sub->end());
    LoadGameplaySpriteSheets(pResources, pAssets);

    const auto palette = pResources.fileGet(pAssets.mTerrainPalette);
    LoadAmigaPalette(mPalette, palette->data(), std::min(palette->size() / 2, std::size(mPalette)));
    CacheSpriteSheet(mSpriteSheet_InGame2);
    CacheSpriteSheet(mSpriteSheet_InGame1);
    return true;
}

void cGraphics_Amiga::LoadGameplaySpriteSheets(cResources& pResources, const MapGraphicsAssets& pAssets) {
	mSpriteSheet_InGame2 = LoadIlbm(pResources, EnsureExtension(pAssets.mHelicopterSheet, ".lbm"));
	mSpriteSheet_InGame1 = LoadIlbm(pResources, EnsureExtension(pAssets.mArmySheet, ".lbm"));
}
