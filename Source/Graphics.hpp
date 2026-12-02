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

#include <array>
#include <functional>

class cFodder;
class cResources;
struct sSpriteSheet;
namespace MapTileDrawing {
	struct Region;
	enum class Pass;
}

void LoadAmigaPalette(cPalette* pDestination, const uint8* pSource, size_t pColors);

struct sILBM_BMHD {
	uint16	mWidth, mHeight;
	uint16	mX, mY;
	uint8	mPlanes;
	uint8	mMask;
	uint8	mCompression;
	uint8	mReserved;
	uint8	mTransparentColor;
	uint8	mAspectX, mAspectY;
	uint16	mPageWidth, mPageHeight;

	sILBM_BMHD() {
		mWidth = 0;
		mHeight = 0;
		mPlanes = 0;
	}

	uint16 ScreenSize() const {
		return (mWidth * mHeight);
	}
};

struct sImage {
	tSharedBuffer		mData;
	cDimension			mDimension;
	cPalette			mPalette[256];
	uint8				mPlanes;

protected:
	sILBM_BMHD			mBMHD;

public:

	sImage() {
		mData = std::make_shared<std::vector<uint8>>();
		mDimension = { 0,0 };
		mPlanes = 0;
	}

	sILBM_BMHD* GetHeader() {

		if (!mBMHD.mWidth || !mBMHD.mHeight) {
			mBMHD.mWidth = mDimension.mWidth;
			mBMHD.mHeight = mDimension.mHeight;
			mBMHD.mPlanes = mPlanes;
		}
		return &mBMHD;
	}

	/*
	 * Load a Palette from a location in the loaded data
	 */
	void LoadPalette(size_t pFrom, const size_t pCount, const size_t pStartColorID = 0) {

		auto Buffer = mData->data();
		const size_t BufferSize = mData->size();
		const size_t PaletteBytes = pCount * 3;
		if (pFrom >= BufferSize || (BufferSize - pFrom) < PaletteBytes)
			return;

		for (size_t ColorID = pStartColorID; ColorID < pStartColorID + pCount; ColorID++) {

			// Get the next color values
			mPalette[ColorID].mRed = *(Buffer + pFrom++);
			mPalette[ColorID].mGreen = *(Buffer + pFrom++);
			mPalette[ColorID].mBlue = *(Buffer + pFrom++);
		}
	}

	/**
	 * Load a Palette from a buffer (BIG ENDIAN)
	 */
	void LoadPalette_Amiga( const uint8 *pFrom, const size_t pCount, const size_t pStartColorID = 0 ) {

		const size_t capacity = std::size(mPalette);
		if (pStartColorID < capacity)
			LoadAmigaPalette(mPalette + pStartColorID, pFrom, std::min(pCount, capacity - pStartColorID));
	}

	void LoadAmigaRgbPalette(const uint8* pSource, size_t pBytes);

	void CopyPalette( cPalette* pDestination, const size_t pCount, const size_t pStartColorID = 0) {

		memcpy(pDestination, &mPalette[pStartColorID], sizeof(cPalette) * pCount);
	}
};

struct SpriteSource {
	uint8* mData = nullptr;
	uint8 mPalette = 0;
	const sILBM_BMHD* mPlanarHeader = nullptr;
};

struct SpriteDraw {
	SpriteSource mSource;
	int mX;
	int mY;
	int mColumns; // Width in the units of the source sheet.
	int mRows;

	bool ClipRows(int pTop, int pBottom, int pSourceStride);
};

struct MapGraphicsAssets {
	tSharedBuffer mBaseTiles;
	tSharedBuffer mSubTiles;
	std::string mTerrainPalette;
	std::string mArmySheet;
	std::string mHelicopterSheet;
};

class cGraphics {
protected:
	sImage				mSpriteSheet_InGame1;	// Army
	sImage				mSpriteSheet_InGame2;	// Copt

	sImage				mSpriteSheet_RankFont;

	sImage				mImageHillBackground;
	sImage				mImageHillSprites;
	sImage				mImageService;
	sImage				mImagePStuff;
	sImage				mImageFonts;
	sImage				mImageMissionIntro;

	cPalette			mPalette[256];

	using SpriteTable = const sSpriteSheet* const*;
	struct SpriteTables {
		SpriteTable mFont;
		SpriteTable mRecruitment;
		SpriteTable mHill;
		SpriteTable mBriefing;
		SpriteTable mService;
	};
	struct SidebarLayout {
		int mRecruitRowOffset;
		int mRecruitRowScale;
		bool mShiftSurfaceCopy;
	};

	cGraphics(cFodder& pGame, SpriteTables pSpriteTables, SidebarLayout pSidebarLayout);
	virtual SpriteTable GameplaySpriteTable() const = 0;
	virtual void DrawMapTiles(const MapTileDrawing::Region& pRegion, cSurface& pTarget, MapTileDrawing::Pass pPass) = 0;

	cSurface* const		mSurface;
	cFodder&                mGame;

	struct BriefingLayerPositions {
		int mFar;
		int mBack;
		int mMiddle;
		int mFront;
	};
	enum class BriefingSkipInput { MouseButtons, ExitLoop };

	std::string		EnsureExtension(const std::string& pFilename, const char* pExtension) const;
	void RunBriefing(const std::string& pTop, const std::string& pBottom, int pBottomY, BriefingSkipInput pSkipInput,
		const std::function<void(const BriefingLayerPositions&)>& pDrawLayers);

	bool ClipSpriteRows(SpriteDraw& pDraw, int pSourceStride);
	static int RoundedRightOverhang(int pPixels);
	static int SidebarRowsToDraw(size_t pCapacity, int pRows, int pRowPixels, int pStride);
private:
	const SpriteTables mSpriteTables;
	const SidebarLayout mSidebarLayout;
	SpriteTable GetSpriteTable(eGFX_Types pSheet) const;
	// The four layers keep their scroll positions between briefings on the same renderer.
	std::array<int32, 4> mBriefingScroll{};

	BriefingLayerPositions AdvanceBriefingLayers(float pTimeScale);

public:
	enum class ServiceScreen { Casualties, Promotions };

	virtual ~cGraphics() = default;

	virtual SpriteSource GetSpriteSource(uint16 pSegment, uint8 pPalette = 0) = 0;
	virtual void		DrawMouseCursor(int pX, int pY) = 0;
	virtual void UseDemoCursorPalette(bool) {}
	virtual void		LoadUiSprites() = 0;

	virtual void		LoadSpriteFont() = 0;
	virtual void		LoadRecruitmentGraphics() = 0;
	virtual void		LoadServiceGraphics() = 0;
	virtual void DrawServiceHeader(ServiceScreen pScreen) = 0;
	virtual void DrawServiceEntry(SpriteDraw pDraw) = 0;


	virtual void		LoadAndDrawImage( const std::string &pFilename, unsigned int pColors, size_t pBackColor = 0) = 0;


	void DrawVisibleMap();
	void DrawMapOverview(cSurface& pTarget, int pLeftTile, int pTopTile);
	virtual void DrawMapOverviewMarker(cSurface& pTarget, int pX, int pY) = 0;
	virtual void		LoadMapGraphics(cResources& pResources, const MapGraphicsAssets& pAssets) = 0;

	virtual void		PaletteSetOverview(cSurface& pTarget) = 0;
	virtual void		PaletteSet(cSurface* pTarget = nullptr) = 0;

	virtual void		DrawImageRegion(const SpriteDraw& pDraw) = 0;
	virtual void		DrawSprite(const SpriteDraw& pDraw, cSurface* pTarget = nullptr, const uint8* pRowPalette = nullptr) = 0;

	const sSpriteSheet* GetSpriteFrame(eGFX_Types pSheet, int16 pSpriteType, int16 pFrame) const;
	virtual bool		ClipSpriteToViewport(SpriteDraw& pDraw) = 0;

	void CopySidebarToSurface(int16 pStartY = 0, cSurface* pSurface = nullptr);
	void DrawSidebarSprite(int16 pSpriteType, size_t pX, size_t pY);
	// The destination points at the first pixel of a sprite in a sidebar-width buffer.
	virtual void DrawSidebarSpriteToBuffer(int16 pSpriteType, uint8* pDestination, size_t pCapacity) = 0;
	std::vector<uint8> CaptureSidebarRows(uint16 pRow, int pRows) const;
	void RestoreSidebarRows(uint16 pRow, const std::vector<uint8>& pPixels);
	virtual void DrawRecruitSprite(int16 pSourceWidth, int16 pSourceHeight, int16 pWidth,
		int16 pCenterX, int16 pCenterY, int16 pHeight, uint8* pSource) = 0;

	virtual void		PlayBriefingAnimation( const bool pShowHelicopter, const eTileTypes pTileset, const std::string pTop, const std::string pBottom) = 0;
	virtual void		LoadBriefingGraphics(const eTileTypes pTileset) = 0;

	virtual void FinishRecruitmentSprites() {}
	virtual void		Recruit_Draw_Hill() = 0;
	virtual void		Recruit_Draw_HomeAway() = 0;
};
