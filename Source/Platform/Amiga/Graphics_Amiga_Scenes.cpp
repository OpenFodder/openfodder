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

namespace {

constexpr int SpriteSheetRowBytes = 40;

// Service portraits and rank badges use offsets into different sheets.
struct ServiceSprite {
	bool mUsesRankFont;
	int mOffset;
	int mWidthInWords;
	int mHeight;
};

constexpr ServiceSprite ServiceSprites[] = {
	{ false, 0x00, 5, 0x90 },
	{ false, 0x0A, 5, 0x90 },
	{ false, 0x14, 5, 0x90 },
	{ false, 0x1E, 5, 0x90 },
	{ false, 0x1680, 5, 0x90 },
	{ false, 0x168A, 5, 0x90 },
	{ false, 0x1694, 5, 0x90 },
	{ false, 0x1E, 5, 0x90 },
	{ true, 0x2170, 0xE, 0x1C },
	{ true, 0x1D10, 0xE, 0x1C },
	{ true, 0x2B6, 8, 0x16 },
};

struct HillOverlay {
	int16 mSpriteType;
	int16 mFrame;
	int16 mX;
	int16 mY;
};

constexpr HillOverlay HillOverlays[] = {
	{ 0x12, 0, 0x90, 0xA8 },			// Top Right
	{ 0x12, 1, 0xA0, 0xA8 },
	{ 0x12, 2, 0xC0, 0xA8 },			// Bottom Right

	{ 0x13, 0, 0x30, 0xC8 },			// Truck
	{ 0x13, 1, 0x40, 0xC8 },
	{ 0x13, 2, 0x50, 0xC8 },
	{ 0x13, 3, 0x60, 0xC8 },
	{ 0x13, 4, 0x70, 0xC8 },
	{ 0x13, 5, 0x80, 0xC8 },
	{ 0x13, 6, 0x90, 0xC8 },
	{ 0x13, 7, 0xA0, 0xC8 },
	{ 0x13, 8, 0xB0, 0xC8 },
	{ 0x13, 9, 0xC0, 0xC8 },
	{ 0x13, 0xA, 0xD0, 0xC8 },
	{ 0x13, 0xB, 0xE0, 0xC8 },
	{ -1 }
};

}

void cGraphics_Amiga::LoadRecruitmentGraphics() {
    if (mGame.mVersionCurrent->isConsole())
        return;

	mImageHillBackground = LoadSceneImage(*mGame.mResources, "hills");
	mImageHillBackground.CopyPalette(mPalette, 64);
	if (!mImageHillBackground.mData->size())
		return;

	// Hill sprites are edited in place, so they need their own pixel buffer.
	mImageHillSprites = mImageHillBackground;
	mImageHillSprites.mData = std::make_shared<std::vector<uint8>>(*mImageHillBackground.mData);
	const auto* hillHeader = mImageHillBackground.GetHeader();
	const size_t bufferSize = hillHeader->ScreenSize() * (hillHeader->mPlanes + 30);
	mImageHillBackground.mData->resize(bufferSize);
	mImageHillSprites.mData->resize(bufferSize);
	mImageHillBackground.GetHeader()->mHeight = 256;
	mImageHillSprites.GetHeader()->mHeight = 257;

	// Legacy code below writes to fixed offsets in the hill sprite buffer.
	// Ensure the decoded image is large enough before using those offsets.
	constexpr size_t kHillSpriteMinSize = 0x42A0E;
	if (mImageHillSprites.mData->size() < kHillSpriteMinSize) {
		return;
	}

	// A5A7E
	uint8* a0 = mImageHillSprites.mData->data() + (29 * 40);
	uint8* a1 = mImageHillSprites.mData->data() + 0x390EE + 0x3E8;

	for (int16 d1 = 0xB7; d1 >= 0; --d1) {
		uint8* a2 = a0 + 6;
		uint8* a3 = a1 + 6;

		for (int16 d0 = 0x10; d0 >= 0; --d0) {
			writeBEWord(a3, readBEWord(a2));
			writeBEWord(a3 + 0x2828, readBEWord(a2 + 0x2800));
			writeBEWord(a3 + 0x5050, readBEWord(a2 + 0x5000));
			writeBEWord(a3 + 0x7878, readBEWord(a2 + 0x7800));

			// Clear memory which has hill sprites drawn into it
			writeBEWord(a2, 0);
			writeBEWord(a2 + 0x2800, 0);
			writeBEWord(a2 + 0x5000, 0);
			writeBEWord(a2 + 0x7800, 0);

			a2 += 2;
			a3 += 2;
		}

		a0 += 0x28;
		a1 += 0x28;
	}
}

void cGraphics_Amiga::LoadServiceGraphics() {

	mImageService = LoadSceneImage(*mGame.mResources, "morphbig");
	mImageService.CopyPalette(mPalette, 64);

	mSpriteSheet_RankFont = LoadIlbm(*mGame.mResources, "rankfont.lbm");
	CacheSpriteSheet(mImageService);
	CacheSpriteSheet(mSpriteSheet_RankFont);
}

void cGraphics_Amiga::FinishRecruitmentSprites() {
	const auto* a3 = HillOverlays;

	for (; a3->mSpriteType != -1; ++a3) {

		auto SpriteSheet = GetSpriteFrame(eGFX_RECRUIT, a3->mSpriteType, a3->mFrame);

		int d0 = SpriteSheet->mColCount - 1;
		int d1 = SpriteSheet->mRowCount - 1;

		uint8* DestBase = mImageHillSprites.mData->data();

		int16 d2 = a3->mX;
		d2 >>= 3;
		d2 &= 0xFFE;

		DestBase += d2;
		d2 = a3->mY;

		int16 d1_s = d1;
		d2 <<= 3;
		d1 = d2;
		d2 <<= 2;
		d2 += d1;
		d1 = d1_s;

		DestBase += d2;
		uint8* Source = SpriteSheet->GetDrawSource(*this).mData;
		uint8* Dest = DestBase;

		do {

			for (d2 = d1; d2 >= 0; --d2) {

				// Draw the overlay
				writeBEWord(Dest, readBEWord(Source));
				writeBEWord(Dest + 0x2828, readBEWord(Source + 0x2800));
				writeBEWord(Dest + 0x5050, readBEWord(Source + 0x5000));
				writeBEWord(Dest + 0x7878, readBEWord(Source + 0x7800));

				Source += 0x28;
				Dest += 0x28;
			}

			Source = SpriteSheet->GetDrawSource(*this).mData + 2;
			Dest = DestBase + 2;

		} while (--d0 >= 0);
	}
}

void cGraphics_Amiga::Recruit_Draw_Hill() {
	auto gravePalette = g_Resource->fileGet("grave32.pal");
	mImagePStuff.LoadPalette_Amiga(gravePalette->data(), gravePalette->size() / 2);
	DrawRecruitHill();
}

void cGraphics_Amiga::DrawRecruitHill() {
	const SpriteSource hill{ mImageHillBackground.mData->data() + 29 * SpriteSheetRowBytes + 6,
		0xD0, mImageHillBackground.GetHeader() };
	DrawImageRegion({ hill, 0x40, 0x28, 0x110 >> 3, 0xB8 });
	Recruit_Draw_HomeAway();
}

void cGraphics_Amiga::Recruit_Draw_HomeAway() {
	const char* strHomeAndAway = "HOME                AWAY";
	const int width = RecruitmentScreenSize().mWidth;
	const int centerOffset = (320 - width) / 2;

	mGame.DrawGuiSprite(eGFX_RECRUIT, 0x11, 0, 0xfe, 0);
	const auto mission = mGame.mGame_Data.mMission_Number;
	const int16 Data4 = mission > 0 && mission <= std::size(mGame.mMission_Save_Blocked)
		? mGame.mMission_Save_Blocked[mission - 1] : 0;

	// Draw Icon
	mGame.DrawGuiSprite(eGFX_RECRUIT, 0x16, 0x0, 0x0, 0);
	// Save Icon
	mGame.DrawGuiSprite(eGFX_RECRUIT, 0x17, Data4, 0x130, 0);

	mGame.DrawGuiSprite(eGFX_RECRUIT, 0xE, 0, 0x9B - centerOffset, 0x0A);

	std::string Home = tool_StripLeadingZero(std::to_string(mGame.mGame_Data.mScore_Kills_Home));
	std::string Away = tool_StripLeadingZero(std::to_string(mGame.mGame_Data.mScore_Kills_Away));
	if (mGame.mVersionCurrent->mPlatform == ePlatform::SNES) {
		if (Home.size() > 2 || Away.size() > 2) {
			mGame.Sidebar_Menu_Print("HOME", 41, 13);
			mGame.Sidebar_Menu_Print("AWAY", 201, 13);
		} else {
			mGame.String_Print(eGFX_RECRUIT, mFont_Recruit_Width, 0x0D, 41, 0x0A, "HOME");
			mGame.String_Print(eGFX_RECRUIT, mFont_Recruit_Width, 0x0D, 165, 0x0A, "AWAY");
		}
	} else {
		mGame.String_CalculateWidth(width, mFont_Recruit_Width, strHomeAndAway);
		mGame.String_Print(eGFX_RECRUIT, mFont_Recruit_Width, 0x0D, mGame.mGUI_Temp_X, 0x0A, strHomeAndAway);
	}

	mGame.Recruit_Draw_String(0x0D, 0x9A - centerOffset - (Home.length() * 0x0C), 0x0A, Home);

	mGame.Recruit_Draw_String(0x0D, 0xAA - centerOffset, 0x0A, Away);
}

void cGraphics_Amiga::DrawServiceHeader(ServiceScreen pScreen) {
	const bool promotions = pScreen == ServiceScreen::Promotions;
	DrawServiceDecoration(promotions ? 9 : 8, 0x30, 0);
	DrawServiceDecoration(promotions ? 3 : 0, 0, 0x40);
	DrawServiceDecoration(promotions ? 7 : 4, 0xF0, 0x40);
}

void cGraphics_Amiga::DrawServiceEntry(SpriteDraw pDraw) {
	if (pDraw.ClipRows(0x2C, 0xE7, SpriteSheetRowBytes))
		DrawImageRegion(pDraw);
}

void cGraphics_Amiga::DrawServiceDecoration(int16 pSpriteID, int16 pX, int16 pY) {
	const auto& sprite = ServiceSprites[pSpriteID];
	auto& sheet = sprite.mUsesRankFont ? mSpriteSheet_RankFont : mImageService;
	const SpriteSource source{ sheet.mData->data() + sprite.mOffset, 0, sheet.GetHeader() };

	const int surfaceWidth = static_cast<int>(mSurface->GetWidth());
	uint8* destination = mSurface->GetSurfaceBuffer() + (pY + 16) * surfaceWidth + pX + 16;
	DrawSpriteRows(source, destination, sprite.mHeight,
		sprite.mWidthInWords * 2, SpriteSheetRowBytes, surfaceWidth);
}

void cGraphics_Amiga::LoadBriefingGraphics(const eTileTypes pTileset) {
	const auto& tileset = mTileTypes[pTileset].mName;
	mImageMissionIntro = LoadIlbm(*mGame.mResources, tileset + "play.lbm");
	PrepareBriefingImage(tileset);
}

void cGraphics_Amiga::PrepareBriefingImage(const std::string& pTilesetName) {
	CacheSpriteSheet(mImageMissionIntro);
	if (mImageMissionIntro.mData->empty())
		return;

	const char* paletteFiles[] = { "sky.pl8", "mid.pl8", "fgnd.pl8", "fgn2.pl8", "heli.pal" };
	size_t paletteIndex = 0xA0;
	for (const char* file : paletteFiles) {
		const auto palette = g_Resource->fileGet(pTilesetName + file);
		mImageMissionIntro.LoadPalette_Amiga(palette->data(), 16, paletteIndex);
		paletteIndex += 16;
	}
}

void cGraphics_Amiga::DrawRecruitSprite(int16 pSourceWidth, int16 pSourceHeight, int16 pWidth,
	int16 pCenterX, int16 pCenterY, int16 pHeight, uint8* pSource) {
	if (pWidth <= 0 || pHeight <= 0)
		return;

	constexpr int sourcePlaneSize = 256 * SpriteSheetRowBytes;
	constexpr int hillPlaneSize = 257 * SpriteSheetRowBytes;
	constexpr int planeCount = 4;
	const int stepX = (pSourceWidth * 65536) / pWidth;
	const int stepY = (pSourceHeight * 65536) / pHeight;
	const int startX = pCenterX - pWidth / 2;
	const int startY = pCenterY - pHeight / 2;
	uint8* hill = mImageHillSprites.mData->data();
	uint32 sampleY = 0;

	for (int row = 0; row < pHeight; ++row) {
		const uint8* source = pSource + (sampleY >> 16) * SpriteSheetRowBytes;
		uint8* destination = hill + (startY + row) * SpriteSheetRowBytes;
		uint32 sampleX = 0;

		for (int column = 0; column < pWidth; ++column) {
			const int sourceX = sampleX >> 16;
			const int destinationX = startX + column;
			// Preserve the original 32-bit shift used to test the source bit.
			const uint32 sourceMask = uint32{1} << ((7 - sourceX) & 31);
			const uint8 destinationMask = 0x80 >> (destinationX & 7);
			const uint8* sourceByte = source + (sourceX >> 3);
			uint8* destinationByte = destination + (destinationX >> 3);

			for (int plane = 0; plane < planeCount; ++plane) {
				if (sourceByte[plane * sourcePlaneSize] & sourceMask)
					destinationByte[plane * hillPlaneSize] |= destinationMask;
			}
			sampleX += stepX;
		}
		sampleY += stepY;
	}
}

void cGraphics_Amiga::PlayDesktopBriefing(bool pShowHelicopter, eTileTypes, std::string pTop, std::string pBottom) {
	int bladeFrame = 0;

	PaletteSet(mSurface);
	PaletteBriefingSet();
	mSurface->palette_FadeTowardNew();

	auto drawLayer = [&](int sourceY, int destinationY, int rows, uint8 palette, int wrapX) {
		const SpriteSource source{ mImageMissionIntro.mData->data() + sourceY * SpriteSheetRowBytes,
			palette, mImageMissionIntro.GetHeader() };
		DrawWrappedBriefingLayer({ source, 16, destinationY, 0x28, rows }, wrapX);
	};
	auto drawLayers = [&](const BriefingLayerPositions& positions) {
		drawLayer(0, 40, 64, 0xA0, positions.mFar);
		drawLayer(176, 60, 74, 0xB0, positions.mBack);
		drawLayer(65, 100, 111, 0xC0, positions.mMiddle);

		if (pShowHelicopter) {
			const int x = mGame.mBriefingHelicopter_ScreenX;
			const int y = mGame.mBriefingHelicopter_ScreenY;
			DrawBriefingHelicopterFrame(203, x, y);
			DrawBriefingHelicopterFrame(204, x + 48, y);
			if (mGame.mVersionCurrent->isCannonFodder1()) {
				DrawBriefingHelicopterFrame(205 + bladeFrame, x, y - 3);
				bladeFrame = (bladeFrame + 1) % 3;
			}
		}

		drawLayer(252, 163, 48, 0xD0, positions.mFront);
	};
	RunBriefing(pTop, pBottom, 0xCB, BriefingSkipInput::ExitLoop, drawLayers);
	mGame.mMouse_Exit_Loop = false;
}
