#pragma once

#include "Platform/Sound_Mixer.hpp"

class cResources_3DO;

class cSound_3DO : public cSound_Mixer {
    const cResources_3DO& mResources;
    std::array<MIX_Audio*, 20> mSamples{};
    bool mNativePlaying = false;
    std::array<int16, 4> mMusicVolume{};

public:
    explicit cSound_3DO(const cResources_3DO& pResources);
    ~cSound_3DO() override;

    void Sound_Play(int16 pTileset, int16 pEffect, int16 pVolume, int16 pIndex) override;
    void Music_Play(eMusicCue pCue, int16 pSong, int16 pTileset) override;
    void Music_Stop() override;
    void Music_SetVolume(int16 pChannel, int16 pVolume) override;
    int16 Music_GetVolume(int16 pChannel) override;
};
