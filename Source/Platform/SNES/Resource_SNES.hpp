#pragma once

#include "Resources.hpp"

class cMapData;
class sFodderParameters;
struct sGameVersion;

class cResources_SNES : public cResources {
    tSharedBuffer mRom;
    size_t mHeader = 0;
    mutable std::array<tSharedBuffer, 20> mMapBlocks{};

    uint16 ReadWord(size_t pOffset) const;
    size_t ReadLoROMOffset(size_t pPointer) const;

public:
    explicit cResources_SNES(const sGameVersion& pRelease) : cResources(pRelease) {}
    struct ControlSettings {
        bool mSwapMouseButtons = false;
        bool mStereo = false;
        SDL_Scancode mMap = SDL_SCANCODE_M;
        SDL_Scancode mWeapon = SDL_SCANCODE_SPACE;

        SDL_Scancode MapKey(SDL_Scancode pKey) const;
    };

    ControlSettings& Controls() { return mControls; }
    const ControlSettings& Controls() const { return mControls; }
    SDL_Scancode MapMissionKey(SDL_Scancode pKey) const override { return mControls.MapKey(pKey); }
    int MapMissionMouseButton(int pButton) const override {
        return mControls.mSwapMouseButtons ? (pButton == 1 ? 2 : 1) : pButton;
    }
    bool Locate(const sFodderParameters& pParams);
    tSharedBuffer fileGet(const std::string& pName) const override;
    tSharedBuffer FindPackFile(const std::string&) const override { return {}; }
    std::shared_ptr<cMapData> LoadRetailPhase(const cCampaign&, const std::string& pName) const override;
    tSharedBuffer LoadTerrainTiles(size_t pTerrain) const;
    const uint8* Read(size_t pOffset, size_t pBytes) const;
    static int TerrainIndex(eTileTypes pType, eTileSub pSub);

private:
    ControlSettings mControls;
};
