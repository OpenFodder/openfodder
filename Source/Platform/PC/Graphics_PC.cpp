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
#include "Platform/PC/SpriteData_PC.hpp"
#include "MapTileDrawing.hpp"
#include <algorithm>

namespace {

constexpr int PcTilesPerRow = 20;
constexpr int PcTileRowStride = PcTilesPerRow * MapTileDrawing::TileSize;

void BlitPcTile(const uint8* pTile, uint8* pDestination, size_t pStride, int pLeft, int pTop) {
	if (!pTile)
		return;

	constexpr int tileSize = MapTileDrawing::TileSize;
	const uint8* source = pTile + pTop * PcTileRowStride + pLeft;
	for (int row = pTop; row < tileSize; ++row) {
		memcpy(pDestination, source, tileSize - pLeft);
		source += PcTileRowStride;
		pDestination += pStride;
	}
}


constexpr int PackedSpriteStride = 160;

uint16 UiSpriteOffset(const sSpriteSheet_pstuff& pSprite) {
	return static_cast<uint16>(pSprite.mY * PackedSpriteStride + (pSprite.mX >> 1));
}

void DrawPackedSpriteRow(const uint8* pSource, uint8* pDestination, int pBytes, uint8 pPalette) {
	for (int byte = 0; byte < pBytes; ++byte) {
		const uint8 packed = pSource[byte];
		const uint8 left = packed >> 4;
		const uint8 right = packed & 0x0F;
		if (left)
			pDestination[byte * 2] = pPalette | left;
		if (right)
			pDestination[byte * 2 + 1] = pPalette | right;
	}
}

}

cGraphics_PC::cGraphics_PC(cFodder& pGame)
	: cGraphics(pGame, { mSpriteSheetTypes_Font_PC, mSpriteSheetTypes_Recruit_PC, mSpriteSheetTypes_Hill_PC,
		mSpriteSheetTypes_Briefing_PC, mSpriteSheetTypes_Service_PC }, { 0x18, 1, false }) {
}

SpriteSource cGraphics_PC::GetSpriteSource(uint16 pSegment, uint8 pPalette) {
	switch (pSegment) {
	case eGFX_IN_GAME:
		return { mSpriteSheet_InGame1.mData->data(), pPalette };
	case eGFX_IN_GAME2:
		return { mSpriteSheet_InGame2.mData->data(), pPalette };
	case eGFX_RANKFONT:
		return { mSpriteSheet_RankFont.mData->data(), pPalette };
	case eGFX_FONT:
		return { mImageFonts.mData->data(), pPalette };
	case eGFX_PSTUFF:
		return { mImagePStuff.mData->data(), pPalette };
	case eGFX_RECRUIT:
		return { mImageRecruit.mData->data(), pPalette };
	case eGFX_HILL:
		return { mImageHillSprites.mData->data(), pPalette };
	case eGFX_SERVICE:
		return { mImageService.mData->data(), pPalette };
	default:
		std::cout << "cGraphics_PC::GetSpriteSource: Invalid ID " << pSegment << "\n";
		return {};
	}
}

void cGraphics_PC::DrawMouseCursor(int pX, int pY) {
	const auto& sprite = mSpriteSheet_PStuff[mGame.mMouseSpriteCurrent];
	auto source = GetSpriteSource(eGFX_PSTUFF, 0xF0);
	source.mData += UiSpriteOffset(sprite);
	DrawSprite({ source, pX, pY, sprite.mColumns, sprite.mRows });
}

cGraphics::SpriteTable cGraphics_PC::GameplaySpriteTable() const {
	return mGame.mVersionCurrent->isCannonFodder2()
		? mSpriteSheetTypes_InGame_PC2 : mSpriteSheetTypes_InGame_PC;
}

void cGraphics_PC::PrepareMapTiles(tSharedBuffer pBase, tSharedBuffer pSub) {
	constexpr int tileSize = MapTileDrawing::TileSize;
	constexpr size_t bankTiles = PcTilesPerRow * 12;
	mBaseTiles = std::move(pBase);
	mSubTiles = std::move(pSub);
	const auto& base = *mBaseTiles;
	const auto& sub = *mSubTiles;

	for (size_t tile = 0; tile < bankTiles; ++tile) {
		const size_t offset = (tile / PcTilesPerRow) * tileSize * PcTileRowStride +
			(tile % PcTilesPerRow) * tileSize;
		const size_t end = offset + (tileSize - 1) * PcTileRowStride + tileSize;
		mTile_Gfx_Ptrs[tile] = end <= base.size() ? base.data() + offset : nullptr;
		mTile_Gfx_Ptrs[bankTiles + tile] = end <= sub.size() ? sub.data() + offset : nullptr;
	}
}

void cGraphics_PC::DrawMapTiles(const MapTileDrawing::Region& pRegion, cSurface& pTarget, MapTileDrawing::Pass pPass) {

	MapTileDrawing::DrawTiles(pRegion, pTarget,
		[this, pPass](uint16 tile, uint8* destination, int stride, int left, int top) {
			if (tile >= std::size(mTile_Gfx_Ptrs)) {
				if (pPass == MapTileDrawing::Pass::Overview)
					return;
				tile = 0;
			}
			BlitPcTile(mTile_Gfx_Ptrs[tile], destination, stride, left, top);
		});
}

void cGraphics_PC::DrawMapOverviewMarker(cSurface& pTarget, int pX, int pY) {
	constexpr int markerSize = 16;
	const int maxX = static_cast<int>(pTarget.GetWidth()) - markerSize;
	const int maxY = static_cast<int>(pTarget.GetHeight()) - markerSize;
	if (maxX < 0 || maxY < 0)
		return;

	auto source = GetSpriteSource(eGFX_PSTUFF, 0xF0);
	source.mData += 0x46B8;
	DrawSprite({ source, std::clamp(pX, 0, maxX), std::clamp(pY, 0, maxY), markerSize, markerSize }, &pTarget);
}

void cGraphics_PC::DrawSprite(const SpriteDraw& pDraw, cSurface* pTarget, const uint8* pRowPalette) {
	if (!pTarget)
		pTarget = mSurface;

	const int x = pDraw.mX;
	const int y = pDraw.mY;
	const int surfaceStride = static_cast<int>(pTarget->GetWidth());
	const uint8* source = pDraw.mSource.mData;
	uint8* destination = pTarget->GetSurfaceBuffer() + y * surfaceStride + x;
	const int rowBytes = pDraw.mColumns >> 1;

	for (int row = 0; row < pDraw.mRows; ++row) {
		const uint8 palette = pRowPalette ? pRowPalette[y + row] : pDraw.mSource.mPalette;
		DrawPackedSpriteRow(source + row * PackedSpriteStride, destination + row * surfaceStride, rowBytes, palette);
	}
}

void cGraphics_PC::DrawImageRegion(const SpriteDraw& pDraw) {
	const int width = pDraw.mColumns;
	constexpr int sourceStride = PackedSpriteStride * 2;
	const int surfaceStride = static_cast<int>(mSurface->GetWidth());
	const uint8* source = pDraw.mSource.mData;
	uint8* destination = mSurface->GetSurfaceBuffer() +
		pDraw.mY * surfaceStride + pDraw.mX;

	for (int row = 0; row < pDraw.mRows; ++row) {
		const uint8* sourceRow = source + row * sourceStride;
		uint8* destinationRow = destination + row * surfaceStride;
		for (int x = 0; x < width; ++x) {
			if (sourceRow[x])
				destinationRow[x] = sourceRow[x];
		}
	}
}

void cGraphics_PC::DrawSidebarSpriteToBuffer(int16 pSpriteType, uint8* pDestination, size_t pCapacity) {
	const auto& sprite = mSpriteSheet_PStuff[pSpriteType];
	auto source = GetSpriteSource(eGFX_PSTUFF, 0xF0);
	source.mData += UiSpriteOffset(sprite);

	const int rowBytes = sprite.mColumns / 2;
	const int destinationStride = SIDEBAR_WIDTH - (sprite.mColumns - rowBytes * 2);
	const int rows = SidebarRowsToDraw(pCapacity, sprite.mRows, rowBytes * 2, destinationStride);
	for (int row = 0; row < rows; ++row) {
		DrawPackedSpriteRow(source.mData + row * PackedSpriteStride, pDestination + row * destinationStride,
			rowBytes, source.mPalette);
	}
}

bool cGraphics_PC::ClipSpriteToViewport(SpriteDraw& pDraw) {
	if (!ClipSpriteRows(pDraw, PackedSpriteStride))
		return false;

	auto& x = pDraw.mX;
	auto& columns = pDraw.mColumns;
	if (x < 0) {
		const int clippedPixels = -x;
		if (columns <= clippedPixels)
			return false;

		// Preserve packed-pixel alignment when the left edge falls between source bytes.
		pDraw.mSource.mData += (clippedPixels - 1) / 2;
		columns -= clippedPixels;
		x = 0;
	}

	const int lastVisibleX = mGame.getWindowWidth() + 31;
	if (x > lastVisibleX)
		return false;

	const int overhang = x + columns - 1 - lastVisibleX;
	if (overhang > 0)
		columns -= RoundedRightOverhang(overhang);
	return columns > 0 && pDraw.mRows > 0;
}
