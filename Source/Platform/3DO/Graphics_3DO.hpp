#pragma once

#include "Resource_3DO.hpp"

class cGraphics_3DO : public cGraphics_Amiga {
	const cResources_3DO& mResources;
    static constexpr uint8 UiColorStart = 0xB0;
    std::array<cPalette, 255 - UiColorStart> mUiColors{};

	sImage LoadSheet(const std::string& pFilename, uint16 pHeight) const;
	IndexedMapArt LoadMapArt(const MapGraphicsAssets& pAssets) const;

public:
    void LoadBriefingFont(ConsoleBriefingFont& pFont) const override;
    bool LoadMapGraphics(cResources& pResources, const cMapData& pMap, const MapGraphicsAssets& pAssets) override;
	cGraphics_3DO(cFodder& pGame, const cResources_3DO& pResources)
        : cGraphics_Amiga(pGame), mResources(pResources) {}

    void LoadUiSprites() override;
    void PlayIntro() override;
    void ShowResults(bool pWon) override;
    void PaletteSet(cSurface* pTarget = nullptr) override;
	ConsoleBriefingArt LoadConsoleBriefingArt(eTileTypes pTileset) const override;
	BriefingObjectivesLayout GetBriefingObjectivesLayout() const override;
	ConsoleRecruitmentArt LoadRecruitmentArt() const override;
	std::optional<ConsoleServiceArt> LoadConsoleServiceArt(ServiceScreen pScreen) const override;
	std::unique_ptr<SDL_Surface, decltype(&SDL_DestroySurface)> LoadCel(const std::string& pFilename) const;
	std::unique_ptr<SDL_Surface, decltype(&SDL_DestroySurface)> LoadRawScreen(const std::string& pFilename) const;

};
