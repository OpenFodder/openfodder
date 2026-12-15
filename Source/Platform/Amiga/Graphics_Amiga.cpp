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
#include "Platform/Amiga/SpriteData_Amiga.hpp"
#include "MapTileDrawing.hpp"
#include <algorithm>
#include <cstdint>

namespace {

constexpr int SpriteSheetRowBytes = 40;
constexpr int SpriteSheetWidth = SpriteSheetRowBytes * 8;
constexpr int MaxBriefingPlanes = 5;

void BlitAmigaTile(const std::vector<uint8>& pTiles, uint16 pTile, uint8* pDestination,
	size_t pStride, int pLeft, int pTop) {
	constexpr int tileSize = MapTileDrawing::TileSize;
	constexpr int planes = 4;
	constexpr int bytesPerTile = tileSize * planes * sizeof(uint16);
	// The scrolling draw consumes cropped plane rows consecutively from this offset.
	size_t offset = pTile * bytesPerTile + pTop * sizeof(uint16);
	const int rows = tileSize - pTop;
	for (int plane = 0; plane < planes; ++plane) {
		uint8* destination = pDestination;
		for (int row = 0; row < rows; ++row) {
			if (offset + sizeof(uint16) > pTiles.size())
				return;
			uint16 bits = readBEWord(pTiles.data() + offset) << pLeft;
			offset += sizeof(uint16);
			for (int x = pLeft; x < tileSize; ++x) {
				if (bits & 0x8000)
					destination[x] |= 1 << plane;
				bits <<= 1;
			}
			destination += pStride;
		}
	}
}

uint16 PStuffSpriteOffset(const sSpriteSheet_pstuff& pSprite) {
	const int columnBytes = (pSprite.mX >> 3) & ~1;
	return static_cast<uint16>((pSprite.mY & 0xFF) * SpriteSheetRowBytes + columnBytes);
}

void DrawIndexedPixels(const uint8* pSource, uint8* pDestination, int pCount, uint8 pPaletteIndex) {
	for (int x = 0; x < pCount; ++x) {
		const uint8 index = pSource[x];
		if (index)
			pDestination[x] = pPaletteIndex | index;
	}
}

void DrawPlanarByte(const uint8* pSource, uint8* pDestination, int pPlaneSize, int pPlanes, uint8 pPaletteIndex) {
	uint8 bits[8];
	for (int plane = 0; plane < pPlanes; ++plane)
		bits[plane] = pSource[plane * pPlaneSize];

	for (int x = 0; x < 8; ++x) {
		const int mask = 0x80 >> x;
		uint8 index = 0;
		for (int plane = 0; plane < pPlanes; ++plane)
			index |= bits[plane] & mask ? 1 << plane : 0;
		if (index)
			pDestination[x] = pPaletteIndex | index;
	}
}

}

cGraphics_Amiga::cGraphics_Amiga(cFodder& pGame)
	: cGraphics(pGame, { mSpriteSheetTypes_Font_Amiga, mSpriteSheetTypes_Recruit_Amiga, mSpriteSheetTypes_Hill_Amiga,
		mSpriteSheetTypes_Briefing_Amiga, mSpriteSheetTypes_Service_Amiga }, { 8, 4, true }) {
	mP2CursorPaletteLoaded = false;
	memset(mP2CursorPalette, 0, sizeof(mP2CursorPalette));

}

std::vector<uint8>* cGraphics_Amiga::CacheSpriteSheet(sImage& pImage) {
	auto* header = pImage.GetHeader();
	const size_t planeSize = size_t(header->mHeight) * SpriteSheetRowBytes;
	const size_t planes = header->mPlanes;
	if (header->mWidth != SpriteSheetWidth || !planeSize || !planes || planes > 8 ||
		pImage.mData->size() < planeSize * planes) {
		mIndexedSpriteSheets.erase(header);
		return nullptr;
	}

	auto& sheet = mIndexedSpriteSheets[header];
	sheet.mPlanar = pImage.mData->data();
	sheet.mPixels.assign(planeSize * 8, 0);
	for (size_t plane = 0; plane < planes; ++plane) {
		const uint8* source = sheet.mPlanar + plane * planeSize;
		for (size_t offset = 0; offset < planeSize; ++offset) {
			const uint8 bits = source[offset];
			for (int x = 0; x < 8; ++x)
				sheet.mPixels[offset * 8 + x] |= ((bits >> (7 - x)) & 1) << plane;
		}
	}
    return &sheet.mPixels;
}

const uint8* cGraphics_Amiga::GetIndexedSpritePixels(const SpriteSource& pSource, int pRows, int pRowBytes, int pStride) const {
	if (pRows <= 0 || pRowBytes <= 0 || pStride <= 0)
		return nullptr;

	auto sheet = mIndexedSpriteSheets.find(pSource.mPlanarHeader);
	if (sheet == mIndexedSpriteSheets.end())
		return nullptr;

	// Clipping and sprite metadata address the first plane in bytes.
	const auto source = reinterpret_cast<std::uintptr_t>(pSource.mData);
	const auto base = reinterpret_cast<std::uintptr_t>(sheet->second.mPlanar);
	if (source < base)
		return nullptr;

	const size_t offset = source - base;
	const size_t planeSize = sheet->second.mPixels.size() / 8;
	const size_t span = size_t(pRows - 1) * pStride + pRowBytes;
	if (offset > planeSize || span > planeSize - offset)
		return nullptr;

	return sheet->second.mPixels.data() + offset * 8;
}

void cGraphics_Amiga::DrawSpriteRows(const SpriteSource& pSource, uint8* pDestination, int pRows, int pRowBytes,
	int pSourceStride, int pDestinationStride) const {
	if (!pSource.mData || !pSource.mPlanarHeader || pRows <= 0 || pRowBytes <= 0)
		return;

	const uint8 palette = pSource.mPalette;
	if (const uint8* indexed = GetIndexedSpritePixels(pSource, pRows, pRowBytes, pSourceStride)) {
		for (int row = 0; row < pRows; ++row)
			DrawIndexedPixels(indexed + row * pSourceStride * 8, pDestination + row * pDestinationStride, pRowBytes * 8, palette);
		return;
	}

	// A cached sheet with an invalid frame range cannot be read through its
	// planar data either.
	if (mIndexedSpriteSheets.find(pSource.mPlanarHeader) != mIndexedSpriteSheets.end())
		return;

	const int planeSize = pSource.mPlanarHeader->mHeight * SpriteSheetRowBytes;
	const int planes = std::min<int>(pSource.mPlanarHeader->mPlanes, 8);
	for (int row = 0; row < pRows; ++row) {
		const uint8* source = pSource.mData + row * pSourceStride;
		uint8* destination = pDestination + row * pDestinationStride;
		for (int column = 0; column < pRowBytes; ++column)
			DrawPlanarByte(source + column, destination + column * 8, planeSize, planes, palette);
	}
}

SpriteSource cGraphics_Amiga::GetSpriteSource(uint16 pSegment, uint8) {
	auto source = [](sImage& image, uint8 palette = 0) -> SpriteSource {
		return image.mData->empty() ? SpriteSource{} : SpriteSource{ image.mData->data(), palette, image.GetHeader() };
	};

	switch (pSegment) {
	case eGFX_IN_GAME:
		return source(mSpriteSheet_InGame1);
	case eGFX_IN_GAME2:
		return source(mSpriteSheet_InGame2);
	case eGFX_RANKFONT:
		return source(mSpriteSheet_RankFont);
	case eGFX_PSTUFF: {
        if (mGame.mVersionCurrent->isConsole())
            return source(mImagePStuff);
		const auto* version = mGame.mVersionCurrent;
		const bool useZeroPalette = version->isAmigaXmas() || version->isAmigaNotVeryFestive() || version->isAmigaAlienLevels();
		const uint8 palette = useZeroPalette || mCursorPalette > 0 ? mCursorPalette : 0xE0;
		return source(mImagePStuff, palette);
	}
	case eGFX_RECRUIT:
		return source(mImageHillBackground, 0xD0);
	case eGFX_HILL:
		return source(mImageHillSprites, 0xD0);
	case eGFX_FONT:
        if (mGame.mVersionCurrent->isConsole())
            return source(mImagePStuff);
		return source(mImageFonts.mData == mImagePStuff.mData ? mImagePStuff : mImageFonts, 0xF0);
	default:
		std::cout << "cGraphics_Amiga::GetSpriteSource: Invalid ID " << pSegment << "\n";
		return {};
	}
}

void cGraphics_Amiga::DrawMouseCursor(int pX, int pY) {
    if (mGame.mVersionCurrent->isConsole() && mImagePStuff.mData->empty()) {
        const auto width = static_cast<int>(mSurface->GetWidth());
        const auto height = static_cast<int>(mSurface->GetHeight());
        // The crosshair is centered on the pointer. The legacy offsets position sprite artwork.
        const int centerX = pX - mGame.mMouseX_Offset;
        const int centerY = pY - mGame.mMouseY_Offset;
        const auto mark = [&](int x, int y) {
            if (x >= 0 && x < width && y >= 0 && y < height)
                mSurface->GetSurfaceBuffer()[y * width + x] = 0xEF;
        };
        for (int offset = -4; offset <= 4; ++offset) {
            mark(centerX + offset, centerY);
            mark(centerX, centerY + offset);
        }
        return;
    }
	const auto& sprite = mSpriteSheet_PStuff[mGame.mMouseSpriteCurrent];
	auto source = GetSpriteSource(eGFX_PSTUFF);
	source.mData += PStuffSpriteOffset(sprite);
	DrawSprite({ source, pX, pY, sprite.mColumns >> 3, sprite.mRows });
}

bool cGraphics_Amiga::ClipSpriteToViewport(SpriteDraw& pDraw) {
    if (!pDraw.mSource.mData)
        return false;
    if (!pDraw.mSource.mIndexedStride)
        return ClipPlanarSprite(pDraw, false);
    return pDraw.mColumns > 0 && pDraw.mRows > 0 &&
           pDraw.mX < mGame.getWindowWidth() + 32 && pDraw.mX + pDraw.mColumns > 0 &&
           ClipSpriteRows(pDraw, pDraw.mSource.mIndexedStride);
}

bool cGraphics_Amiga::ClipPlanarSprite(SpriteDraw& pDraw, bool pWidthInPixels) {
	if (!ClipSpriteRows(pDraw, SpriteSheetRowBytes))
		return false;

	auto& x = pDraw.mX;
	auto& columns = pDraw.mColumns;
	int spriteWidth = pWidthInPixels ? columns : columns * 8;

	if (x < 0) {
		if (x + spriteWidth <= 0)
			return false;

		// The legacy clip leaves the final off-screen pixel for the draw routine.
		const int clippedPixels = -x - 1;
		const int columnStep = pWidthInPixels ? 8 : 2;
		const int skippedBytes = clippedPixels / columnStep;
		const int skippedColumns = skippedBytes * columnStep;
		spriteWidth -= clippedPixels;
		x += skippedColumns;
		columns -= skippedColumns;
		pDraw.mSource.mData += skippedBytes;
	}

	const int lastVisibleX = mGame.getWindowWidth() + 31;
	if (x > lastVisibleX)
		return false;

	const int overhang = x + spriteWidth - 1 - lastVisibleX;
	if (overhang > 0)
		columns -= RoundedRightOverhang(overhang) / 8;
	return columns > 0 && pDraw.mRows > 0;
}

void cGraphics_Amiga::DrawBriefingHelicopterFrame(uint16 pFrame, int pX, int pY) {
	const auto& sprite = mSpriteSheet_PStuff[pFrame];
	auto source = GetSpriteSource(eGFX_PSTUFF);
	source.mData += PStuffSpriteOffset(sprite);
	SpriteDraw draw{ source, pX, pY, sprite.mColumns, sprite.mRows };
	if (pFrame >= 205 && pFrame <= 207)
		++draw.mRows;

	if (ClipPlanarSprite(draw, true)) {
		draw.mColumns >>= 3;
		draw.mY += 16;
		DrawClippedBriefingSprite(draw);
	}
}

cGraphics::SpriteTable cGraphics_Amiga::GameplaySpriteTable() const {
	return mGame.mVersionCurrent->isAmigaTheOne()
		? mSpriteSheetTypes_InGame_Amiga_TheOne : mSpriteSheetTypes_InGame_Amiga;
}

void cGraphics_Amiga::DrawMapTiles(const MapTileDrawing::Region& pRegion, cSurface& pTarget, MapTileDrawing::Pass pPass) {
	const bool viewport = pPass == MapTileDrawing::Pass::Viewport;
	if (viewport)
		pTarget.clearBuffer();

	if (!mIndexedTerrain.empty()) {
		MapTileDrawing::DrawIndexedTiles(pRegion, pTarget, pPass, mIndexedTerrain);
		return;
	}

	MapTileDrawing::DrawTiles(pRegion, pTarget,
		[this, viewport](uint16 tile, uint8* destination, int stride, int left, int top) {
			BlitAmigaTile(mTerrainTiles, viewport && tile > 0x1C0 ? 0 : tile, destination, stride, left, top);
		});
}

void cGraphics_Amiga::DrawMapOverviewMarker(cSurface& pTarget, int pX, int pY) {
    if (mGame.mVersionCurrent->isConsole() && mImagePStuff.mData->empty()) {
        const auto width = static_cast<int>(pTarget.GetWidth());
        const auto height = static_cast<int>(pTarget.GetHeight());
        if (pX >= 0 && pX < width && pY >= 0 && pY < height)
            pTarget.GetSurfaceBuffer()[pY * width + pX] = 0xEF;
        return;
    }
	auto source = GetSpriteSource(eGFX_PSTUFF, 0xF0);
	source.mData += 113 * SpriteSheetRowBytes + 6;
	constexpr int markerWidth = 16;
	constexpr int markerHeight = 16;
	const int maxX = static_cast<int>(pTarget.GetWidth()) - markerWidth;
	const int maxY = static_cast<int>(pTarget.GetHeight()) - markerHeight;
	if (maxX < 0 || maxY < 0)
		return;

	DrawSprite({ source, std::clamp(pX, 0, maxX), std::clamp(pY, 0, maxY), 2, markerHeight }, &pTarget);
}

void cGraphics_Amiga::DrawSprite(const SpriteDraw& pDraw, cSurface* pTarget, const uint8*) {
    if (pDraw.mSource.mIndexedStride) {
        const auto& source = pDraw.mSource;
        if (!source.mData)
            return;
        auto& target = pTarget ? *pTarget : *mSurface;
        const int stride = static_cast<int>(target.GetWidth());
        const int left = std::max(0, pDraw.mX);
        const int right = std::min(stride, pDraw.mX + pDraw.mColumns);
        if (left >= right)
            return;
        const int top = std::max(0, pDraw.mY);
        const int bottom = std::min(static_cast<int>(target.GetHeight()), pDraw.mY + pDraw.mRows);
        for (int y = top; y < bottom; ++y) {
            const auto* row = source.mData + (y - pDraw.mY) * source.mIndexedStride + left - pDraw.mX;
            auto* destination = target.GetSurfaceBuffer() + y * stride + left;
            for (int x = left; x < right; ++x, ++row, ++destination)
                if (*row)
                    *destination = *row;
        }
        return;
    }
	if (!pTarget)
		pTarget = mSurface;

	const int surfaceWidth = static_cast<int>(pTarget->GetWidth());
	if (!pDraw.mSource.mPlanarHeader)
		return;
	uint8* destination = pTarget->GetSurfaceBuffer() +
		surfaceWidth * pDraw.mY + pDraw.mX;

	// The legacy 8-pixel draw encodes the width as one plus the number of words.
	const int rowBytes = (pDraw.mColumns - 1) * 2;
	DrawSpriteRows(pDraw.mSource, destination, pDraw.mRows,
		rowBytes, pDraw.mSource.mPlanarHeader->mWidth >> 3, surfaceWidth);
}

void cGraphics_Amiga::DrawClippedBriefingSprite(const SpriteDraw& pDraw) {
	const int surfaceWidth = static_cast<int>(mSurface->GetWidth());
	const int surfaceHeight = static_cast<int>(mSurface->GetHeight());
	const int startX = pDraw.mX;
	const int startY = pDraw.mY;
	const int rows = pDraw.mRows;
	const int rowBytes = pDraw.mColumns;
	if (!pDraw.mSource.mData || !pDraw.mSource.mPlanarHeader || rows <= 0 || rowBytes <= 0)
		return;

	const int sourceStride = pDraw.mSource.mPlanarHeader->mWidth >> 3;
	const uint8* source = pDraw.mSource.mData;
	const uint8* indexed = GetIndexedSpritePixels(pDraw.mSource, rows, rowBytes, sourceStride);
	if (!indexed && mIndexedSpriteSheets.find(pDraw.mSource.mPlanarHeader) != mIndexedSpriteSheets.end())
		return;
	const int planeSize = pDraw.mSource.mPlanarHeader->mHeight * SpriteSheetRowBytes;
	const int planes = std::min<int>(pDraw.mSource.mPlanarHeader->mPlanes, 8);
	const uint8 palette = pDraw.mSource.mPalette;
	uint8* surface = mSurface->GetSurfaceBuffer();
	int destinationOffset = startY * surfaceWidth + startX;

	for (int row = 0; row < rows; ++row) {
		const int y = startY + row;
		if (y < 0 || y >= surfaceHeight) {
			// Vertically clipped briefing rows advance by the destination row skip alone.
			destinationOffset += surfaceWidth - rowBytes * 8;
			continue;
		}

		for (int column = 0; column < rowBytes; ++column) {
			const int x = startX + column * 8;
			if (x < 0 || x > surfaceWidth)
				continue;

			const int sourceOffset = row * sourceStride + column;
			uint8* destination = surface + (destinationOffset + column * 8);
			if (indexed)
				DrawIndexedPixels(indexed + sourceOffset * 8, destination, 8, palette);
			else
				DrawPlanarByte(source + sourceOffset, destination, planeSize, planes, palette);
		}

		destinationOffset += surfaceWidth;
	}
}

void cGraphics_Amiga::DrawWrappedBriefingLayer(const SpriteDraw& pDraw, int16 pWrapX) {
	const uint8* source = pDraw.mSource.mData;
	const int surfaceWidth = static_cast<int>(mSurface->GetWidth());
	uint8* destination = mSurface->GetSurfaceBuffer() + pDraw.mX + pDraw.mY * surfaceWidth;
	const int rows = pDraw.mRows;
	const uint8 palette = pDraw.mSource.mPalette;
	const int planes = pDraw.mSource.mPlanarHeader->mPlanes;

	if (planes <= MaxBriefingPlanes && pWrapX >= 0 && pWrapX <= SpriteSheetWidth) {
		if (const uint8* indexed = GetIndexedSpritePixels(pDraw.mSource, rows, SpriteSheetRowBytes, SpriteSheetRowBytes)) {
			const int rightPixels = SpriteSheetWidth - pWrapX;
			for (int row = 0; row < rows; ++row) {
				const uint8* indexedRow = indexed + row * SpriteSheetWidth;
				uint8* destinationRow = destination + row * surfaceWidth;
				DrawIndexedPixels(indexedRow, destinationRow + pWrapX, rightPixels, palette);
				DrawIndexedPixels(indexedRow + rightPixels, destinationRow, pWrapX, palette);
			}
			return;
		}
	}

	const int planeSize = pDraw.mSource.mPlanarHeader->mHeight * SpriteSheetRowBytes;
	const int briefingPlanes = std::min(planes, MaxBriefingPlanes);
	for (int row = 0; row < rows; ++row) {
		const uint8* sourceRow = source + row * SpriteSheetRowBytes;
		uint8* destinationRow = destination + row * surfaceWidth;
		int sourceX = 0;
		auto drawPixel = [&](int x) {
			const uint8* sourceByte = sourceRow + sourceX / 8;
			const int mask = 0x80 >> (sourceX % 8);
			uint8 index = 0;
			for (int plane = 0; plane < briefingPlanes; ++plane)
				index |= sourceByte[plane * planeSize] & mask ? 1 << plane : 0;
			if (index)
				destinationRow[x] = palette | index;
			++sourceX;
		};

		// Intro art wraps at its own width regardless of the surface width.
		for (int x = static_cast<uint16>(pWrapX); x < SpriteSheetWidth; ++x)
			drawPixel(x);
		for (int x = 0; x < pWrapX; ++x)
			drawPixel(x);
	}
}

void cGraphics_Amiga::DrawImageRegion(const SpriteDraw& pDraw) {
	const int surfaceWidth = static_cast<int>(mSurface->GetWidth());
	uint8* destination = mSurface->GetSurfaceBuffer() +
		surfaceWidth * pDraw.mY + pDraw.mX;

	const int sourceSkip = (pDraw.mSource.mPlanarHeader->mWidth >> 3) - pDraw.mColumns;
	const int rowBytes = (pDraw.mColumns >> 1) * 2;
	DrawSpriteRows(pDraw.mSource, destination, pDraw.mRows,
		rowBytes, rowBytes + sourceSkip, surfaceWidth);
}

void cGraphics_Amiga::DrawSidebarSpriteToBuffer(int16 pSpriteType, uint8* pDestination, size_t pCapacity) {
	const auto& sprite = mSpriteSheet_PStuff[pSpriteType];
	const int columns = sprite.mColumns >> 3;

	auto source = GetSpriteSource(eGFX_PSTUFF);
    if (!source.mData)
        return;
	source.mData += PStuffSpriteOffset(sprite);

	// The sidebar copies whole words but calculates skips from the declared byte width.
	const int rowBytes = (columns / 2) * 2;
	const int skippedBytes = columns - rowBytes;
	const int destinationStride = SIDEBAR_WIDTH - skippedBytes * 8;
	const int rows = SidebarRowsToDraw(pCapacity, sprite.mRows, rowBytes * 8, destinationStride);
	DrawSpriteRows(source, pDestination, rows, rowBytes, SpriteSheetRowBytes - skippedBytes, destinationStride);
}
