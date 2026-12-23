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
#include "Versions_Files.hpp"
#include "FileSystem.hpp"
#ifndef OPENFODDER_NO_CONSOLES
#include "Platform/3DO/Graphics_3DO.hpp"
#include "Platform/SNES/Graphics_SNES.hpp"
#include "Platform/SNES/Resource_SNES.hpp"
#include "Platform/Genesis/Graphics_Genesis.hpp"
#include "Platform/Genesis/Resource_Genesis.hpp"
#ifndef OPENFODDER_NO_MIXER
#include "Platform/3DO/Sound_3DO.hpp"
#include "Platform/SNES/Sound_SNES.hpp"
#include "Platform/Genesis/Sound_Genesis.hpp"
#endif
#endif

const std::vector<sTileset> Retail_Tile_Types = {
	{ eTileTypes_Jungle,	{ eTileSub_0, eTileSub_1 } },
    { eTileTypes_Desert,	{ eTileSub_0 } },
    { eTileTypes_Ice,		{ eTileSub_0 } },
    { eTileTypes_Moors,		{ eTileSub_0 } },
    { eTileTypes_Int,		{ eTileSub_0 } },
};

const std::vector<sTileset> PCFormat_TileTypes = {
	{ eTileTypes_Jungle,	{ eTileSub_0, eTileSub_1 } },
	{ eTileTypes_Ice,		{ eTileSub_0 } },
};

const std::vector<sTileset> AmigaFormat_Tile_Types = {
	{ eTileTypes_AFX,		{ eTileSub_0 } },
};

const std::vector<sTileset> AmigaTheOne_TileTypes = {
	{ eTileTypes_Jungle,	{ eTileSub_0, eTileSub_1 } },
	{ eTileTypes_Ice,		{ eTileSub_0 } },
};

const std::vector<sTileset> AmigaPlus_Tile_Types = {
	{ eTileTypes_Jungle,	{ eTileSub_1 } },
};

const std::vector<sTileset> AmigaAction_Tile_Types = {
	{ eTileTypes_Jungle,	{ eTileSub_0, eTileSub_1 } },
};

const std::vector<sTileset> AmigaNVF_Tile_Types = {
	{ eTileTypes_Desert,	{ eTileSub_0 } },
	{ eTileTypes_Ice,		{ eTileSub_0 } },
};

const std::vector<sTileset> AmigaAL_Tile_Types = {
	{ eTileTypes_Int,	{ eTileSub_0 } },
};

const std::vector<eGFX_Types> Retail_GFX_Types = {
    eGFX_IN_GAME,	eGFX_IN_GAME2,
    eGFX_FONT,		eGFX_HILL,
    eGFX_RECRUIT,   eGFX_BRIEFING,
    eGFX_SERVICE,   eGFX_RANKFONT,
    eGFX_PSTUFF
};

const std::vector<eGFX_Types> Amiga_Demo_GFX_Types = {
    eGFX_IN_GAME,	eGFX_IN_GAME2,
    eGFX_PSTUFF
};

const std::vector<eGFX_Types> PCFormat_GFX_Types = {
    eGFX_IN_GAME,	eGFX_IN_GAME2,
    eGFX_FONT,      eGFX_HILL,
    eGFX_RECRUIT,   eGFX_BRIEFING,
    eGFX_SERVICE,   eGFX_RANKFONT,  
    eGFX_PSTUFF
};

/**
 * Known versions of Cannon Fodder
 */
// Constructor signature: name, game, platform, release, dataPath, shortName, files
//
// Short names: ≤12 chars, all-caps, used in the wizard and any "now playing"
// UI. They MUST be distinct so ePathKind/ResourceMan diagnostics can refer
// to a release unambiguously.
const std::vector<sGameVersion> KnownGameVersions = {

	/* Retail */
	{ "Cannon Fodder",					eGame::CF1, ePlatform::Amiga,	eRelease::Retail,	"Amiga",	"CF1 AMIGA",	mAmigaFiles },
	{ "Cannon Fodder",					eGame::CF1, ePlatform::Amiga,	eRelease::Retail,	"Amiga_CD",	"CF1 CD32",	mAmigaCD32Files },
	{ "Cannon Fodder",					eGame::CF1, ePlatform::PC,		eRelease::Retail,	"Dos_CD",	"CF1 DOS",	mPCFiles },
	{ "Cannon Fodder 2",				eGame::CF2, ePlatform::Amiga,	eRelease::Retail,	"Amiga2",	"CF2 AMIGA",	mAmiga2Files },
	{ "Cannon Fodder 2",				eGame::CF2, ePlatform::PC,		eRelease::Retail,	"Dos2_CD",	"CF2 DOS",	mPC2Files },

#ifndef OPENFODDER_NO_CONSOLES
	{ "Cannon Fodder", eGame::CF1, ePlatform::ThreeDO, eRelease::Retail, "3DO", "3DO", mThreeDOFiles },
	{ "Cannon Fodder", eGame::CF1, ePlatform::SNES, eRelease::Retail, "SNES", "SNES", mSNESFiles },
	{ "Cannon Fodder", eGame::CF1, ePlatform::Genesis, eRelease::Retail, "Genesis", "Genesis", mGenesisFiles },
#endif

	/* Amiga Magazine Demos */
	{ "Cannon Fodder Plus",				eGame::CF1, ePlatform::Amiga,	eRelease::AmigaPower,		    "Plus",				"AP+ DEMO",	mPlusFiles },
	{ "Amiga The One",                  eGame::CF1, ePlatform::Amiga,   eRelease::AmigaTheOne,          "AmigaTheOne",      "ONE DEMO",	mAmigaTheOneFiles },
	{ "Amiga Action",                   eGame::CF1, ePlatform::Amiga,   eRelease::AmigaAction,          "AmigaAction",      "AA DEMO",	mAmigaActionFiles },
	{ "Amiga Power Alien Levels",		eGame::CF2, ePlatform::Amiga,	eRelease::AmigaAlienLevels,		"AmigaAlienLevels",	"AP ALIEN",	mAmigaAlienLevels },
	{ "Amiga Format Christmas Special", eGame::CF1, ePlatform::Amiga,	eRelease::AmigaXMAS,		    "AmigaFormat_XMAS",	"AF XMAS",	mAmigaFormatFiles },
	{ "Amiga Format Not Very Festive",  eGame::CF2, ePlatform::Amiga,   eRelease::AmigaNotVeryFestive,  "AmigaFormat_NVF",	"AF NVF",	mAmigaFormat_NotVeryFestiveFiles },

	/* PC Demos */
	{ "PC Format",                      eGame::CF1, ePlatform::PC,      eRelease::PCFormat, "PCFormat",	"PCFORMAT",	mPCFormatFiles },

	/* Custom & Random must be last, as they depend on a previous retail version being detected first */
	{ "Single Map", eGame::CF1, ePlatform::Amiga,   eRelease::Custom,	"Custom",	"SINGLE",	{ } },
	{ "Single Map", eGame::CF1, ePlatform::PC,      eRelease::Custom,	"Custom",	"SINGLE",	{ } },
	{ "Single Map", eGame::CF2, ePlatform::Amiga,   eRelease::Custom,	"Custom",	"SINGLE",	{ } },
	{ "Single Map", eGame::CF2, ePlatform::PC,      eRelease::Custom,	"Custom",	"SINGLE",	{ } },

	{ "Random Map", eGame::CF1, ePlatform::Amiga,   eRelease::eRandom,	"Custom",	"RANDOM",	{ } },
	{ "Random Map", eGame::CF1, ePlatform::PC,      eRelease::eRandom,	"Custom",	"RANDOM",	{ } },
	{ "Random Map", eGame::CF2, ePlatform::Amiga,   eRelease::eRandom,	"Custom",	"RANDOM",	{ } },
	{ "Random Map", eGame::CF2, ePlatform::PC,      eRelease::eRandom,	"Custom",	"RANDOM",	{ } },

};

const sGameVersion* cVersions::GetRetail(const ePlatform pPlatform, const eGame pGame) const {

	auto Available = g_ResourceMan->GetAvailable();

    auto RetailRelease =
        std::find_if(Available.begin(), Available.end(),
            [pPlatform, pGame](const sGameVersion* a)->bool { return a->isRetail() && a->mGame == pGame &&
                                                                (pPlatform == ePlatform::Any || a->mPlatform == pPlatform); });

    return RetailRelease == Available.end() ? nullptr : *RetailRelease;
}

bool cVersions::AnyRetailAvailable() const {
    auto Available = g_ResourceMan->GetAvailable();
    for (auto* v : Available) {
        if (v->isRetail())
            return true;
    }
    return false;
}

const sGameVersion* cVersions::GetVersionForMenuChrome() const {
    auto Available = g_ResourceMan->GetAvailable();
    if (Available.empty())
        return nullptr;

    auto hasBriefing = [](const sGameVersion* v) {
        if (!v) return false;
        auto gfx = v->getGfxTypes();
        const bool brief = std::find(gfx.begin(), gfx.end(), eGFX_BRIEFING) != gfx.end();
        const bool font  = std::find(gfx.begin(), gfx.end(), eGFX_FONT)     != gfx.end();
        return brief && font;
    };

    // 1) Desktop retail.
    for (auto* v : Available)
        if (!v->isConsole() && v->isRetail() && hasBriefing(v))
            return v;

    // 2) PCFormat — ships in the repo and has the full PC briefing sheet.
    for (auto* v : Available)
        if (v->mRelease == eRelease::PCFormat && hasBriefing(v))
            return v;

    // 3) Any other release that happens to carry briefing data.
    for (auto* v : Available)
        if (hasBriefing(v))
            return v;

    return nullptr;
}

const sGameVersion* cVersions::GetDemo() const {
	auto Available = g_ResourceMan->GetAvailable();

    if (!Available.size())
        return 0;

    auto Release =
        std::find_if(Available.begin(), Available.end(),
            [](const sGameVersion* a)->bool { return a->mRelease == eRelease::AmigaXMAS; });

    if (Release == Available.end()) {
        Release = Available.begin();
    }


    return *Release;
}

const sGameVersion* cVersions::GetForAtlasPack(const std::string& pPack) const {
    for (auto* version : g_ResourceMan->GetAvailable()) {
        if (!version->isCustom() && version->mDataPath == pPack)
            return version;
    }
    return nullptr;
}

const sGameVersion* cVersions::GetForTileset(eTileTypes pTileType, eTileSub pSub, bool pIncludeDemos,
                                          std::optional<eGame> pGame, ePlatform pPlatform) const {
    for (auto& Version : g_ResourceMan->GetAvailable()) {

        if ((pPlatform == ePlatform::Any || Version->mPlatform == pPlatform) &&
            (!pGame || Version->mGame == *pGame) && (pIncludeDemos || !Version->isDemo()) &&
            Version->hasTileset(pTileType, pSub))
            return Version;
    }

    return 0;
}

const sGameVersion* cVersions::GetForCampaign(const std::string& pCampaign, const ePlatform pPlatform) const {
    // Look through all available versions for a campaign name match
    for (auto& Version : g_ResourceMan->GetAvailable()) {

        if (Version->mName == pCampaign && (Version->mPlatform == pPlatform || pPlatform == ePlatform::Any))
            return Version;
    }

    return nullptr;
}

const sGameVersion* cVersions::GetForMapMode(const sGameVersion& pVersion, bool pRandom) const {
    if (pVersion.isConsole())
        return &pVersion;

    for (const auto* version : g_ResourceMan->GetAvailable()) {
        if (version->mPlatform == pVersion.mPlatform && (pRandom ? version->isRandom() : version->isSingle()))
            return version;
    }
    return nullptr;
}

/**
 * Is the campaign name associated with a data version
 */
bool cVersions::isCampaignKnown(const std::string& pName) const {
    for (auto& KnownVersion : KnownGameVersions) {
        // Is this campaign known?
        if (KnownVersion.mName == pName) {
            return true;
        }
    }

    return false;
}

/**
 * Is a campaign available
 */
bool cVersions::isCampaignAvailable(const std::string& pName) const {
    if (pName == "Random Map" && !AnyRetailAvailable())
        return false;
    if (!isCampaignKnown(pName))
        return false;

    // Loop each available version
    for (auto& Version : g_ResourceMan->GetAvailable()) {

        // Is the data available for it?
        if (Version->mName == pName)
            return true;
    }

    return false;
}

std::vector<std::string> cVersions::GetCampaignNames() const {
    std::vector<std::string> SortedList;

    for (auto& KnownVersion : KnownGameVersions) {
        for (auto& Version : g_ResourceMan->GetAvailable()) {

            if (Version->mName == KnownVersion.mName) {
                // Already have this campaign?
                if (std::find(SortedList.begin(), SortedList.end(), Version->mName) != SortedList.end())
                    break;

                SortedList.push_back(KnownVersion.mName);
                break;
            }
        }
    }

    return SortedList;
}

std::shared_ptr<cResources> sGameVersion::GetResources() const {
    if (isConsole())
        return g_ResourceMan->GetConsoleResources(*this);
    if (isPC())
        return std::make_shared<cResource_PC_CD>(*this, isPCFormat() ? "CFCOVER.DAT" : "CF_ENG.DAT");
    if (isAmiga())
        return std::make_shared<cResources>(*this);
    return nullptr;
}

std::optional<size_t> sGameVersion::CartridgeHeaderSize(uintmax_t pSize) const {
    if (mPlatform == ePlatform::Genesis && pSize == 0x200000) return 0;
    if (mPlatform == ePlatform::SNES) {
        if (pSize == 0x180000) return 0;
        if (pSize == 0x180000 + 512) return 512;
    }
    return std::nullopt;
}

tSharedBuffer sGameVersion::ReadCartridge(const std::string& pPath, size_t* pHeader) const {
    const auto path = FileSystem::Resolve(pPath);
    if (path.empty() || mFiles.size() != 1) return nullptr;
    std::ifstream input(path, std::ios::binary | std::ios::ate);
    const auto size = static_cast<std::streamoff>(input.tellg());
    if (size < 0) return nullptr;
    const auto header = CartridgeHeaderSize(size);
    if (!header) return nullptr;
    auto rom = std::make_shared<std::vector<uint8_t>>(static_cast<size_t>(size));
    if (!input.seekg(0) || !input.read(reinterpret_cast<char*>(rom->data()), size) ||
        !mFiles.front().MatchesChecksum(cResourceMan::BufferMD5(rom->data() + *header, uint32(rom->size() - *header))))
        return nullptr;
    if (pHeader) *pHeader = *header;
    return rom;
}

std::shared_ptr<cResources> sGameVersion::LocateConsoleResources(const sFodderParameters& pParams) const {
#ifndef OPENFODDER_NO_CONSOLES
    const auto locate = [&](auto resources) -> std::shared_ptr<cResources> {
        if (resources->Locate(pParams))
            return resources;
        return nullptr;
    };
    switch (mPlatform) {
    case ePlatform::ThreeDO: return locate(std::make_shared<cResources_3DO>(*this));
    case ePlatform::SNES: return locate(std::make_shared<cResources_SNES>(*this));
    case ePlatform::Genesis: return locate(std::make_shared<cResources_Genesis>(*this));
    default: return nullptr;
    }
#else
    return nullptr;
#endif
}

std::unique_ptr<cGraphics> sGameVersion::CreateGraphics(cFodder& pGame) const {
#ifndef OPENFODDER_NO_CONSOLES
    if (mPlatform == ePlatform::ThreeDO)
        return std::make_unique<cGraphics_3DO>(pGame, static_cast<cResources_3DO&>(*pGame.mResources));
    if (mPlatform == ePlatform::SNES)
        return std::make_unique<cGraphics_SNES>(pGame, static_cast<cResources_SNES&>(*pGame.mResources));
    if (mPlatform == ePlatform::Genesis)
        return std::make_unique<cGraphics_Genesis>(pGame, static_cast<cResources_Genesis&>(*pGame.mResources));
#endif
    if (isPC())
        return std::make_unique<cGraphics_PC>(pGame);
    if (isAmiga()) {
        if (isCannonFodder2())
            return std::make_unique<cGraphics_Amiga2>(pGame);
        return std::make_unique<cGraphics_Amiga>(pGame);
    }
    return nullptr;
}

bool sGameVersion::CanUseAmigaSound() const {
	if (!isPC() || !isRetail())
		return false;
	const auto path = getDataPath();
	return !path.empty() && g_ResourceMan->FileExists(path + "JON.INS") &&
		g_ResourceMan->FileExists(path + "JON.SNG");
}

std::shared_ptr<cSound> sGameVersion::GetSound([[maybe_unused]] const std::shared_ptr<cResources>& pResources) const {

#ifndef OPENFODDER_NO_CONSOLES
    if (isConsole()) {
#ifndef OPENFODDER_NO_MIXER
        if (mPlatform == ePlatform::ThreeDO)
            return std::make_shared<cSound_3DO>(static_cast<const cResources_3DO&>(*pResources));
        if (mPlatform == ePlatform::SNES)
            return std::make_shared<cSound_SNES>(static_cast<const cResources_SNES&>(*pResources));
        if (mPlatform == ePlatform::Genesis)
            return std::make_shared<cSound_Genesis>(std::static_pointer_cast<const cResources_Genesis>(pResources));
#endif
        return std::make_shared<cSound_Null>();
    }
#endif

	// Check for JON.INS in the game data folder, this allows replacing PC audio with Amiga for both CF1 and CF2
	if (CanUseAmigaSound())
		return std::make_shared<cSound_Amiga>();

    if (isPC()) {
#ifndef OPENFODDER_NO_MIXER
		if (isCannonFodder2())
			return std::make_shared<cSound_PC2>();

		return std::make_shared<cSound_PC>();
#else
		return std::make_shared<cSound_Null>();
#endif
    }
    else if (isAmiga()) {
        return std::make_shared<cSound_Amiga>();
    }
    return 0;
}

std::string sGameVersion::getDataPath() const {
	
	if (isCustom()) {
		if (const auto* retail = g_Fodder->mVersions->GetRetail(mPlatform, mGame))
            return retail->getDataPath();
        return {};
	}

	return g_ResourceMan->FindVersionPath(this);
}

std::string sGameVersion::getDataFilePath(std::string pFile) const {

	// First try get the file from found files in the data folder
	auto path = g_ResourceMan->GetFilePath(this, pFile);
	if (path.size())
		return path;

	// If its custom, check the retail data
	if (isCustom()) {
		if (const auto* retail = g_Fodder->mVersions->GetRetail(mPlatform, mGame))
            path = retail->getDataFilePath(pFile);
		if (path.size() && g_ResourceMan->FileExists(path))
			return path;
	}

	// Fall back to the data folder
	return g_ResourceMan->FindVersionPath(this) + pFile;
}

std::vector<eGFX_Types> sGameVersion::getGfxTypes() const {
	switch (mRelease) {
	case eRelease::Retail:
		if (isConsole())
			return { eGFX_IN_GAME, eGFX_IN_GAME2, eGFX_HILL, eGFX_BRIEFING, eGFX_SERVICE };
		return Retail_GFX_Types;

	case eRelease::PCFormat:
		return PCFormat_GFX_Types;

	case eRelease::Custom:
		return {};

		// All other releases 
	default:
		return Amiga_Demo_GFX_Types;
	}

}

std::vector<sTileset> sGameVersion::getTileTypes() const {

	switch (mRelease) {
	case eRelease::Retail:
		return Retail_Tile_Types;
		
	case eRelease::PCFormat:
		return PCFormat_TileTypes;
		
	case eRelease::AmigaPower:
		return AmigaPlus_Tile_Types;
		
	case eRelease::AmigaTheOne:
		return AmigaTheOne_TileTypes;
		
	case eRelease::AmigaAction:
		return AmigaAction_Tile_Types;
		
	case eRelease::AmigaAlienLevels:
		return AmigaAL_Tile_Types;
		
	case eRelease::AmigaXMAS:
		return AmigaFormat_Tile_Types;
		
	case eRelease::AmigaNotVeryFestive:
		return AmigaNVF_Tile_Types;

	default:
	case eRelease::Custom:
		return {};
	}
}

std::vector<sIntroText>* sGameVersion::getIntroData() const {
	if (isAmiga()) {
		if (isCannonFodder1())
			return &mIntroText_Amiga;
		else
			return &mIntroText_Amiga2;
	}
	else {
		if (isCannonFodder1())
			return &mIntroText_PC;
		else
			return &mIntroText_PC2;
	}

}
