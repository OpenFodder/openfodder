#include "stdafx.hpp"
#include <utility>

#ifndef OPENFODDER_NO_MIXER
#include "Resource_Genesis.hpp"
#include "Sound_Genesis.hpp"

#ifdef OPENFODDER_HAVE_GME
#include "Music_Genesis.hpp"
#include <gme/gme.h>
#endif
#include <numeric>

namespace {

#ifdef OPENFODDER_HAVE_GME
constexpr SDL_AudioSpec GenesisMusicSpec{SDL_AUDIO_S16, 2, 32000};
constexpr size_t SamplesPerSecond = GenesisMusicSpec.freq * GenesisMusicSpec.channels;

std::vector<int16> RenderSequence(const cResources_Genesis& pResources, uint8 pSequence,
                                  unsigned pSeconds, bool pTrim, const std::atomic_bool* pCancel = nullptr) {
    const auto log = RecordGenesisSequence(pResources, pSequence, pSeconds, pCancel);
    Music_Emu* emu = nullptr;
    if (!log || gme_open_data(log->data(), static_cast<long>(log->size()), &emu, GenesisMusicSpec.freq))
        return {};
    const std::unique_ptr<Music_Emu, decltype(&gme_delete)> player(emu, gme_delete);
    if (gme_start_track(emu, 0))
        return {};
    // Keep the measured timing of the hardware writes, including DAC samples.
    gme_ignore_silence(emu, 1);
    std::vector<int16> pcm(pSeconds * SamplesPerSecond);
    constexpr size_t blockSamples = 4096;
    for (size_t offset = 0; offset < pcm.size(); offset += blockSamples) {
        if (pCancel && pCancel->load(std::memory_order_relaxed))
            return {};
        const auto count = static_cast<int>(std::min(blockSamples, pcm.size() - offset));
        if (gme_play(emu, count, pcm.data() + offset))
            return {};
    }
    if (!pTrim)
        return pcm;
    const auto audible = std::find_if(pcm.rbegin(), pcm.rend(), [](int16 pValue) { return std::abs(int(pValue)) > 32; });
    if (audible == pcm.rend())
        return {};
    const size_t used = pcm.size() - (audible - pcm.rbegin());
    pcm.resize(std::min(pcm.size(), (used + GenesisMusicSpec.freq / 8 + 1) & ~size_t{1}));
    return pcm;
}

bool QueueSamples(SDL_AudioStream* pStream, const std::vector<int16>& pSamples, size_t pFirst, size_t pEnd) {
    return pFirst >= pEnd || SDL_PutAudioStreamData(pStream, pSamples.data() + pFirst,
        static_cast<int>((pEnd - pFirst) * sizeof(int16)));
}

#endif

} // namespace

cSound_Genesis::cSound_Genesis(std::shared_ptr<const cResources_Genesis> pResources)
    : mResources(std::move(pResources)) {
    if (!mMixer)
        return;
    constexpr size_t directory = 0x14393f;
    constexpr size_t entryBytes = 12;
    constexpr SDL_AudioSpec spec{SDL_AUDIO_U8, 1, 11025};
    for (size_t i = 0; i < mSamples.size(); ++i) {
        const auto* entry = mResources->Read(directory + i * entryBytes, entryBytes);
        if (!entry)
            continue;
        const auto offset = readLE<uint32>(entry);
        const auto size = readLE<uint16>(entry + 5);
        if (size) {
            if (const auto* data = mResources->Read(directory + offset, size))
                mSamples[i] = MIX_LoadRawAudio(mMixer, data, size, &spec);
        }
    }
}

cSound_Genesis::~cSound_Genesis() {
    Music_Reset();
    Sound_Stop();
    for (auto* sample : mSamples)
        if (sample)
            MIX_DestroyAudio(sample);
    for (auto* effect : mEffects)
        if (effect)
            MIX_DestroyAudio(effect);
}

void cSound_Genesis::Sound_Play(int16 pTileset, int16 pEffect, int16 pVolume, int16) {
    if (!mMixer)
        return;
    // The distance calculation peaks at 40 and the mixer uses a 0–128 gain scale.
    const int16 volume = std::clamp<int>(pVolume, 0, 40) * 128 / 40;
    int sequence = -1;
    int sample = -1;
    switch (pEffect) {
    case 0x0b: case 0x14: sequence = 2; sample = 1; break;
    case 0x0c: case 0x15: sequence = 5; sample = 2; break;
    case 0x0d: case 0x16: sequence = 8; sample = 3; break;
    case 5: case 7: sequence = 0x0b; sample = 4; break;
    case 6: case 8: sequence = 0x0e; sample = 4; break;
    case eSound_Effect_BuildingDoor2:
    case 0x11: // Alternate rifle shot.
    case eSound_Effect_DoorCloseDoor:
    case eSound_Effect_Turret_Fire: sequence = 0; sample = 0; break;
    case eSound_Effect_Grenade: sequence = 0x13; break;
    case eSound_Effect_Missile_Launch:
    case eSound_Effect_Rocket: sequence = 0x12; break;
    case eSound_Effect_Spear: sequence = 0x14; break;
    case eSound_Effect_Vehicle_Sinking: sequence = 0x10; break;
    case 0x1a:
        if (pTileset == eTileTypes_Jungle) { sequence = 0x0f; sample = 5; }
        break;
    case 0x1e: case 0x1f:
        if (pTileset == eTileTypes_Ice) { sequence = 0x15; sample = 10; }
        break;
    case 0x26:
        if (pTileset == eTileTypes_Moors) { sequence = 0x18; sample = 9; }
        break;
    case 2: sequence = 0x11; sample = 6; break;
    case 4: case 0x33: case 0x34: case 0x35: case 0x36: sequence = 0x10; sample = 6; break;
    case 0x38: case 0x39: case 0x3a: case 0x3b: sequence = 0x13; sample = 7; break;
    default: return;
    }

#ifdef OPENFODDER_HAVE_GME
    if (sequence >= 0) {
        auto*& effect = mEffects[sequence];
        if (!effect) {
            const auto pcm = RenderSequence(*mResources, static_cast<uint8>(sequence), 1, true);
            if (!pcm.empty())
                effect = MIX_LoadRawAudio(mMixer, pcm.data(), pcm.size() * sizeof(int16), &GenesisMusicSpec);
        }
        if (effect) {
            Sound_PlayAudio(effect, volume);
            return;
        }
    }
#endif
    if (sample >= 0)
        Sound_PlayAudio(mSamples[sample], volume);
}

void cSound_Genesis::Music_Play(eMusicCue pCue, int16, int16) {
    if (!mMixer || Music_IsPlaying(pCue) || (mPendingCue != eMusicCue::None && mPendingCue == pCue))
        return;
    Music_Reset();
#ifdef OPENFODDER_HAVE_GME
    uint8 sequence;
    unsigned seconds;
    bool loop = false;
    switch (pCue) {
    case eMusicCue::Title: case eMusicCue::About: case eMusicCue::Menu: case eMusicCue::Recruitment:
        sequence = 0x1f; seconds = 52; loop = true; break;
    case eMusicCue::Briefing:
        sequence = 0x1e; seconds = 28; loop = true; break;
    case eMusicCue::MissionComplete: case eMusicCue::PhaseComplete:
        sequence = 0x21; seconds = 7; break;
    case eMusicCue::Retry: sequence = 0x20; seconds = 7; break;
    case eMusicCue::GameOver: sequence = 0x22; seconds = 35; break;
    case eMusicCue::CampaignComplete: sequence = 0x23; seconds = 38; break;
    default: return;
    }
    mMusicStream = SDL_CreateAudioStream(&GenesisMusicSpec, &GenesisMusicSpec);
    if (!mMusicStream)
        return;
    mMusicIndex = sequence - 0x1e;
    mMusicLoop = loop;
    mPendingCue = pCue;
    mVolumes.fill(0x40);

    auto& cached = mMusic[mMusicIndex];
    if (!cached.empty()) {
        QueueSamples(mMusicStream, cached, 0, cached.size());
    } else {
        const auto render = [this, sequence, seconds]() -> std::vector<int16> {
            size_t queued = 0;
            // Decode past each handoff so the partial VGM's end cannot affect queued samples.
            for (unsigned prefix : {1u, 7u}) {
                if (prefix + 1 >= seconds)
                    break;
                const auto pcm = RenderSequence(*mResources, sequence, prefix + 1, false, &mCancelMusic);
                if (pcm.empty() || !QueueSamples(mMusicStream, pcm, queued, prefix * SamplesPerSecond))
                    return {};
                queued = prefix * SamplesPerSecond;
            }
            auto pcm = RenderSequence(*mResources, sequence, seconds, true, &mCancelMusic);
            if (!QueueSamples(mMusicStream, pcm, queued, pcm.size()))
                return {};
            return pcm;
        };
        try {
#ifdef __EMSCRIPTEN__
            cached = render();
#else
            mMusicRender = std::async(std::launch::async, render);
#endif
        } catch (const std::exception& error) {
            g_Debugger->Error(error.what());
        }
    }
    Music_Update();
#endif
}

void cSound_Genesis::Music_Update() {
#ifdef OPENFODDER_HAVE_GME
    if (!mMusicStream)
        return;
    auto& cached = mMusic[mMusicIndex];
    if (mMusicRender.valid() && mMusicRender.wait_for(std::chrono::milliseconds(0)) == std::future_status::ready) {
        try {
            cached = mMusicRender.get();
        } catch (const std::exception& error) {
            g_Debugger->Error(error.what());
        }
    }
    const int queued = SDL_GetAudioStreamQueued(mMusicStream);
    if (mMusicLoop && !cached.empty() && mPlayingCue != eMusicCue::None &&
        queued >= 0 && queued < static_cast<int>(SamplesPerSecond * sizeof(int16) / 4))
        QueueSamples(mMusicStream, cached, 0, cached.size());

    if (mPendingCue != eMusicCue::None && (queued > 0 || !mMusicRender.valid())) {
        const auto cue = std::exchange(mPendingCue, eMusicCue::None);
        if (queued > 0 && Music_PlayStream(cue, mMusicStream))
            Music_ApplyVolume();
    } else if (mPlayingCue != eMusicCue::None && !Music_IsPlaying(mPlayingCue) &&
               SDL_GetAudioStreamQueued(mMusicStream) > 0) {
        if (Music_PlayStream(mPlayingCue, mMusicStream))
            Music_ApplyVolume();
    }
#endif
}

void cSound_Genesis::Music_Reset() {
    mCancelMusic.store(true, std::memory_order_relaxed);
    mMusicRender = {};
    mCancelMusic.store(false, std::memory_order_relaxed);
    mPendingCue = eMusicCue::None;
    Music_Clear();
    SDL_DestroyAudioStream(std::exchange(mMusicStream, nullptr));
}

void cSound_Genesis::Music_Stop() {
    mPendingCue = eMusicCue::None;
    cSound_Mixer::Music_Stop();
}

void cSound_Genesis::Music_SetVolume(int16 pChannel, int16 pVolume) {
    if (mPlayingCue == eMusicCue::None && mPendingCue == eMusicCue::None)
        return;
    const auto volume = std::clamp<int16>(pVolume, 0, 0x40);
    if (pChannel == -1)
        mVolumes.fill(volume);
    else if (pChannel >= 0 && static_cast<size_t>(pChannel) < mVolumes.size())
        mVolumes[pChannel] = volume;
    Music_ApplyVolume();
}

void cSound_Genesis::Music_ApplyVolume() {
    const auto sum = std::accumulate(mVolumes.begin(), mVolumes.end(), 0);
    Music_SetGain(float(sum) / (0x40 * mVolumes.size()));
}

int16 cSound_Genesis::Music_GetVolume(int16 pChannel) {
    if ((mPlayingCue != eMusicCue::None || mPendingCue != eMusicCue::None) &&
        pChannel >= 0 && static_cast<size_t>(pChannel) < mVolumes.size())
        return mVolumes[pChannel];
    return 0;
}
#endif
