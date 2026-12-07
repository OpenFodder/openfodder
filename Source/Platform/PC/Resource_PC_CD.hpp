#pragma once

class cResource_PC_CD : public cResources {
public:
    cResource_PC_CD(const sGameVersion& pVersion, const std::string& pDataFile);

    tSharedBuffer fileGet(const std::string& pFilename) const override;
    tSharedBuffer FindPackFile(const std::string& pFilename) const override;

private:
    bool LoadDirectory();

    tSharedBuffer mData;
    std::vector<cResource_File> mFiles;
};
