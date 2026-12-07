#pragma once

#include "Resources.hpp"

class cResources_Genesis : public cResources {
public:
    explicit cResources_Genesis(const sGameVersion& pRelease) : cResources(pRelease) {}

    bool Locate(const sFodderParameters& pParams);
    tSharedBuffer fileGet(const std::string& pName) const override;
    tSharedBuffer FindPackFile(const std::string&) const override { return {}; }
    std::shared_ptr<cMapData> LoadRetailPhase(const cCampaign&, const std::string& pName) const override;

    const uint8* Read(size_t pOffset, size_t pBytes) const;
    size_t ReadPointer(size_t pOffset) const;
    static int TerrainIndex(eTileTypes pType);

private:
    tSharedBuffer mRom;
};
