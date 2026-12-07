#include "stdafx.hpp"

#ifndef OPENFODDER_NO_MIXER
namespace {

constexpr float MusicGain = 0x70 / 128.0f;

} // namespace

cSound_Mixer::cSound_Mixer() {
    if (!MIX_Init())
        return;

    SDL_AudioSpec spec;
    spec.freq = 22050;
    spec.format = SDL_AUDIO_U8;
    spec.channels = 2;
    mMixer = MIX_CreateMixerDevice(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK, &spec);
    if (!mMixer)
        MIX_Quit();
}

cSound_Mixer::~cSound_Mixer() {
    if (!mMixer)
        return;

    Sound_Stop();
    if (mMusicTrack)
        MIX_DestroyTrack(mMusicTrack);
    MIX_DestroyMixer(mMixer);
    MIX_Quit();
}

void cSound_Mixer::Sound_PlayAudio(MIX_Audio* pAudio, int16 pVolume) {
    if (!mMixer || !pAudio)
        return;

    const auto finished = std::remove_if(mEffectTracks.begin(), mEffectTracks.end(), [](MIX_Track* track) {
        if (MIX_TrackPlaying(track))
            return false;
        MIX_DestroyTrack(track);
        return true;
    });
    mEffectTracks.erase(finished, mEffectTracks.end());

    auto* track = MIX_CreateTrack(mMixer);
    if (!track)
        return;
    MIX_SetTrackGain(track, std::clamp(pVolume / 128.0f, 0.0f, 1.0f));
    if (!MIX_SetTrackAudio(track, pAudio) || !MIX_PlayTrack(track, 0)) {
        MIX_DestroyTrack(track);
        return;
    }
    mEffectTracks.push_back(track);
}

void cSound_Mixer::Sound_Stop() {
    for (auto* track : mEffectTracks)
        MIX_DestroyTrack(track);
    mEffectTracks.clear();
}

bool cSound_Mixer::Music_IsPlaying(eMusicCue pCue) const {
    return pCue == mPlayingCue && mMusicTrack && MIX_TrackPlaying(mMusicTrack);
}

bool cSound_Mixer::Music_PlayAudio(eMusicCue pCue, MIX_Audio* pAudio, bool pLoop) {
    // SDL_mixer retains its own reference after assignment.
    const std::unique_ptr<MIX_Audio, decltype(&MIX_DestroyAudio)> audio(pAudio, MIX_DestroyAudio);
    return Music_PlayCachedAudio(pCue, audio.get(), pLoop);
}

bool cSound_Mixer::Music_PlayCachedAudio(eMusicCue pCue, MIX_Audio* pAudio, bool pLoop) {
    if (!mMixer || !pAudio)
        return false;

    Music_Clear();
    if (!mMusicTrack)
        mMusicTrack = MIX_CreateTrack(mMixer);
    if (!mMusicTrack || !MIX_SetTrackAudio(mMusicTrack, pAudio))
        return false;

    const SDL_PropertiesID options = pLoop ? SDL_CreateProperties() : 0;
    if (options)
        SDL_SetNumberProperty(options, MIX_PROP_PLAY_LOOPS_NUMBER, -1);
    MIX_SetTrackGain(mMusicTrack, MusicGain);
    const bool playing = MIX_PlayTrack(mMusicTrack, options);
    if (options)
        SDL_DestroyProperties(options);
    if (playing)
        mPlayingCue = pCue;
    else
        Music_Clear();
    return playing;
}

bool cSound_Mixer::Music_PlayBuffer(eMusicCue pCue, const tSharedBuffer& pBuffer, bool pLoop) {
    if (!mMixer || !pBuffer || pBuffer->empty())
        return false;
    auto* io = SDL_IOFromConstMem(pBuffer->data(), pBuffer->size());
    return io && Music_PlayAudio(pCue, MIX_LoadAudio_IO(mMixer, io, true, true), pLoop);
}

bool cSound_Mixer::Music_PlayStream(eMusicCue pCue, SDL_AudioStream* pStream) {
    Music_Clear();
    if (!mMusicTrack)
        mMusicTrack = MIX_CreateTrack(mMixer);
    if (!mMusicTrack || !MIX_SetTrackAudioStream(mMusicTrack, pStream))
        return false;
    MIX_SetTrackGain(mMusicTrack, MusicGain);
    if (!MIX_PlayTrack(mMusicTrack, 0)) {
        Music_Clear();
        return false;
    }
    mPlayingCue = pCue;
    return true;
}

void cSound_Mixer::Music_SetGain(float pGain) {
    if (mMusicTrack)
        MIX_SetTrackGain(mMusicTrack, MusicGain * pGain);
}

void cSound_Mixer::Music_Clear() {
    mPlayingCue = eMusicCue::None;
    if (mMusicTrack) {
        MIX_StopTrack(mMusicTrack, 0);
        MIX_SetTrackAudio(mMusicTrack, nullptr);
    }
}

void cSound_Mixer::Music_Stop() {
    mPlayingCue = eMusicCue::None;
    if (mMusicTrack)
        MIX_StopTrack(mMusicTrack, MIX_TrackMSToFrames(mMusicTrack, 500));
}

#endif
