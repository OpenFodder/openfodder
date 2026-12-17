#pragma once

#include "Resources.hpp"

class cMapData;
class sFodderParameters;
struct sGameVersion;

class cResources_3DO : public cResources {
    std::string mDirectory;
    std::string FilePath(const std::string& pFilename) const;

public:
    explicit cResources_3DO(const sGameVersion& pRelease) : cResources(pRelease) {}
    bool Locate(const sFodderParameters& pParams);
    tSharedBuffer fileGet(const std::string& pFilename) const override;
    tSharedBuffer FindPackFile(const std::string& pFilename) const override;
    std::shared_ptr<cMapData> LoadRetailPhase(const cCampaign&, const std::string& pBasename) const override;
};
