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

const extern sSpriteSheet* mSpriteSheetTypes_InGame_PC[];
const extern sSpriteSheet* mSpriteSheetTypes_Font_PC[];
const extern sSpriteSheet* mSpriteSheetTypes_Recruit_PC[];
const extern sSpriteSheet* mSpriteSheetTypes_Hill_PC[];
const extern sSpriteSheet* mSpriteSheetTypes_Briefing_PC[];
const extern sSpriteSheet* mSpriteSheetTypes_Service_PC[];

const extern uint8 mUnkStringModifier_Recruit[];

class cGraphics_PC : public cGraphics {
	SpriteTable GameplaySpriteTable() const override;
	void DrawMapTiles(const MapTileDrawing::Region& pRegion, cSurface& pTarget, MapTileDrawing::Pass pPass) override;

	void LoadRgbPalette(const uint8* pBuffer, uint32 pColors, uint32 pColorID = 0);
	sImage LoadImageResource(const std::string& pFilename, size_t pCount, size_t pPaletteOffset, size_t pStartIndex);
	void PrepareMapTiles(tSharedBuffer pBase, tSharedBuffer pSub);
	tSharedBuffer mBaseTiles;
	tSharedBuffer mSubTiles;
	const uint8* mTile_Gfx_Ptrs[480]{};

	sImage				mImageRecruit;
	struct BriefingArt {
		tSharedBuffer mFarClouds;
		tSharedBuffer mBackClouds;
		tSharedBuffer mMiddleClouds;
		tSharedBuffer mTrees;
		tSharedBuffer mHelicopter;
	};
	BriefingArt mBriefingArt;

public:
	explicit cGraphics_PC(cFodder& pGame);

	SpriteSource GetSpriteSource(uint16 pSegment, uint8 pPalette = 0) override;
	void		DrawMouseCursor(int pX, int pY) override;

	void		LoadUiSprites() override;
	void		LoadSpriteFont() override;
	void		LoadRecruitmentGraphics() override;
	void		LoadServiceGraphics() override;
	void DrawServiceHeader(ServiceScreen pScreen) override;
	void DrawServiceEntry(SpriteDraw pDraw) override;

	void		LoadAndDrawImage( const std::string &pFilename, unsigned int pColors, size_t pBackColor) override;

	bool LoadMapGraphics(cResources& pResources, const cMapData& pMap, const MapGraphicsAssets& pAssets) override;
	void DrawMapOverviewMarker(cSurface& pTarget, int pX, int pY) override;
	
	void		PaletteSetOverview(cSurface& pTarget) override;
	void		PaletteSet(cSurface *pTarget) override;

	void DrawImageRegion(const SpriteDraw& pDraw) override;
	void		DrawSprite(const SpriteDraw& pDraw, cSurface* pTarget = nullptr, const uint8* pRowPalette = nullptr) override;

	void DrawSidebarSpriteToBuffer(int16 pSpriteType, uint8* pDestination, size_t pCapacity) override;

	void DrawRecruitSprite(int16 pSourceWidth, int16 pSourceHeight, int16 pWidth,
		int16 pCenterX, int16 pCenterY, int16 pHeight, uint8* pSource) override;
	
	bool ClipSpriteToViewport(SpriteDraw& pDraw) override;

	void		LoadBriefingGraphics(const eTileTypes pTileset) override;

	void				PlayDesktopBriefing(bool pShowHelicopter, eTileTypes pTileset, std::string pTop, std::string pBottom) override;

	void		Recruit_Draw_Hill() override;
	void		Recruit_Draw_HomeAway() override;
};
