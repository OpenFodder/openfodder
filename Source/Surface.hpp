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

const size_t		 g_MaxColors = 0xFF;

class cPalette {
public:
	uint8 mRed;
	uint8 mGreen;
	uint8 mBlue;

	cPalette() { mRed = 0; mGreen = 0; mBlue = 0; }

	uint8 getPos( size_t i ) { if (i == 0) return mRed; if (i == 1) return mGreen; if (i == 2) return mBlue; return 0; }
	void setPos( size_t i, uint8 pval ) {
		if( i == 0 )
			mRed = pval;
		if( i == 1 )
			mGreen = pval;
		if( i == 2 )
			mBlue = pval;
	}
};


class cSurface {
    static constexpr uint8 TransparentOverlayPixel = 0xFF;
    void SetBackdropMask(const uint8* pForeground, size_t pSize);
    bool mBriefingFontPalette = false;

protected:
    bool            mIsLoadedImage;
	cPalette		mPalette[ g_MaxColors ];
	cPalette		mPaletteNew[ g_MaxColors ];

	uint32			mPaletteSDL[ g_MaxColors ];

	uint8*			mSurfaceBuffer;								// Loaded Image (uses palette indexs)
	uint8*			mSurfaceBufferSaved;
	size_t			mSurfaceBufferSize;
    std::vector<uint8> mBackdropMask;
    const cSurface* mOverlayPalette = nullptr;
    uint16 mBackdropBrightness = 128;

	SDL_Surface*	mSDLSurface;
	SDL_Texture*	mTexture;

	size_t			mWidth, mHeight;
	bool			mPaletteAdjusting;


	void			clearSDLSurface(uint32 pColor = 0);						// Clear the surface

	void			paletteSDLColorSet( size_t id, cPalette *pPalette  );	// Set a color in the palette
	

public:
    static constexpr uint8 BriefingFontPaletteStart = 1;
    static constexpr uint8 BriefingFontPaletteSize = 16;
    static constexpr uint8 BriefingFontLineColor = 0xF3;

    class OutlinedOverlay {
        cSurface& mSurface;
        std::vector<uint8> mBackground;

    public:
        enum class Backdrop { Normal, Dimmed };

        explicit OutlinedOverlay(cSurface& pSurface, Backdrop pBackdrop = Backdrop::Normal,
            const cSurface* pOverlayPalette = nullptr, uint16 pBackdropBrightness = 128);
        ~OutlinedOverlay();
        OutlinedOverlay(const OutlinedOverlay&) = delete;
        OutlinedOverlay& operator=(const OutlinedOverlay&) = delete;

    private:
        const Backdrop mBackdrop;
    };

	void			surfaceSetToPalette();
	void			surfaceSetToPaletteNew();
					cSurface( size_t pWidth, size_t pHeight );
					cSurface( const cDimension& pDimension );
					~cSurface();

	void			clearBuffer(size_t pColor = 0);

	void			draw(const int16 pSkipX = 16, const int16 pSkipY = 16);						// Draw image to SDL Surface
	void			copyFrom(const cSurface* pFrom);
	void            mergeFrom(const cSurface* pFrom);
    void            mergeSurfaceBuffer(const cSurface* pFrom);

    // Dim scenery behind the supplied foreground on the next draw only.
    // Foreground value 0xFF is transparent; text and controls stay full bright.
    void            dimBackdrop(const std::vector<uint8>& pForeground);

	bool            LoadPng(const std::string &pFile);
	bool            SavePng(const std::string &pFile) const;

	void			Save();
	void			Restore();

	void			palette_SetToBlack();
	bool			palette_FadeTowardNew();
	void			palette_SetFromNew();

	void			paletteSet( const cPalette* pPalette, uint32 pColorID = 0, uint32 pColors = g_MaxColors, bool pUseNow = false );
    void            SetBriefingFontPalette(const cPalette* pColors, const cPalette& pLineColor);
    bool            HasBriefingFontPalette() const;

	void			paletteNew_SetToBlack();
	void			paletteNew_SetDimmed(uint8 pScale);

	inline SDL_Surface* GetSurface() const { return mSDLSurface; }
	inline SDL_Texture* GetTexture() const { return mTexture; };
	inline uint8*		GetSurfaceBuffer() const { return mSurfaceBuffer; }
	inline size_t		GetSurfaceBufferSize() const { return mSurfaceBufferSize; }

	inline size_t		GetWidth() const { return mWidth; }
	inline size_t		GetHeight() const { return mHeight; }

	inline bool			isPaletteAdjusting() const { return mPaletteAdjusting; }
    inline void         resetPaletteAdjusting() { mPaletteAdjusting = false; }
};
