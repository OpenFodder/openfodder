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
#include <optional>

class cFodder;
class cMapData;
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
	int mIndexedStride = 0;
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
	std::string mBaseFilename;
	std::string mSubFilename;
	std::string mTerrainPalette;
	std::string mArmySheet;
	std::string mHelicopterSheet;
};

struct IndexedMapArt {
    std::vector<uint8> mTiles;
    sImage mArmy;
    sImage mCopt;
    std::vector<cPalette> mTerrainColors;
    size_t mTerrainColorStart = 0;
};

struct ConsoleRecruitmentArt {
    static constexpr int RecruitWidth = 16;
    static constexpr int RecruitHeight = 13;
    static constexpr int RecruitPixels = RecruitWidth * RecruitHeight;
    static constexpr int RecruitFrames = 24;

    int mWidth = 0;
    int mHeight = 0;
    cDimension mScreenSize{0, 0};
    std::array<cPalette, 256> mPalette{};
    // The hillside is followed by four uniform colours with six frames each.
    std::vector<uint8> mPixels;
    size_t mHillAtlas = 0;
    size_t mSidebarAtlas = 0;
    std::array<std::vector<SDL_Rect>, 26> mGuiFrames;
    std::array<SDL_Rect, 9> mGraves{};
    std::vector<std::array<SDL_Rect, 9>> mGraveFrames;
    std::vector<int> mRecruitDepthRows;
    std::array<SDL_Rect, 3> mForeground{};
    std::vector<SDL_Rect> mTruck;
    std::array<SDL_Rect, 209> mSidebarFrames{};
    bool mUsePStuffLayout = false;
    bool mShowDiskIcons = false;
};

struct BriefingBitmap {
    int mWidth = 0;
    int mHeight = 0;
    std::vector<uint8> mPixels;
};

struct ConsoleBriefingFont {
    struct Glyph {
        BriefingBitmap mBitmap;
        int mAdvance = 0;
    };
    std::array<cPalette, 256> mPalette{};
    std::array<Glyph, 128> mLarge;
    std::array<Glyph, 128> mSmall;
    uint8 mLineColor = 0xFE;
};

struct ConsoleBriefingArt : ConsoleBriefingFont {
    struct Layer {
        BriefingBitmap mBitmap;
        int mY = 0;
    };
    cDimension mScreenSize{0, 0};
    std::array<Layer, 4> mLayers;
    std::array<BriefingBitmap, 4> mHelicopter;
    int mCaptionY = 0;
};

struct BriefingObjectivesLayout {
    cDimension mScreenSize{0, 0};
    int mLeftMargin = 19;
    int mRightMargin = 19;
    int mPhaseY = 29;
};

struct ConsoleServiceArt {
	cDimension mScreenSize{0, 0};
	std::array<cPalette, 256> mPalette{};
	BriefingBitmap mHeading;
	BriefingBitmap mDecoration;
	BriefingBitmap mNameplate;
	std::array<ConsoleBriefingArt::Glyph, 128> mNames;
	std::array<ConsoleBriefingArt::Glyph, 128> mMission;
	std::array<BriefingBitmap, 16> mRanks;
	int mRankOffset = 0;
	int mHeadingY = 8;
	int mDecorationY = 64;
	int mRollTop = 36;
};

struct ConsoleResultArt {
	using Surface = std::unique_ptr<SDL_Surface, decltype(&SDL_DestroySurface)>;
	Surface mPicture{nullptr, SDL_DestroySurface};
	Surface mCaption{nullptr, SDL_DestroySurface};
};

enum class eTextAlign { Left, Centre, Right };

class cGraphics {
	friend class cGraphics_3DO;
	std::optional<ConsoleBriefingFont> mBriefingFont;
	std::optional<ConsoleBriefingArt> mPreparedBriefing;
protected:
	virtual void LoadBriefingFont(ConsoleBriefingFont&) const {}
	virtual ConsoleBriefingArt LoadConsoleBriefingArt(eTileTypes) const { return {}; }
	virtual void LoadBriefingGraphics(eTileTypes pTileset) = 0;
	virtual void PlayDesktopBriefing(bool pShowHelicopter, eTileTypes pTileset,
		std::string pTop, std::string pBottom) = 0;
	static void RemapIndexedPalette(const cPalette* source, cPalette* destination, size_t colorLimit,
		std::initializer_list<std::vector<uint8>*> images, bool reserveCursor = false);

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
		const std::function<void(const BriefingLayerPositions&)>& pDrawLayers, const ConsoleBriefingArt* pArt = nullptr);

	bool PlayIntroCard(SDL_Texture* pTexture, int pWidth, int pHeight, uint64 pDuration, uint64 pFadeDuration = 0);
	void ShowConsoleResults(bool pWon);
	bool RunScene(uint64 pDuration, const std::function<bool()>& pDismiss,
		const std::function<bool(uint64)>& pDrawFrame);

	bool ClipSpriteRows(SpriteDraw& pDraw, int pSourceStride);
	static int RoundedRightOverhang(int pPixels);
	static int SidebarRowsToDraw(size_t pCapacity, int pRows, int pRowPixels, int pStride);
	static void DrawSidebarBitmap(const BriefingBitmap& pBitmap, uint8* pDestination, size_t pCapacity, int pMaxWidth);
private:
	const SpriteTables mSpriteTables;
	const SidebarLayout mSidebarLayout;
	ConsoleRecruitmentArt mConsoleRecruitment;
	void DrawRecruitmentPixels(const uint8* pPixels, int pStride, int pWidth, int pHeight,
	                           int pX, int pY, cSurface& pTarget) const;
	SpriteTable GetSpriteTable(eGFX_Types pSheet) const;
	// The four layers keep their scroll positions between briefings on the same renderer.
	std::array<int32, 4> mBriefingScroll{};

	BriefingLayerPositions AdvanceBriefingLayers(float pTimeScale);
	void LoadConsoleRecruitmentArt();
	void DrawConsoleRecruitmentBackground();
	bool HasConsoleRecruitmentHud() const { return mConsoleRecruitment.mHillAtlas != 0; }
	void PlayConsoleBriefing(const ConsoleBriefingArt& pArt, bool pShowHelicopter,
		const std::string& pTop, const std::string& pBottom);

public:
	const ConsoleBriefingFont* BriefingFont();
	bool ApplyBriefingFontPalette(cSurface& pTarget, bool pUseNow = true);
	cSurface* PrepareMenuPalette(cSurface& pTarget, bool pIncludeDesktop = false);
	struct SaveDialogLayout {
		bool mUseBriefingFont;
		size_t mButtonYOffset;
	};
	SaveDialogLayout PrepareSaveDialog(bool pSaveDialog, bool pEnterName = false);
	std::pair<uint8, uint8> SaveDialogColors(uint8 pShadow, uint8 pBorder) const;
	virtual BriefingObjectivesLayout GetBriefingObjectivesLayout() const { return {}; }
	int DrawBriefingGlyph(const ConsoleBriefingFont::Glyph& pGlyph, int pX, int pY, cSurface* pTarget);
	void DrawConsoleBriefingText(const ConsoleBriefingArt& pArt, std::string_view pText,
		int pY, bool pLarge, bool pUnderline = false, int pOffset = 0, int pMaxWidth = 0,
		eTextAlign pAlign = eTextAlign::Centre);
	enum class ServiceScreen { Casualties, Promotions };
	// No value selects the sprite-sheet roll. An empty scene means native art is missing.
	virtual std::optional<ConsoleServiceArt> LoadConsoleServiceArt(ServiceScreen) const { return std::nullopt; }
	virtual ConsoleResultArt LoadConsoleResultArt(bool) const { return {}; }
	virtual void PlayIntro();
	virtual bool IsRecruitmentOptionsKey(uint8) const { return false; }
	virtual void ShowRecruitmentOptions() {}
	virtual std::array<SDL_Rect, 2> RecruitmentSaveLoadButtons() const { return {}; }
	virtual void ShowResults(bool pWon);
	void DrawConsoleServiceHeader(const ConsoleServiceArt& pArt);
	void DrawConsoleServiceRow(const ConsoleServiceArt& pArt, std::string_view pText, int pY, int pRank);

	virtual ~cGraphics() = default;

	virtual SpriteSource GetSpriteSource(uint16 pSegment, uint8 pPalette = 0) = 0;
	virtual SpriteSource GetSpriteFrameSource(const sSpriteSheet& pFrame);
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
	virtual bool LoadMapGraphics(cResources& pResources, const cMapData& pMap, const MapGraphicsAssets& pAssets) = 0;

	virtual void		PaletteSetOverview(cSurface& pTarget) = 0;
	virtual void		PaletteSet(cSurface* pTarget = nullptr) = 0;

	virtual void		DrawImageRegion(const SpriteDraw& pDraw) = 0;
	virtual void		DrawSprite(const SpriteDraw& pDraw, cSurface* pTarget = nullptr, const uint8* pRowPalette = nullptr) = 0;

	virtual const sSpriteSheet* GetSpriteFrame(eGFX_Types pSheet, int16 pSpriteType, int16 pFrame) const;
	virtual bool		ClipSpriteToViewport(SpriteDraw& pDraw) = 0;

	void CopySidebarToSurface(int16 pStartY = 0, cSurface* pSurface = nullptr);
	void DrawSidebarSprite(int16 pSpriteType, size_t pX, size_t pY);
	// The destination points at the first pixel of a sprite in a sidebar-width buffer.
	virtual void DrawSidebarSpriteToBuffer(int16 pSpriteType, uint8* pDestination, size_t pCapacity) = 0;
	std::vector<uint8> CaptureSidebarRows(uint16 pRow, int pRows) const;
	void RestoreSidebarRows(uint16 pRow, const std::vector<uint8>& pPixels);
	virtual void DrawRecruitSprite(int16 pSourceWidth, int16 pSourceHeight, int16 pWidth,
		int16 pCenterX, int16 pCenterY, int16 pHeight, uint8* pSource) = 0;

	bool PrepareBriefingAnimation(eTileTypes pTileset, bool pSkipBriefing);
	void PlayBriefingAnimation(bool pShowHelicopter, eTileTypes pTileset,
		std::string pTop, std::string pBottom);

	virtual void FinishRecruitmentSprites() {}
	void PrepareRecruitmentScreen();
	void DrawRecruitmentScreen();
	virtual ConsoleRecruitmentArt LoadRecruitmentArt() const { return {}; }
	void ApplyConsoleRecruitmentPalette(cSurface& pTarget);
	bool DrawConsoleRecruitmentActor(int pType, int pFrame, int pX, int pY);
	bool DrawConsoleRecruitmentSprite(eGFX_Types pSheet, int pType, int pFrame,
	                                  int pX, int pY, cSurface* pTarget);
	bool HasRecruitmentSheet() const { return !mImageHillBackground.mData->empty(); }
	bool HasRecruitmentArt() const { return HasRecruitmentSheet() || HasConsoleRecruitmentHud(); }
	bool HasRecruitmentTruck() const { return HasRecruitmentSheet() || !mConsoleRecruitment.mTruck.empty(); }
	cDimension RecruitmentScreenSize() const;
	virtual void		Recruit_Draw_Hill() = 0;
	virtual void		Recruit_Draw_HomeAway() = 0;
};
