#pragma once

#include <atomic>
#include <future>

#include "Platform/Sound_Mixer.hpp"

class cResources_Genesis;

class cSound_Genesis : public cSound_Mixer {
public:
    explicit cSound_Genesis(std::shared_ptr<const cResources_Genesis> pResources);
    ~cSound_Genesis() override;

    void Sound_Play(int16 pTileset, int16 pEffect, int16 pVolume, int16 pIndex) override;
    void Music_Play(eMusicCue pCue, int16 pSong, int16 pTileset) override;
    void Music_Stop() override;
    void Music_Update() override;
    void Music_SetVolume(int16 pChannel, int16 pVolume) override;
    int16 Music_GetVolume(int16 pChannel) override;

private:
    void Music_PlayTheme(eMusicCue pCue);
    void Music_ApplyVolume();

    std::shared_ptr<const cResources_Genesis> mResources;
    std::array<MIX_Audio*, 13> mSamples{};
    std::array<MIX_Audio*, 25> mEffects{};
    std::array<MIX_Audio*, 6> mMusic{};
    std::array<int16, 4> mVolumes{};
    eMusicCue mPendingTheme = eMusicCue::None;
    std::atomic_bool mCancelTheme{false};
    std::future<std::shared_ptr<MIX_Audio>> mThemeRender;
    std::shared_ptr<MIX_Audio> mTheme;
};
