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

void cGraphics::DrawSidebarSprite(int16 pSpriteType, size_t pX, size_t pY) {
	const auto target = mGame.mSidebar.DrawDestination(pX, pY);
	if (target.mPixels)
		DrawSidebarSpriteToBuffer(pSpriteType, target.mPixels, target.mCapacity);
}

int cGraphics::SidebarRowsToDraw(size_t pCapacity, int pRows, int pRowPixels, int pStride) {
	if (pRows <= 0 || pRowPixels <= 0 || pStride <= 0 || pCapacity < static_cast<size_t>(pRowPixels))
		return 0;

	const size_t availableRows = 1 + (pCapacity - pRowPixels) / pStride;
	return std::min<size_t>(pRows, availableRows);
}

std::vector<uint8> cGraphics::CaptureSidebarRows(uint16 pRow, int pRows) const {
	return mGame.mSidebar.CaptureFrontRows(pRow + mSidebarLayout.mRecruitRowOffset,
		std::max(0, pRows) * mSidebarLayout.mRecruitRowScale);
}

void cGraphics::RestoreSidebarRows(uint16 pRow, const std::vector<uint8>& pPixels) {
	mGame.mSidebar.RestoreFrontRows(pRow + mSidebarLayout.mRecruitRowOffset, pPixels);
}

void cGraphics::RunBriefing(const std::string& pTop, const std::string& pBottom, int pBottomY,
	BriefingSkipInput pSkipInput, const std::function<void(const BriefingLayerPositions&)>& pDrawLayers) {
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

		if (mGame.Briefing_Helicopter_Check())
			mImageMissionIntro.CopyPalette(mPalette, std::size(mPalette));
		const float scale = mGame.mBriefingHelicopter_TimeScale;
		if (captionOffset != captionStopX)
			captionOffset = std::max(captionStopX, captionOffset - static_cast<int>(4 * scale));
		const auto positions = AdvanceBriefingLayers(scale);

		mGame.String_Print(eGFX_BRIEFING, mFont_Underlined_Width, 1, topX + captionStopX - captionOffset, 1, pTop);
		mGame.String_Print(eGFX_BRIEFING, mFont_Underlined_Width, 1, bottomX + captionOffset, pBottomY, pBottom);
		pDrawLayers(positions);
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
