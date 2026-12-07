#pragma once

class cResources_Genesis;

class cGraphics_Genesis : public cGraphics_Amiga {
public:
    cGraphics_Genesis(cFodder& pGame, const cResources_Genesis& pResources)
        : cGraphics_Amiga(pGame), mResources(pResources) {}

    void LoadBriefingFont(ConsoleBriefingFont& pFont) const override;
    bool LoadMapGraphics(cResources& pResources, const cMapData& pMap, const MapGraphicsAssets& pAssets) override;
    const sSpriteSheet* GetSpriteFrame(eGFX_Types pSheet, int16 pType, int16 pFrame) const override;
    SpriteSource GetSpriteFrameSource(const sSpriteSheet& pFrame) override;
    void LoadUiSprites() override;
    void PlayIntro() override;
    void ShowResults(bool pWon) override { ShowConsoleResults(pWon); }
    void DrawSidebarSpriteToBuffer(int16 pType, uint8* pDestination, size_t pCapacity) override;
    void PaletteSet(cSurface* pTarget = nullptr) override;
    ConsoleRecruitmentArt LoadRecruitmentArt() const override;
    std::optional<ConsoleServiceArt> LoadConsoleServiceArt(ServiceScreen pScreen) const override;
    ConsoleResultArt LoadConsoleResultArt(bool pWon) const override;
    ConsoleBriefingArt LoadConsoleBriefingArt(eTileTypes pTileset) const override;
    BriefingObjectivesLayout GetBriefingObjectivesLayout() const override;

    using Surface = std::unique_ptr<SDL_Surface, decltype(&SDL_DestroySurface)>;
    Surface LoadIntroCard(size_t pCard) const;

private:
    Surface LoadTextCard(size_t pOffset, size_t pSize) const;
    IndexedMapArt LoadMapArt(size_t pTerrain, eTileSub pSub) const;
    static constexpr size_t GameplayTypes = 0xe8;
    void LoadGameplaySprites(size_t pTerrain);

    const cResources_Genesis& mResources;
    int mGameplayTerrain = -1;
    std::array<std::vector<sSpriteSheet>, GameplayTypes> mGameplayFrames;
    std::vector<std::vector<uint8>> mGameplayPixels;
    std::array<BriefingBitmap, 206> mSidebarFrames;
    std::array<cPalette, 16> mSidebarPalette{};
};
