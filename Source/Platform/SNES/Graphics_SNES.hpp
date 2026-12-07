#pragma once

class cResources_SNES;

class cGraphics_SNES : public cGraphics_Amiga {
public:
    void LoadBriefingFont(ConsoleBriefingFont& pFont) const override;
    bool LoadMapGraphics(cResources& pResources, const cMapData& pMap, const MapGraphicsAssets& pAssets) override;
    const sSpriteSheet* GetSpriteFrame(eGFX_Types pSheet, int16 pType, int16 pFrame) const override;
    SpriteSource GetSpriteFrameSource(const sSpriteSheet& pFrame) override;
    void LoadUiSprites() override;
    void PlayIntro() override;
    void ShowResults(bool pWon) override { ShowConsoleResults(pWon); }
    bool IsRecruitmentOptionsKey(uint8 pKey) const override { return pKey == SDL_SCANCODE_TAB; }
    void ShowRecruitmentOptions() override;
    std::array<SDL_Rect, 2> RecruitmentSaveLoadButtons() const override {
        return {SDL_Rect{3, 4, 34, 16}, SDL_Rect{219, 4, 34, 16}};
    }
    void PaletteSet(cSurface* pTarget = nullptr) override;
    void DrawSidebarSpriteToBuffer(int16 pType, uint8* pDestination, size_t pCapacity) override;
    enum class Card { Title, Virgin, PanelComp, SiliconSketches, Sensible,
                      License, CreditsDesign, CreditsSound, CreditsProduction };
    using Surface = std::unique_ptr<SDL_Surface, decltype(&SDL_DestroySurface)>;
    static constexpr uint8 TerrainPaletteOffset = 0x20;

    cGraphics_SNES(cFodder& pGame, cResources_SNES& pResources)
        : cGraphics_Amiga(pGame), mResources(pResources) {}
    IndexedMapArt LoadTerrain(size_t pTerrain) const;
    Surface LoadCard(Card pCard) const;
    ConsoleRecruitmentArt LoadRecruitmentArt() const override;
    ConsoleBriefingArt LoadConsoleBriefingArt(eTileTypes pTileset) const override;
    BriefingObjectivesLayout GetBriefingObjectivesLayout() const override;
    std::optional<ConsoleServiceArt> LoadConsoleServiceArt(ServiceScreen pScreen) const override;
    ConsoleResultArt LoadConsoleResultArt(bool pWon) const override;

private:
    static constexpr size_t GameplaySpriteTypes = 0xe8;
    bool LoadGameplaySprites(size_t pTerrain);

    cResources_SNES& mResources;
    int mGameplayTerrain = -1;
    std::array<std::vector<sSpriteSheet>, GameplaySpriteTypes> mGameplayFrames;
    std::vector<std::vector<uint8>> mGameplayPixels;
    std::array<BriefingBitmap, 203> mSidebarFrames;
    std::array<cPalette, 16> mSidebarPalette{};
};
