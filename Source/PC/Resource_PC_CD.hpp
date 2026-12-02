#pragma once

class cResource_PC_CD : public cResources {
public:
    cResource_PC_CD(const std::string& pDataFile);

    tSharedBuffer fileGet(std::string pFilename) override;
    tSharedBuffer FindPackFile(const std::string& pFilename) const;

    std::vector<cResource_File>* filesGet() { return &mFiles; }
    void ExtractFiles();

private:
    bool LoadDirectory();

    tSharedBuffer mData;
    std::vector<cResource_File> mFiles;
};
