#include "stdafx.hpp"
#include <utility>

#ifndef OPENFODDER_NO_MIXER
#include "Music_SNES.hpp"
#include "Resource_SNES.hpp"
#include "Sound_SNES.hpp"
#ifdef OPENFODDER_HAVE_GME
#include <gme/gme.h>
#include <numeric>
#endif

namespace {

struct SampleInfo {
    size_t record;
    int dspPitch;
};

constexpr SampleInfo Samples[] = {
    { 0x122fe0, 0x04ae }, { 0x1235b6, 0x04ae }, { 0x123d0e, 0x04ae },
    { 0x1243c4, 0x0703 }, { 0x129a04, 0x042b }, { 0x12a316, 0x0257 },
};

#ifdef OPENFODDER_HAVE_GME
constexpr int SpcSampleRate = 32000;

MIX_Audio* RenderEffect(MIX_Mixer* pMixer, const tSharedBuffer& pData, int pMilliseconds) {
    if (!pData)
        return nullptr;
    Music_Emu* emu = nullptr;
    if (gme_open_data(pData->data(), static_cast<long>(pData->size()), &emu, SpcSampleRate))
        return nullptr;
    const std::unique_ptr<Music_Emu, decltype(&gme_delete)> player(emu, gme_delete);
    std::vector<int16> pcm(pMilliseconds * SpcSampleRate / 1000 * 2);
    if (gme_start_track(emu, 0) || gme_play(emu, static_cast<int>(pcm.size()), pcm.data()))
        return nullptr;

    // Keep a short tail after the final audible frame. Motor sounds can sustain
    // indefinitely in the driver, so fade out at the end of their playback window.
    const auto last = std::find_if(pcm.rbegin(), pcm.rend(), [](int16 pSample) {
        return std::abs(static_cast<int>(pSample)) > 8;
    });
    if (last == pcm.rend())
        return nullptr;
    const auto activeFrames = (pcm.size() - static_cast<size_t>(last - pcm.rbegin()) + 1) / 2;
    constexpr size_t fadeFrames = SpcSampleRate / 100;
    pcm.resize(std::min(pcm.size() / 2, activeFrames + fadeFrames) * 2);
    for (size_t i = 0; i < fadeFrames; ++i) {
        const auto end = pcm.size() - i * 2;
        pcm[end - 2] = static_cast<int>(pcm[end - 2]) * static_cast<int>(i) / static_cast<int>(fadeFrames);
        pcm[end - 1] = static_cast<int>(pcm[end - 1]) * static_cast<int>(i) / static_cast<int>(fadeFrames);
    }
    const SDL_AudioSpec spec{SDL_AUDIO_S16, 2, SpcSampleRate};
    return MIX_LoadRawAudio(pMixer, pcm.data(), pcm.size() * sizeof(int16), &spec);
}

MIX_Audio* RenderCartridgeEffect(MIX_Mixer* pMixer, const cResources_SNES& pResources, int pEntry,
                                int pMilliseconds) {
    constexpr size_t effectTable = 0xce6e;
    const auto* entry = pResources.Read(effectTable + pEntry * 8, 8);
    if (!entry)
        return nullptr;
    const uint8 note = (entry[2] + entry[4]) / 2;
    return RenderEffect(pMixer, LoadSNESEffect(pResources, entry[0], note, entry[6]), pMilliseconds);
}
#endif

std::vector<int16> DecodeBRR(const cResources_SNES& pResources, size_t pRecord) {
    const auto* header = pResources.Read(pRecord, 8);
    if (!header || header[0] != 0)
        return {};
    // The APU upload record counts the four sample metadata bytes and the BRR data.
    const auto recordSize = readLE<uint16>(header + 2);
    if (recordSize < 13)
        return {};
    const size_t size = recordSize - 4;
    const auto* brr = pResources.Read(pRecord + 8, size);
    if (!brr)
        return {};

    std::vector<int16> pcm;
    pcm.reserve(size / 9 * 16);
    int previous = 0;
    int older = 0;
    for (size_t offset = 0; offset + 9 <= size; offset += 9) {
        const auto* block = brr + offset;
        const auto shift = block[0] >> 4;
        const auto filter = (block[0] >> 2) & 3;
        for (size_t i = 0; i < 16; ++i) {
            const int nibble = (block[1 + i / 2] >> (i % 2 ? 0 : 4)) & 15;
            const int signedNibble = nibble - (nibble >= 8 ? 16 : 0);
            int sample = shift <= 12 ? (signedNibble * (1 << shift)) >> 1 : (signedNibble < 0 ? -2048 : 0);
            switch (filter) {
            case 1: sample += previous + ((-previous) >> 4); break;
            case 2: sample += previous * 2 + ((-3 * previous) >> 5) - older + (older >> 4); break;
            case 3: sample += previous * 2 + ((-13 * previous) >> 6) - older + ((3 * older) >> 4); break;
            }
            const auto clipped = std::clamp(sample, -32768, 32767);
            // The decoder wraps the filtered value to a signed 15-bit sample.
            const auto wrapped = static_cast<int>((clipped + 16384) & 32767) - 16384;
            older = previous;
            previous = wrapped;
            pcm.push_back(static_cast<int16>(wrapped * 2));
        }
        if (block[0] & 1)
            return pcm;
    }
    return {};
}

} // namespace

cSound_SNES::cSound_SNES(const cResources_SNES& pResources)
    : mResources(pResources), mStereo(pResources.Controls().mStereo) {
    static_assert(std::size(Samples) == Helicopter);
    if (!mMixer)
        return;
    MIX_SetPostMixCallback(mMixer, MixOutput, this);
    for (size_t i = 0; i < std::size(Samples); ++i) {
        const auto& sample = Samples[i];
        const auto pcm = DecodeBRR(pResources, sample.record);
        if (!pcm.empty()) {
            const SDL_AudioSpec spec{ SDL_AUDIO_S16, 1, (sample.dspPitch * 32000 + 2048) / 4096 };
            mSamples[i] = MIX_LoadRawAudio(mMixer, pcm.data(), pcm.size() * sizeof(int16), &spec);
        }
    }
#ifdef OPENFODDER_HAVE_GME
    mSamples[Helicopter] = RenderCartridgeEffect(mMixer, pResources, 2, 500);
    mSamples[Explosion] = RenderCartridgeEffect(mMixer, pResources, 3, 2000);
    mSamples[HeavyExplosion] = RenderCartridgeEffect(mMixer, pResources, 9, 2000);
    mSamples[Grenade] = RenderCartridgeEffect(mMixer, pResources, 6, 1200);
    mSamples[Rocket] = RenderCartridgeEffect(mMixer, pResources, 7, 1200);
    mSamples[IceAmbience] = RenderCartridgeEffect(mMixer, pResources, 16, 1200);
    mSamples[MoorsAmbience] = RenderCartridgeEffect(mMixer, pResources, 17, 1200);
    // Vehicle engines use the dedicated voice selected outside the effect table.
    mSamples[Jeep] = RenderEffect(mMixer, LoadSNESEffect(pResources, 0x5b, 0x32, 8), 350);
#endif
}

cSound_SNES::~cSound_SNES() {
#ifdef OPENFODDER_HAVE_GME
    StopNativeMusic();
#endif
    if (mMixer)
        MIX_SetPostMixCallback(mMixer, nullptr, nullptr);
    for (auto* sample : mSamples)
        if (sample)
            MIX_DestroyAudio(sample);
}

#ifdef OPENFODDER_HAVE_GME
void SDLCALL cSound_SNES::FeedMusic(void* pContext, SDL_AudioStream* pStream, int pBytes, int) {
    auto* music = static_cast<Music_Emu*>(pContext);
    std::array<int16, 1024> pcm{};
    constexpr int frameBytes = 2 * sizeof(int16);
    while (pBytes > 0) {
        const int frames = std::min((pBytes + frameBytes - 1) / frameBytes, static_cast<int>(pcm.size() / 2));
        if (gme_play(music, frames * 2, pcm.data()) != nullptr ||
            !SDL_PutAudioStreamData(pStream, pcm.data(), frames * frameBytes))
            return;
        pBytes -= frames * frameBytes;
    }
}

bool cSound_SNES::PlayNativeMusic(eMusicCue pCue, int pResumeSample) {
    if (!mMixer)
        return false;
    if (mNativeTrack && mPlayingCue == pCue && MIX_TrackPlaying(mNativeTrack))
        return true;
    StopNativeMusic();
    const auto data = LoadSNESMusic(mResources, pCue, mStereo.load(std::memory_order_relaxed));
    if (!data)
        return false;

    if (gme_open_data(data->data(), static_cast<long>(data->size()), &mNativeMusic, SpcSampleRate) != nullptr)
        return false;
    gme_set_autoload_playback_limit(mNativeMusic, 0);
    const SDL_AudioSpec spec{SDL_AUDIO_S16, 2, SpcSampleRate};
    mNativeStream = SDL_CreateAudioStream(&spec, &spec);
    mNativeTrack = MIX_CreateTrack(mMixer);
    if (!mNativeStream || !mNativeTrack ||
        gme_start_track(mNativeMusic, 0) != nullptr ||
        (pResumeSample > 0 && gme_seek_samples(mNativeMusic, pResumeSample) != nullptr) ||
        !SDL_SetAudioStreamGetCallback(mNativeStream, FeedMusic, mNativeMusic) ||
        !MIX_SetTrackAudioStream(mNativeTrack, mNativeStream) ||
        !MIX_SetTrackGain(mNativeTrack, 0x70 / 128.0f) ||
        !MIX_PlayTrack(mNativeTrack, 0)) {
        StopNativeMusic();
        return false;
    }
    mMusicVolume.fill(0x40);
    mPlayingCue = pCue;
    return true;
}

void cSound_SNES::StopNativeMusic() {
    // Destroying the track waits for an in-flight mixer callback before
    // releasing its stream and its SPC player.
    if (mNativeTrack)
        MIX_DestroyTrack(std::exchange(mNativeTrack, nullptr));
    if (mNativeStream)
        SDL_DestroyAudioStream(std::exchange(mNativeStream, nullptr));
    if (mNativeMusic)
        gme_delete(std::exchange(mNativeMusic, nullptr));
    mPlayingCue = eMusicCue::None;
}
#endif

void cSound_SNES::SetStereo(bool pStereo) {
    if (mStereo.exchange(pStereo, std::memory_order_relaxed) == pStereo)
        return;
#ifdef OPENFODDER_HAVE_GME
    if (mNativeTrack && MIX_TrackPlaying(mNativeTrack) && SDL_LockAudioStream(mNativeStream)) {
        const auto cue = mPlayingCue;
        const auto sample = gme_tell_samples(mNativeMusic);
        SDL_UnlockAudioStream(mNativeStream);
        StopNativeMusic();
        PlayNativeMusic(cue, sample);
    }
#endif
}

void SDLCALL cSound_SNES::MixOutput(void* pContext, MIX_Mixer*, const SDL_AudioSpec* pSpec,
                                   float* pPcm, int pSamples) {
    const auto& sound = *static_cast<cSound_SNES*>(pContext);
    if (sound.mStereo.load(std::memory_order_relaxed) || pSpec->channels != 2)
        return;
    for (int i = 0; i + 1 < pSamples; i += 2) {
        const auto mono = (pPcm[i] + pPcm[i + 1]) * 0.5f;
        pPcm[i] = pPcm[i + 1] = mono;
    }
}

void cSound_SNES::Sound_Play(int16 pTileset, int16 pEffect, int16 pVolume, int16) {
    Sound_PlayAudio(GetEffect(pTileset, pEffect), pVolume);
}

void cSound_SNES::Music_Play(eMusicCue pCue, int16, int16) {
#ifdef OPENFODDER_HAVE_GME
    PlayNativeMusic(pCue);
#endif
}

void cSound_SNES::Music_Stop() {
#ifdef OPENFODDER_HAVE_GME
    StopNativeMusic();
#endif
}

void cSound_SNES::Music_SetVolume(int16 pChannel, int16 pVolume) {
#ifdef OPENFODDER_HAVE_GME
    if (mNativeTrack) {
        const auto volume = std::clamp<int16>(pVolume, 0, 0x40);
        if (pChannel == -1)
            mMusicVolume.fill(volume);
        else if (pChannel >= 0 && static_cast<size_t>(pChannel) < mMusicVolume.size())
            mMusicVolume[pChannel] = volume;
        const auto sum = std::accumulate(mMusicVolume.begin(), mMusicVolume.end(), 0);
        MIX_SetTrackGain(mNativeTrack, (0x70 / 128.0f) * sum / (0x40 * mMusicVolume.size()));
        return;
    }
#endif
}

int16 cSound_SNES::Music_GetVolume(int16 pChannel) {
#ifdef OPENFODDER_HAVE_GME
    if (mNativeTrack && pChannel >= 0 && static_cast<size_t>(pChannel) < mMusicVolume.size())
        return mMusicVolume[pChannel];
#endif
    return 0;
}

MIX_Audio* cSound_SNES::GetEffect(int16 pTileset, int16 pEffect) const {
    switch (pEffect) {
    case 0x0b: return mSamples[Die1];
    case 0x0c: return mSamples[Die2];
    case 0x0d: return mSamples[Die3];
    case 0x14: return mSamples[Die1];
    case 0x15: return mSamples[Die2];
    case 0x16: return mSamples[Die3];
    case 5: case 7: return mSamples[Explosion];
    case 6: case 8: return mSamples[HeavyExplosion];
    case eSound_Effect_BuildingDoor2:
    case eSound_Effect_Turret_Fire: return mSamples[Gun];
    case eSound_Effect_Grenade: return mSamples[Grenade];
    case eSound_Effect_Missile_Launch:
    case eSound_Effect_Rocket:
    case eSound_Effect_Vehicle_Sinking: return mSamples[Rocket];
    case 0x1a: return pTileset == eTileTypes_Jungle ? mSamples[JungleAmbience] : nullptr;
    case 0x1e: case 0x1f:
        return pTileset == eTileTypes_Ice || pTileset == eTileTypes_AFX ? mSamples[IceAmbience] : nullptr;
    case 0x23: case 0x24: case 0x25: case 0x26:
        return pTileset == eTileTypes_Moors ? mSamples[MoorsAmbience] : nullptr;
    case 2: return mSamples[Tank];
    case 4: case 0x33: case 0x34: case 0x35: case 0x36: return mSamples[Helicopter];
    case 0x38: case 0x39: case 0x3a: case 0x3b: return mSamples[Jeep];
    default: return nullptr;
    }
}
#endif
