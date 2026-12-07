#pragma once

#include <memory>

class cResources_3DO;

class cVideo_3DO {
    struct Playback;
    std::unique_ptr<Playback> mPlayback;

public:
    cVideo_3DO(const cResources_3DO& pResources, SDL_Renderer* pRenderer,
        const char* pFilename, bool pAudio, bool pBilinear);
    ~cVideo_3DO();
    bool Loaded() const { return mPlayback != nullptr; }
    bool Update(uint64 pElapsedMs);
    SDL_Texture* Texture() const;
};
