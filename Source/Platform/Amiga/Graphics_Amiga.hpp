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

#include <unordered_map>

const extern sSpriteSheet* mSpriteSheetTypes_InGame_Amiga[];
const extern sSpriteSheet* mSpriteSheetTypes_InGame_Amiga_TheOne[];
const extern sSpriteSheet* mSpriteSheetTypes_Font_Amiga[];
const extern sSpriteSheet* mSpriteSheetTypes_Recruit_Amiga[];
const extern sSpriteSheet* mSpriteSheetTypes_Hill_Amiga[];
const extern sSpriteSheet* mSpriteSheetTypes_Briefing_Amiga[];
const extern sSpriteSheet* mSpriteSheetTypes_Service_Amiga[];


class cGraphics_Amiga : public cGraphics {
	SpriteTable GameplaySpriteTable() const override;
	void DrawMapTiles(const MapTileDrawing::Region& pRegion, cSurface& pTarget, MapTileDrawing::Pass pPass) override;
	void ApplyMapPalette(cSurface& pTarget);

private:
	struct IndexedSpriteSheet {
		const uint8* mPlanar;
		std::vector<uint8> mPixels;
	};

	std::unordered_map<const sILBM_BMHD*, IndexedSpriteSheet> mIndexedSpriteSheets;

	const uint8* GetIndexedSpritePixels(const SpriteSource& pSource, int pRows, int pRowBytes, int pStride) const;
	void DrawSpriteRows(const SpriteSource& pSource, uint8* pDestination, int pRows, int pRowBytes,
		int pSourceStride, int pDestinationStride) const;
	void DrawWrappedBriefingLayer(const SpriteDraw& pDraw, int16 pWrapX);
	void DrawClippedBriefingSprite(const SpriteDraw& pDraw);
	void DrawBriefingHelicopterFrame(uint16 pFrame, int pX, int pY);
	bool ClipPlanarSprite(SpriteDraw& pDraw, bool pWidthInPixels);
	void DrawServiceDecoration(int16 pSpriteID, int16 pX, int16 pY);
	void PaletteBriefingSet();
	uint8 mCursorPalette = 0xE0;
	std::vector<uint8> mTerrainTiles;
	std::vector<uint8> mIndexedTerrain;
	virtual void LoadGameplaySpriteSheets(cResources& pResources, const MapGraphicsAssets& pAssets);

protected:

	void LoadIndexedMapGraphics(IndexedMapArt pArt);
	sImage LoadIlbm(cResources& pResources, const std::string& pFilename);
	virtual sImage LoadSceneImage(cResources& pResources, const std::string& pBasename);
	std::vector<uint8>* CacheSpriteSheet(sImage& pImage);
	void				PreparePStuff();
	void				PrepareBriefingImage(const std::string& pTilesetName);
	void				DrawLoadedImage(sImage& pImage, size_t pBackColor);
	void				DrawRecruitHill();

public:
	cPalette			mP2CursorPalette[32];
	bool				mP2CursorPaletteLoaded;
	explicit cGraphics_Amiga(cFodder& pGame);

	void UseDemoCursorPalette(bool pEnabled) override;
	void				LoadP2CursorPalette();

	void		LoadAndDrawImage( const std::string &pFilename, unsigned int pColors = 0, size_t pBackColor = 0 ) override;

	SpriteSource GetSpriteSource(uint16 pSegment, uint8 pPalette = 0) override;
	void		DrawMouseCursor(int pX, int pY) override;
	void		LoadUiSprites() override;
	void		LoadSpriteFont() override;
	void		LoadRecruitmentGraphics() override;
	void		LoadServiceGraphics() override;

	bool LoadMapGraphics(cResources& pResources, const cMapData& pMap, const MapGraphicsAssets& pAssets) override;
	void DrawMapOverviewMarker(cSurface& pTarget, int pX, int pY) override;
	void FinishRecruitmentSprites() override;

	void		PaletteSetOverview(cSurface& pTarget) override;
	void		PaletteSet(cSurface *pTarget) override;

	void				DrawImageRegion(const SpriteDraw& pDraw) override;
	void				DrawSprite(const SpriteDraw& pDraw, cSurface* pTarget = nullptr, const uint8* pRowPalette = nullptr) override;


	void DrawSidebarSpriteToBuffer(int16 pSpriteType, uint8* pDestination, size_t pCapacity) override;

	void DrawRecruitSprite(int16 pSourceWidth, int16 pSourceHeight, int16 pWidth,
		int16 pCenterX, int16 pCenterY, int16 pHeight, uint8* pSource) override;

	bool ClipSpriteToViewport(SpriteDraw& pDraw) override;

	void		PlayDesktopBriefing(bool pShowHelicopter, eTileTypes pTileset, std::string pTop, std::string pBottom) override;
	void		LoadBriefingGraphics(const eTileTypes pTileset) override;

	void		Recruit_Draw_Hill() override;
	void		Recruit_Draw_HomeAway() override;
	void DrawServiceHeader(ServiceScreen pScreen) override;
	void DrawServiceEntry(SpriteDraw pDraw) override;
};
