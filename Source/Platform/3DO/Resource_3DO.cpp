#include "stdafx.hpp"
#include "Resource_3DO.hpp"
#include "FileSystem.hpp"
#include "MapTileDrawing.hpp"
#include "Setup/MountedImage.hpp"

std::string cResources_3DO::FilePath(const std::string& pFilename) const {
    if (Setup::VirtualPathIs(mDirectory))
        return g_ResourceMan->GetFilePath(&Version(), pFilename);
    return mDirectory + "/" + pFilename;
}

bool cResources_3DO::Locate(const sFodderParameters& pParams) {
    const auto& release = Version();
    const auto locate = [&](const std::string& directory) {
        if (!Setup::VirtualPathIs(directory) && !g_ResourceMan->DirExists(directory))
            return false;
        mDirectory = directory;
        return std::all_of(release.mFiles.begin(), release.mFiles.end(), [&](const sFile& file) {
            return !file.mReleaseFingerprint || file.MatchesChecksum(g_ResourceMan->FileMD5(FilePath(file.mName)));
        });
    };
    if (!pParams.mThreeDOData.empty()) {
        if (locate(FileSystem::Resolve(pParams.mThreeDOData).u8string())) return true;
    } else {
        if (locate(g_ResourceMan->FindVersionPath(&release))) return true;
        for (const auto& path : g_ResourceMan->getValidPaths()) {
            if (locate(path + g_ResourceMan->PathGenerate(release.mDataPath, eData))) return true;
        }
    }

    mDirectory.clear();
    if (!pParams.mThreeDOData.empty() || pParams.mDefaultPlatform == ePlatform::ThreeDO)
        g_Debugger->Error("Cannon Fodder 3DO data incomplete or unsupported. Use Data/3DO or --3do-data PATH.");
    return false;
}

tSharedBuffer cResources_3DO::fileGet(const std::string& pFilename) const {
    if (mDirectory.empty())
        return std::make_shared<std::vector<uint8>>();
    const auto file = std::find_if(Version().mFiles.begin(), Version().mFiles.end(), [&](const sFile& entry) {
        return FileSystem::Equal(pFilename, entry.mName);
    });
    if (file == Version().mFiles.end())
        return std::make_shared<std::vector<uint8>>();

    auto data = g_ResourceMan->FileRead(FilePath(file->mName));
    if (!file->MatchesChecksum(cResourceMan::BufferMD5(data->data(), static_cast<uint32>(data->size()))))
        data->clear();
    return data;
}

tSharedBuffer cResources_3DO::FindPackFile(const std::string& pFilename) const {
    auto file = fileGet(pFilename);
    return file->empty() ? nullptr : file;
}

std::shared_ptr<cMapData> cResources_3DO::LoadRetailPhase(const cCampaign&, const std::string& pBasename) const {
    auto map = fileGet(pBasename + ".map");
    auto sprites = fileGet(pBasename + ".spt");
    constexpr size_t spriteBytes = 10;
    constexpr size_t header = MapTileDrawing::MapHeaderBytes;
    if (map->size() < header || map->size() % 2 != 0 || sprites->empty() || sprites->size() % spriteBytes != 0)
        return {};

    const auto cells = size_t(readBEWord(map->data() + 0x54)) * readBEWord(map->data() + 0x56);
    if (!cells || cells > (map->size() - header) / MapTileDrawing::TileEntryBytes)
        return {};

    for (const size_t offset : {0u, 16u}) {
        auto* filename = map->data() + offset;
        // Some disc maps spell the tileset suffix "/blk".
        if (std::memcmp(filename + 7, "/blk", 4) == 0)
            filename[7] = '.';
    }

    return std::make_shared<cOriginalMap>(std::move(map), std::move(sprites), false);
}
