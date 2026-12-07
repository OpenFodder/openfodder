#pragma once

#include "Platform/Sound_Mixer.hpp"
#include <atomic>

class cResources_SNES;
#ifdef OPENFODDER_HAVE_GME
struct Music_Emu;
#endif

class cSound_SNES : public cSound_Mixer {
    enum Sample {
        Die1, Die2, Die3, Gun, JungleAmbience, Tank,
        Helicopter, Explosion, HeavyExplosion, Grenade, Rocket, IceAmbience, MoorsAmbience, Jeep,
        SampleCount
    };
    const cResources_SNES& mResources;
    std::atomic<bool> mStereo{false};
    std::array<MIX_Audio*, SampleCount> mSamples{};
    MIX_Audio* GetEffect(int16 pTileset, int16 pEffect) const;
    static void SDLCALL MixOutput(void* pContext, MIX_Mixer*, const SDL_AudioSpec* pSpec, float* pPcm, int pSamples);
#ifdef OPENFODDER_HAVE_GME
    MIX_Track* mNativeTrack = nullptr;
    SDL_AudioStream* mNativeStream = nullptr;
    Music_Emu* mNativeMusic = nullptr;
    std::array<int16, 4> mMusicVolume{};

    bool PlayNativeMusic(eMusicCue pCue, int pResumeSample = 0);
    void StopNativeMusic();
    static void SDLCALL FeedMusic(void* pContext, SDL_AudioStream* pStream, int pBytes, int);
#endif

public:
    explicit cSound_SNES(const cResources_SNES& pResources);
    ~cSound_SNES() override;
    void SetStereo(bool pStereo);
    void Sound_Play(int16 pTileset, int16 pEffect, int16 pVolume, int16 pIndex) override;
    void Music_Play(eMusicCue pCue, int16 pSong, int16 pTileset) override;
    void Music_Stop() override;
    void Music_SetVolume(int16 pChannel, int16 pVolume) override;
    int16 Music_GetVolume(int16 pChannel) override;
};
