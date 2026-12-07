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

constexpr int ParaHeliFrameOffsets[] = { 0x00, 0x20, 0x40, 0x60 };

struct BriefingLayerPlacement {
	int mRows;
	int mOffsetAtOriginalWidth;
};

constexpr BriefingLayerPlacement BackgroundPositions[][5] = {
    {   // eTileTypes_Jungle
        { 0x30, 0x0C64 * 4 },
        { 0x38, 0x102C * 4 },
        { 0x12, 0x1D3C * 4 },
        { 0x5C, 0x236C * 4 },
        { 0x2D, 0x33EC * 4 }
    },
    {   // eTileTypes_Desert
        { 0x3A, 0x0C64 * 4 },
        { 0x4C, 0x139C * 4 },
        { 0x30, 0x1CE4 * 4 },
        { 0x40, 0x2D64 * 4 },
        { 0x30, 0x32E4 * 4 }
    },
    {   // eTileTypes_Ice
        { 0x24, 0x0C64 * 4 },
        { 0x42, 0x102C * 4 },
        { 0x18, 0x1CE4 * 4 },
        { 0x58, 0x2524 * 4 },
        { 0x2E, 0x3394 * 4 }
    },
    {   // eTileTypes_Moors
        { 0x1D, 0x0C64 * 4 },
        { 0x40, 0x1134 * 4 },
        { 0x06, 0x2524 * 4 },
        { 0x52, 0x2734 * 4 },
        { 0x30, 0x32E4 * 4 }
    },
    {   // eTileTypes_Int
        { 0x40, 0x0C64 * 4 },
        { 0x2F, 0x16B4 * 4 },
        { 0x22, 0x1B2C * 4 },
        { 0x53, 0x26DC * 4 },
        { 0x23, 0x375C * 4 }
    }
};


template<bool Masked>
void BlitBriefingLayer(cSurface& pSurface, const std::vector<uint8>& pLayer,
	const BriefingLayerPlacement& pPosition, int pWrapX) {
	constexpr int groupSize = 4;
	constexpr int groupsPerRow = 80;
	constexpr int originalSurfaceStride = 352;
	const int surfaceStride = static_cast<int>(pSurface.GetWidth());
	const int rightGroups = groupsPerRow - (pWrapX >> 2);
	const int leftGroups = groupsPerRow + 1 - rightGroups;
	const int shift = pWrapX & (groupSize - 1);
	const int layerY = pPosition.mOffsetAtOriginalWidth / originalSurfaceStride;
	const int origin = layerY * surfaceStride + 16 + (pWrapX >> 2) * groupSize;

	size_t source = 0;
	uint8* surface = pSurface.GetSurfaceBuffer();
	for (int plane = 0; plane < groupSize; ++plane) {
		// Each plane supplies every fourth pixel. Adding the shift also carries into the next group.
		int rowStart = origin + plane + shift;
		for (int row = 0; row < pPosition.mRows; ++row) {
			auto drawGroups = [&](int count, int start) {
				for (int group = 0; group < count; ++group) {
					if constexpr (Masked) {
						if (source >= pLayer.size())
							return false;
					}
					const uint8 pixel = pLayer[source++];
					if (!Masked || pixel)
						surface[start + group * groupSize] = pixel;
				}
				return true;
			};

			if (!drawGroups(rightGroups, rowStart))
				return;
			// Each row reuses the previous sample at the seam when one exists.
			int leftCount = leftGroups;
			int leftStart = rowStart + (rightGroups - groupsPerRow - 1) * groupSize;
			if (source > 0) {
				--source;
			} else {
				--leftCount;
				leftStart += groupSize;
			}
			if (!drawGroups(leftCount, leftStart))
				return;
			rowStart += surfaceStride;
		}
	}
}

}

void cGraphics_PC::LoadRecruitmentGraphics() {

	mImageHillBackground = LoadImageResource("hill.dat", 0x50, 0xFA00, 0x00);
	if (!mImageHillBackground.mData->size())
		return;

	mImageRecruit = LoadImageResource("hillbits.dat", 0x10, 0x6900, 0xB0);

	// Parts of this surface have the recruits from mImageRecruit copied onto it
	mImageHillSprites = LoadImageResource("hill.dat", 0x50, 0xFA00, 0x00);
	const uint32 ClearCount = std::min<uint32>(0xA000, mImageHillSprites.mData->size());
	for (uint32 x = 0; x < ClearCount; ++x) {
		mImageHillSprites.mData->data()[x] = 0;
	}
}

void cGraphics_PC::LoadServiceGraphics() {

	mSpriteSheet_RankFont = LoadImageResource("rankfont.dat", 0x80, 0xA000, 0x40);
	mImageService = LoadImageResource("morphbig.dat", 0x40, 0xFA00, 0x00);
}

void cGraphics_PC::DrawServiceHeader(ServiceScreen pScreen) {
	const bool promotions = pScreen == ServiceScreen::Promotions;
	const int decoration = promotions ? 8 : 7;
	mGame.DrawGuiSprite(eGFX_SERVICE, promotions ? 6 : 5, 0, 0x34, 0);
	mGame.DrawGuiImageRegion(eGFX_SERVICE, decoration, 0, 0, 0x31);
	mGame.DrawGuiImageRegion(eGFX_SERVICE, decoration, 0, 0xF0, 0x31);
}

void cGraphics_PC::DrawServiceEntry(SpriteDraw pDraw) {
	if (pDraw.ClipRows(0x2C, 0xE7, 160))
		DrawSprite(pDraw, nullptr, mFont_Service_PalleteIndex);
}

void cGraphics_PC::Recruit_Draw_Hill() {
	const SpriteSource hill{ mImageHillBackground.mData->data() + 0xA00 };
	DrawImageRegion({ hill, 0x40, 0x28, 0x110, 0xB0 });
}

void cGraphics_PC::Recruit_Draw_HomeAway( ) {
	const char* strHomeAndAway = "HOME                AWAY";
	const int width = RecruitmentScreenSize().mWidth;
	const int centerOffset = (320 - width) / 2;

	// Load Icon
	mGame.DrawGuiSprite(eGFX_RECRUIT, 0x18, 0, 0, 0 );

	// Save Icon (Coloured or Gray)
	int16 Data4 = mGame.mMission_Save_Blocked[ (mGame.mGame_Data.mMission_Number - 1) ];
	mGame.DrawGuiSprite(eGFX_RECRUIT, 0x19, Data4, 0x130, 0 );

	mGame.String_CalculateWidth( width, mFont_Recruit_Width, strHomeAndAway );
	mGame.String_Print(eGFX_RECRUIT, mFont_Recruit_Width, 0x0D, mGame.mGUI_Temp_X, 0x0A, strHomeAndAway );

	mGame.DrawGuiSprite(eGFX_RECRUIT, 0x0E, 0, 0x9B - centerOffset, 0x0A );

	auto Home = tool_StripLeadingZero(std::to_string( mGame.mGame_Data.mScore_Kills_Home ));
	mGame.Recruit_Draw_String( 0x0D, (int16) (0x9A - centerOffset - (Home.length() * 0x0C)), 0x0A, Home );

	auto Away = tool_StripLeadingZero(std::to_string( mGame.mGame_Data.mScore_Kills_Away ));
	mGame.Recruit_Draw_String( 0x0D, 0xAA - centerOffset, 0x0A, Away );

}

void cGraphics_PC::LoadBriefingGraphics(eTileTypes pTileset) {
	const auto& tilesetName = mTileTypes[pTileset].mName;
	mImageMissionIntro.mData = g_Resource->fileGet(tilesetName + "p1.dat");
	mBriefingArt.mMiddleClouds = g_Resource->fileGet(tilesetName + "p2.dat");
	mBriefingArt.mBackClouds = g_Resource->fileGet(tilesetName + "p3.dat");
	mBriefingArt.mFarClouds = g_Resource->fileGet(tilesetName + "p4.dat");
	mBriefingArt.mTrees = g_Resource->fileGet(tilesetName + "p5.dat");
	mBriefingArt.mHelicopter = g_Resource->fileGet("paraheli.dat");

	// The last two palette banks supply the helicopter and UI colours.
	constexpr size_t paletteBankBytes = 16 * 3;
	auto& foreground = *mImageMissionIntro.mData;
	uint8* lastBanks = foreground.data() + foreground.size() - 2 * paletteBankBytes;
	const uint8* helicopterPalette = mBriefingArt.mHelicopter->data() + 0xF00 + paletteBankBytes * pTileset;
	std::memcpy(lastBanks, helicopterPalette, paletteBankBytes);
	std::memcpy(lastBanks + paletteBankBytes, mImagePStuff.mData->data() + 0xA000, paletteBankBytes);

	constexpr size_t colors = 256;
	mImageMissionIntro.LoadPalette(foreground.size() - colors * 3, colors, 0);
}

void cGraphics_PC::DrawRecruitSprite(int16 pColumns, int16 pRows, int16 pWidth,
	int16 pCenterX, int16 pCenterY, int16 pHeight, uint8* pGraphics) {
	if (pColumns <= 0 || pRows <= 0 || pWidth <= 0 || pHeight <= 0)
		return;

	constexpr int rowBytes = 160;
	constexpr int fixedPointUnit = 1 << 16;
	const int startX = (pCenterX - pWidth / 2) * fixedPointUnit;
	int destinationY = (pCenterY - pHeight / 2) * fixedPointUnit;
	const int stepX = pWidth * fixedPointUnit / pColumns;
	const int stepY = pHeight * fixedPointUnit / pRows;
	uint8* hill = mImageHillSprites.mData->data();

	for (int y = 0; y < pRows; ++y) {
		const uint8* source = pGraphics + y * rowBytes;
		uint8* destination = hill + (destinationY >> 16) * rowBytes;
		int destinationX = startX;

		for (int x = 0; x < pColumns; ++x) {
			const int sourceShift = (x & 1) ? 0 : 4;
			const uint8 pixel = (source[x / 2] >> sourceShift) & 0x0F;
			const int pixelX = destinationX >> 16;
			const int destinationShift = (pixelX & 1) ? 0 : 4;
			uint8& packed = destination[pixelX >> 1];
			packed = (packed & ~(0x0F << destinationShift)) | (pixel << destinationShift);
			destinationX += stepX;
		}
		destinationY += stepY;
	}
}

void cGraphics_PC::PlayDesktopBriefing(bool pShowHelicopter, eTileTypes pTileset, std::string pTop, std::string pBottom) {
	const auto& placements = BackgroundPositions[pTileset];
	mImageMissionIntro.CopyPalette(mPalette, 0x100, 0);
	mSurface->paletteSet(mPalette);

	auto drawLayers = [&](const BriefingLayerPositions& positions) {
		BlitBriefingLayer<false>(*mSurface, *mBriefingArt.mFarClouds, placements[0], positions.mFar);
		BlitBriefingLayer<true>(*mSurface, *mBriefingArt.mBackClouds, placements[1], positions.mBack);
		BlitBriefingLayer<true>(*mSurface, *mBriefingArt.mMiddleClouds, placements[2], positions.mMiddle);
		BlitBriefingLayer<false>(*mSurface, *mBriefingArt.mTrees, placements[3], positions.mMiddle);

		if (pShowHelicopter) {
			const int offset = ParaHeliFrameOffsets[mGame.mBriefingHelicopter_FrameCounter];
			const SpriteSource helicopter{ mBriefingArt.mHelicopter->data() + offset, 0xE0 };
			SpriteDraw draw{ helicopter, mGame.mBriefingHelicopter_ScreenX, mGame.mBriefingHelicopter_ScreenY, 0x40, 0x18 };
			if (ClipSpriteToViewport(draw))
				DrawSprite(draw);
		}

		BlitBriefingLayer<true>(*mSurface, *mImageMissionIntro.mData, placements[4], positions.mFront);
	};
	RunBriefing(pTop, pBottom, 0xB5, BriefingSkipInput::MouseButtons, drawLayers);
}
