#pragma once

class cSound_Mixer : public cSound {
    MIX_Track* mMusicTrack = nullptr;
    std::vector<MIX_Track*> mEffectTracks;

protected:
    MIX_Mixer* mMixer = nullptr;

    cSound_Mixer();
    bool Music_IsPlaying(eMusicCue pCue) const;
    bool Music_PlayAudio(eMusicCue pCue, MIX_Audio* pAudio, bool pLoop = true);
    bool Music_PlayCachedAudio(eMusicCue pCue, MIX_Audio* pAudio, bool pLoop);
    bool Music_PlayStream(eMusicCue pCue, SDL_AudioStream* pStream);
    bool Music_PlayBuffer(eMusicCue pCue, const tSharedBuffer& pBuffer, bool pLoop = true);
    void Music_SetGain(float pGain);
    void Music_Clear();
    void Sound_PlayAudio(MIX_Audio* pAudio, int16 pVolume);

public:
    ~cSound_Mixer() override;
    void Music_Stop() override;
    void Sound_Stop() override;
};
