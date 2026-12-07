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
#include <algorithm>

sImage cGraphics_PC::LoadImageResource(const std::string& pFilename, const size_t pCount, const size_t pPaletteOffset, const size_t pStartIndex) {

	sImage TmpImage;

	TmpImage.mData = g_Resource->fileGet(pFilename);
	TmpImage.LoadPalette(pPaletteOffset, pCount, pStartIndex);
	TmpImage.CopyPalette(&mPalette[pStartIndex], pCount, pStartIndex);

	return TmpImage;
}

void cGraphics_PC::LoadUiSprites() {

	mImagePStuff = LoadImageResource("pstuff.dat", 0x10, 0xA000, 0xF0);
}

void cGraphics_PC::LoadSpriteFont() {

	mImageFonts = LoadImageResource("font.dat", 0x10, 0xA000, 0xD0);

}

void cGraphics_PC::LoadRgbPalette( const uint8  *pBuffer, uint32 pColors, uint32 pColorID ) {
	size_t colorStartID = pColorID;

	if (pColors >= g_MaxColors)
		pColors = g_MaxColors - 1;

	for (; pColorID < pColors + colorStartID; pColorID++) {

		// Get the next color values
		mPalette[pColorID].mRed = *pBuffer++;
		mPalette[pColorID].mGreen = *pBuffer++;
		mPalette[pColorID].mBlue = *pBuffer++;
	}
}

void cGraphics_PC::PaletteSetOverview(cSurface& pTarget) {
	pTarget.paletteSet(mPalette, 0, g_MaxColors, true);
}

void cGraphics_PC::PaletteSet(cSurface *pTarget) {
	if (!pTarget)
		pTarget = mSurface;

	pTarget->paletteSet( mPalette );
	ApplyConsoleRecruitmentPalette(*pTarget);
}

bool cGraphics_PC::LoadMapGraphics(cResources& pResources, const cMapData&, const MapGraphicsAssets& pAssets) {
	constexpr size_t paletteOffset = 0xFA00;
	constexpr uint32 terrainColors = 0x80;

    const auto readTiles = [&](const std::string& pFilename) {
        auto file = cResources::ReadFile(mGame.mVersionCurrent->getDataFilePath(pFilename));
        return file->empty() ? pResources.FindPackFile(pFilename) : file;
    };
    auto baseTiles = readTiles(pAssets.mBaseFilename);
    auto subTiles = readTiles(pAssets.mSubFilename);
    if (!baseTiles || !subTiles)
        return false;

    PrepareMapTiles(std::move(baseTiles), std::move(subTiles));
    const auto& base = *mBaseTiles;
    if (base.size() >= paletteOffset + terrainColors * 3)
        LoadRgbPalette(base.data() + paletteOffset, terrainColors);

	mSpriteSheet_InGame2.mData = pResources.fileGet(EnsureExtension(pAssets.mHelicopterSheet, ".dat"));
	mSpriteSheet_InGame2.LoadPalette(0xD360, 0x10, 0x90);
	mSpriteSheet_InGame2.LoadPalette(0xD2A0, 0x40, 0xB0);
	mSpriteSheet_InGame2.CopyPalette(&mPalette[0x90], 0x10, 0x90);
	mSpriteSheet_InGame2.CopyPalette(&mPalette[0xB0], 0x40, 0xB0);

	mSpriteSheet_InGame1.mData = pResources.fileGet(EnsureExtension(pAssets.mArmySheet, ".dat"));
	mSpriteSheet_InGame1.LoadPalette(0xD200, 0x10, 0xA0);
	mSpriteSheet_InGame1.CopyPalette(&mPalette[0xA0], 0x10, 0xA0);
	return true;
}

void cGraphics_PC::LoadAndDrawImage( const std::string &pFilename, unsigned int pColors, size_t pBackColor) {
	std::string Filename = EnsureExtension(pFilename, ".dat");

	auto fileBuffer = g_Resource->fileGet(Filename);
	uint8* srcBuffer = fileBuffer->data();

	uint8 *Buffer = 0;

	mSurface->clearBuffer();

	for (unsigned int Plane = 0; Plane < 4; Plane++) {
		Buffer = mSurface->GetSurfaceBuffer() + (16 * mSurface->GetWidth()) + 16;

		for (unsigned int Y = 0; Y < 200; ++Y) {

			for (unsigned int X = Plane; X < 320; X += 4 ) {

				Buffer[X] = *srcBuffer++;
			}

			Buffer += mSurface->GetWidth();
		}
	}

	if(pColors)
		LoadRgbPalette( fileBuffer->data() + (fileBuffer->size() - (0x100 * 3)), pColors );
}
