#include "stdafx.hpp"

#ifndef OPENFODDER_NO_MIXER
#include "Sound_3DO.hpp"
#include "Resource_3DO.hpp"
#include "SDX2_3DO.hpp"
#include <cmath>
#include <numeric>

namespace {

enum Sample {
    Die1, Die2, Die3, Die4, Die5, Die6, Gun, Explode1, Explode2, Grenade,
    Missile, Jeep, Tank, Heli, Water, JungleBird, IceBird, Mud, Seal, Sheep,
};

constexpr const char* SampleFiles[] = {
    "DIE1.raw", "DIE2.raw", "DIE3.raw", "DIE4.raw", "DIE5.raw", "DIE6.raw",
    "GUN.raw", "EXPLODE1.raw", "EXPLODE2.raw", "GRENADE.raw", "MISSILE.raw",
    "JEEP.raw", "TANK.raw", "HELI.raw", "WATER.raw", "JUNBIRD.raw",
    "ICEBIRD.raw", "MUD.raw", "SEAL.raw", "SHEEP.raw"
};

struct MusicFile {
    const char* mName;
    bool mLoop;
};

MusicFile FindMusic(eMusicCue pCue) {
    switch (pCue) {
    case eMusicCue::Title:
    case eMusicCue::About:
    case eMusicCue::Menu: return {"AAWarTune44.aifc", true};
    case eMusicCue::Recruitment: return {"AAHilltune44.aifc", true};
    case eMusicCue::Briefing: return {"AAHelicopterTune22.aifc", true};
    case eMusicCue::MissionComplete: return {"AAMiscomplete44.aifc", false};
    case eMusicCue::PhaseComplete: return {"AAPhaseComplete44.aifc", false};
    case eMusicCue::Retry: return {"AATryAgain44.aifc", false};
    case eMusicCue::GameOver: return {"AAGameOver44.aifc", false};
    default: return {};
    }
}

int ReadAiffSampleRate(const uint8* pField) {
    const auto exponent = readBEWord(pField);
    if (exponent < 16383 || exponent > 16401)
        return 0;
    const double mantissa = std::ldexp(double(readBEDWord(pField + 2)), -31) +
                            std::ldexp(double(readBEDWord(pField + 6)), -63);
    const double rate = std::ldexp(mantissa, exponent - 16383);
    return rate >= 1 && rate <= 192000 ? static_cast<int>(std::lround(rate)) : 0;
}

MIX_Audio* DecodeMusic(MIX_Mixer* pMixer, const std::vector<uint8>& pFile) {
    if (pFile.size() < 12 || std::memcmp(pFile.data(), "FORM", 4) ||
        std::memcmp(pFile.data() + 8, "AIFC", 4))
        return nullptr;
    const size_t formSize = readBEDWord(pFile.data() + 4);
    if (formSize < 4 || formSize > pFile.size() - 8)
        return nullptr;

    SDL_AudioSpec spec{SDL_AUDIO_S16, 0, 0};
    size_t frames = 0;
    const uint8* samples = nullptr;
    size_t available = 0;
    const size_t end = formSize + 8;
    for (size_t offset = 12; end - offset >= 8;) {
        const auto* chunk = pFile.data() + offset;
        const size_t size = readBEDWord(chunk + 4);
        const auto* data = chunk + 8;
        offset += 8;
        if (size > end - offset || (size & 1) > end - offset - size)
            return nullptr;
        if (std::memcmp(chunk, "COMM", 4) == 0) {
            if (size < 22 || std::memcmp(data + 18, "SDX2", 4) || readBEWord(data + 6) != 16)
                return nullptr;
            spec.channels = readBEWord(data);
            spec.freq = ReadAiffSampleRate(data + 8);
            frames = readBEDWord(data + 2);
        } else if (std::memcmp(chunk, "SSND", 4) == 0) {
            if (size < 8)
                return nullptr;
            const size_t padding = readBEDWord(data);
            if (padding > size - 8)
                return nullptr;
            samples = data + 8 + padding;
            available = size - 8 - padding;
        }
        offset += size + (size & 1);
    }

    if (!samples || !spec.freq || spec.channels < 1 || spec.channels > 2 || !frames ||
        frames > available / spec.channels)
        return nullptr;
    std::vector<int16> pcm(frames * spec.channels);
    std::array<int, 2> predictors{};
    auto* output = pcm.data();
    for (size_t frame = 0; frame < frames; ++frame)
        for (int channel = 0; channel < spec.channels; ++channel)
            *output++ = DecodeThreeDOSDX2(*samples++, predictors[channel]);
    return MIX_LoadRawAudio(pMixer, pcm.data(), pcm.size() * sizeof(int16), &spec);
}

int FindSample(int16 pTileset, int16 pEffect) {
    switch (pEffect) {
    case 0x0B: return Die1;
    case 0x0C: return Die2;
    case 0x0D: return Die3;
    case 0x14: return Die4;
    case 0x15: return Die5;
    case 0x16: return Die6;
    case 5: case 7: return Explode1;
    case 6: case 8: return Explode2;
    case eSound_Effect_BuildingDoor2: case eSound_Effect_Turret_Fire: return Gun;
    case eSound_Effect_Grenade: return Grenade;
    case eSound_Effect_Missile_Launch: case eSound_Effect_Rocket: return Missile;
    case eSound_Effect_Vehicle_Sinking: return Water;
    case 0x1A:
        if (pTileset == eTileTypes_Jungle) return JungleBird;
        return -1;
    case 0x1E: return pTileset == eTileTypes_Ice || pTileset == eTileTypes_AFX ? Seal : -1;
    case 0x1F: return pTileset == eTileTypes_Ice || pTileset == eTileTypes_AFX ? IceBird : -1;
    case 0x23: case 0x24: case 0x25: return pTileset == eTileTypes_Moors ? Mud : -1;
    case 0x26: return pTileset == eTileTypes_Moors ? Sheep : -1;
    case 2: return Tank;
    case 4: case 0x33: case 0x34: case 0x35: case 0x36: return Heli;
    case 0x38: case 0x39: case 0x3A: case 0x3B: return Jeep;
    default: return -1;
    }
}

} // namespace

cSound_3DO::cSound_3DO(const cResources_3DO& pResources) : mResources(pResources) {
    static_assert(std::size(SampleFiles) == std::tuple_size<decltype(mSamples)>::value);
    if (!mMixer)
        return;

    // LaunchMe sets the varmono8 DSP rate to 11025. Its nominal rate
    // is 0x8000 at a 44.1 kHz output rate.
    constexpr SDL_AudioSpec spec{SDL_AUDIO_S8, 1, (11025 * 44100 + 0x4000) / 0x8000};
    for (size_t i = 0; i < mSamples.size(); ++i) {
        const auto sample = pResources.fileGet(SampleFiles[i]);
        if (!sample->empty())
            mSamples[i] = MIX_LoadRawAudio(mMixer, sample->data(), sample->size(), &spec);
    }
}

cSound_3DO::~cSound_3DO() {
    for (auto* sample : mSamples)
        if (sample)
            MIX_DestroyAudio(sample);
}

void cSound_3DO::Sound_Play(int16 pTileset, int16 pEffect, int16 pVolume, int16) {
    const auto sample = FindSample(pTileset, pEffect);
    if (sample >= 0)
        Sound_PlayAudio(mSamples[sample], pVolume);
}

void cSound_3DO::Music_Play(eMusicCue pCue, int16, int16) {
    if (mNativePlaying && Music_IsPlaying(pCue))
        return;
    const auto track = FindMusic(pCue);
    if (mMixer && track.mName &&
        Music_PlayAudio(pCue, DecodeMusic(mMixer, *mResources.fileGet(track.mName)), track.mLoop)) {
        mNativePlaying = true;
        mMusicVolume.fill(0x40);
        return;
    }
    Music_Clear();
    mNativePlaying = false;
}

void cSound_3DO::Music_Stop() {
    cSound_Mixer::Music_Stop();
    mNativePlaying = false;
}

void cSound_3DO::Music_SetVolume(int16 pChannel, int16 pVolume) {
    if (!mNativePlaying)
        return;
    const auto volume = std::clamp<int16>(pVolume, 0, 0x40);
    if (pChannel == -1)
        mMusicVolume.fill(volume);
    else if (pChannel >= 0 && static_cast<size_t>(pChannel) < mMusicVolume.size())
        mMusicVolume[pChannel] = volume;
    const auto sum = std::accumulate(mMusicVolume.begin(), mMusicVolume.end(), 0);
    Music_SetGain(float(sum) / (0x40 * mMusicVolume.size()));
}

int16 cSound_3DO::Music_GetVolume(int16 pChannel) {
    if (mNativePlaying && pChannel >= 0 && static_cast<size_t>(pChannel) < mMusicVolume.size())
        return mMusicVolume[pChannel];
    return 0;
}
#endif
