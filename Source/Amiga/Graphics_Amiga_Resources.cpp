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

namespace {

bool DecodeIlbmRow(const uint8*& pInput, const uint8* pEnd, uint8* pOutput, size_t pRemaining) {
	while (pRemaining) {
		if (pInput == pEnd)
			return false;

		const auto control = static_cast<int8>(*pInput++);
		if (control == -128)
			continue;

		const bool repeat = control < 0;
		const size_t count = repeat ? 1 - control : 1 + control;
		const size_t inputBytes = repeat ? 1 : count;
		if (count > pRemaining || inputBytes > static_cast<size_t>(pEnd - pInput))
			return false;

		if (repeat)
			std::fill_n(pOutput, count, *pInput);
		else
			std::copy_n(pInput, count, pOutput);
		pInput += inputBytes;
		pOutput += count;
		pRemaining -= count;
	}
	return true;
}

bool DecodeIlbmBody(sImage& pImage, const uint8* pBody, size_t pBodySize) {
	const size_t rowBytes = ((static_cast<size_t>(pImage.mDimension.mWidth) + 15) / 16) * 2;
	const size_t height = pImage.mDimension.mHeight;
	const size_t planes = pImage.mPlanes;
	if (!rowBytes || !height || !planes || planes > 8)
		return false;

	const size_t planeBytes = rowBytes * height;
	const size_t imageBytes = planeBytes * planes;
	// A two-byte repeat packet can produce at most 128 bytes.
	if (pBodySize < (imageBytes + 63) / 64)
		return false;

	pImage.mData->resize(imageBytes);
	const uint8* end = pBody + pBodySize;
	// The file interleaves planes for each row. The renderer stores whole planes.
	for (size_t row = 0; row < height; ++row) {
		for (size_t plane = 0; plane < planes; ++plane) {
			uint8* destination = pImage.mData->data() + plane * planeBytes + row * rowBytes;
			if (!DecodeIlbmRow(pBody, end, destination, rowBytes))
				return false;
		}
	}
	return true;
}

bool IsIff(const std::vector<uint8>& pFile) {
	return pFile.size() >= 4 && std::memcmp(pFile.data(), "FORM", 4) == 0;
}

sImage DecodeIlbm(const std::vector<uint8>& pFile) {
	if (!IsIff(pFile) || pFile.size() < 12 || std::memcmp(pFile.data() + 8, "ILBM", 4) != 0)
		return {};

	const size_t formSize = readBEDWord(pFile.data() + 4);
	if (formSize < 4)
		return {};

	sImage image;
	const size_t formEnd = 8 + std::min(formSize, pFile.size() - 8);
	for (size_t offset = 12; formEnd - offset >= 8;) {
		const uint8* chunk = pFile.data() + offset;
		const size_t chunkSize = readBEDWord(chunk + 4);
		const uint8* data = chunk + 8;
		offset += 8;
		const size_t remaining = formEnd - offset;
		if (chunkSize > remaining || (chunkSize == remaining && (chunkSize & 1)))
			return {};
		offset += chunkSize + (chunkSize & 1);

		switch (readBEDWord(chunk)) {
		case 'BMHD':
			if (chunkSize < 20 || !image.mData->empty())
				return {};
			image.mDimension = { readBEWord(data), readBEWord(data + 2) };
			image.mPlanes = data[8];
			break;
		case 'BODY':
			if (!DecodeIlbmBody(image, data, chunkSize))
				return {};
			break;
		case 'CMAP':
			image.LoadAmigaRgbPalette(data, chunkSize);
			break;
		}
	}
	return image;
}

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
	mImagePStuff = LoadIlbm(*mGame.mResources, "pstuff.lbm");
	PreparePStuff();
}

void cGraphics_Amiga::PreparePStuff() {
	mImageFonts = mImagePStuff;
	CacheSpriteSheet(mImagePStuff);
}

void cGraphics_Amiga::LoadSpriteFont() {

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

	auto image = IsIff(*file) ? DecodeIlbm(*file) : DecodeRawScreen(*file);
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
	pTarget.paletteSet(mPalette, 0, 64);
	pTarget.paletteSet(mImagePStuff.mPalette, 0xE0, 16);
	pTarget.paletteSet(mImageHillBackground.mPalette, 0xD0, 16);
	pTarget.paletteSet(mImageFonts.mPalette, 0xF0, 16);
}

void cGraphics_Amiga::PaletteSetOverview(cSurface& pTarget) {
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
}

sImage cGraphics_Amiga::LoadIlbm(cResources& pResources, const std::string& pFilename) {
	const auto file = pResources.fileGet(pFilename);
	return file ? DecodeIlbm(*file) : sImage{};
}

sImage cGraphics_Amiga::LoadSceneImage(cResources& pResources, const std::string& pBasename) {
	return LoadIlbm(pResources, pBasename + ".lbm");
}

void cGraphics_Amiga::LoadMapGraphics(cResources& pResources, const MapGraphicsAssets& pAssets) {
	const auto& base = *pAssets.mBaseTiles;
	const auto& sub = *pAssets.mSubTiles;
	mTerrainTiles.clear();
	mTerrainTiles.reserve(base.size() + sub.size());
	mTerrainTiles.insert(mTerrainTiles.end(), base.begin(), base.end());
	mTerrainTiles.insert(mTerrainTiles.end(), sub.begin(), sub.end());

	const auto palette = pResources.fileGet(pAssets.mTerrainPalette);
	LoadAmigaPalette(mPalette, palette->data(), std::min(palette->size() / 2, std::size(mPalette)));

	LoadGameplaySpriteSheets(pResources, pAssets);
	CacheSpriteSheet(mSpriteSheet_InGame2);
	CacheSpriteSheet(mSpriteSheet_InGame1);
}

void cGraphics_Amiga::LoadGameplaySpriteSheets(cResources& pResources, const MapGraphicsAssets& pAssets) {
	mSpriteSheet_InGame2 = LoadIlbm(pResources, EnsureExtension(pAssets.mHelicopterSheet, ".lbm"));
	mSpriteSheet_InGame1 = LoadIlbm(pResources, EnsureExtension(pAssets.mArmySheet, ".lbm"));
}
