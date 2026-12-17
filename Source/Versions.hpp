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

#include <string_view>
#include <optional>
#include "SharedBuffer.hpp"

struct sFile {
	const char* mName;
	std::string_view mChecksum;
	std::string_view mAlternateChecksum{};
	// Console readers can identify a release before checking individual assets.
	bool mReleaseFingerprint = false;

	bool HasChecksum() const { return !mChecksum.empty() || !mAlternateChecksum.empty(); }
	bool MatchesChecksum(std::string_view pChecksum) const {
		return !pChecksum.empty() && (pChecksum == mChecksum || pChecksum == mAlternateChecksum);
	}
};

class cResources;
class cGraphics;
class cFodder;
class cSound;
class sFodderParameters;

struct sGameVersion : public sVersion {

	const std::string				mDataPath;
	const std::string				mShortName;     // ≤12 chars, UI display ("CF1 AMIGA", "AP+", "NVF", "PCFORMAT")
	const std::vector<sFile>		mFiles;

	sGameVersion(const std::string& pName, eGame pGame, ePlatform pPlatform, eRelease pRelease,
	             const std::string& pDataPath, const std::string& pShortName,
	             const std::vector<sFile>& pFiles) :
		sVersion(pName,pGame,pPlatform,pRelease), mDataPath(pDataPath), mShortName(pShortName), mFiles(pFiles) {

	}

	bool hasGfx(eGFX_Types pGfxType) const {
		auto gfx = getGfxTypes();
		return std::find(gfx.begin(), gfx.end(), pGfxType) != gfx.end();
	}

	bool hasTileset(eTileTypes pTileType, eTileSub pSub = eTileSub::eTileSub_0 ) const {
		auto tiles = getTileTypes();

		return std::find_if(tiles.begin(), tiles.end(),
			[pTileType, pSub](const sTileset& ms) {
				if (ms.Type != pTileType)
					return false;

				return std::find(ms.Subs.begin(), ms.Subs.end(), pSub) != ms.Subs.end();
		}
		) != tiles.end();
	}

    bool hasBriefingScreen() const {
        return hasGfx(eGFX_BRIEFING);
    }

    bool isCartridge() const { return mPlatform == ePlatform::SNES || mPlatform == ePlatform::Genesis; }
    std::optional<size_t> CartridgeHeaderSize(uintmax_t pSize) const;
    tSharedBuffer ReadCartridge(const std::string& pPath, size_t* pHeader = nullptr) const;

    bool hasServiceScreen() const {
        return hasGfx(eGFX_SERVICE);
    }

    cDimension GetScreenSize() const {
        if (isAmiga())
            return { 320,225 };

        return { 320,200 };
    }

    cDimension GetSecondScreenSize() const {
        if (isAmiga())
            return { 320,260 };

        return { 320,200 };
    }

	std::vector<eGFX_Types> getGfxTypes() const;
	std::vector<sTileset> getTileTypes() const;

	std::vector<sIntroText>* getIntroData() const;

    std::shared_ptr<cResources> GetResources() const;
    std::shared_ptr<cResources> LocateConsoleResources(const sFodderParameters& pParams) const;
    std::unique_ptr<cGraphics> CreateGraphics(cFodder& pGame) const;
    std::shared_ptr<cSound> GetSound(const std::shared_ptr<cResources>& pResources) const;
	bool CanUseAmigaSound() const;

	std::string getDataPath() const;
	std::string getDataFilePath(std::string pFile) const;
};

class cVersions {

protected:

public:

    bool isCampaignKnown(const std::string& pName) const;
    bool isCampaignAvailable(const std::string& pName) const;

    std::vector<std::string> GetCampaignNames() const;

    const sGameVersion* GetForCampaign(const std::string& pCampaign, ePlatform pPlatform = ePlatform::Any) const;
    const sGameVersion* GetForMapMode(const sGameVersion& pVersion, bool pRandom) const;
    const sGameVersion* GetForTileset(eTileTypes pTileType, eTileSub pSub, bool pIncludeDemos = true,
                                    std::optional<eGame> pGame = {}, ePlatform pPlatform = ePlatform::Any) const;
    const sGameVersion* GetForAtlasPack(const std::string& pPack) const;
    const sGameVersion* GetRetail(const ePlatform pPlatform, const eGame pGame) const;
    const sGameVersion* GetDemo() const;

    bool AnyRetailAvailable() const;

    // Pick a version (retail or demo) whose getGfxTypes() includes
    // eGFX_BRIEFING + eGFX_FONT — i.e. one that can draw menu chrome
    // (briefing boxes, fonts, buttons). Used by the first-run setup wizard
    // because most Amiga magazine demos ship without these sheets.
    // Preference order: desktop retail → PCFormat → first demo with briefing → null.
    const sGameVersion* GetVersionForMenuChrome() const;
};

extern const std::vector<sGameVersion> KnownGameVersions;
