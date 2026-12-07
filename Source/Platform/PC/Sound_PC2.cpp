/*
 *  Open Fodder
 *  ---------------
 *
 *  Copyright (C) 2008-2026 Open Fodder
 *
 *  This program is free software; you can redistribute it and/or modify
 *  it under the terms of the GNU General Public License as published by
 *  the Free Software Foundation; either version 3 of the License, or
 *  (at your option) any later version.
 *
 *  This program is distributed in the hope that it will be useful,
 *  but WITHOUT ANY WARRANTY; without even the implied warranty of
 *  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 *  GNU General Public License for more details.
 *
 *  You should have received a copy of the GNU General Public License along
 *  with this program; if not, write to the Free Software Foundation, Inc.,
 *  51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
 *
 */

#include "stdafx.hpp"
#include "Setup/MountedImage.hpp"

namespace {

// The DOS sound routine configures every effect channel at this rate.
constexpr int EffectSampleRate = 8363;

constexpr const char* SampleFiles[] = {
    "BIRD.SMP",
    "DIE1.SMP",
    "DIE2.SMP",
    "DIE3.SMP",
    "DUCK.SMP",
    "ENGINE.SMP",
    "EXPLOSN.SMP",
    "GRENADE.SMP",
    "GUN.SMP",
    "HELI.SMP",
    "MGUN.SMP",
    "MISSILE.SMP",
    "SHEEP.SMP",
    "ROOK.SMP",
};

constexpr int16 SampleForEffect[] = {
    -1, -1, -1, -1, -1,  6,  6,  6,
    -1, -1, -1,  1,  2,  3, -1,  7,
     8,  8, -1, -1,  1,  2,  3, -1,
    -1, -1, -1, -1, -1, -1, -1, -1,
    -1, -1, -1, -1, -1, -1, -1, -1,
    -1, -1, -1, -1, 10, 11, 11, -1,
    -1, -1, -1, -1, -1, -1, -1, -1,
    -1, -1, -1, -1, -1, -1, -1, -1,
    -1,
};

const char* MusicFile(eMusicCue cue) {
    switch (cue) {
    case eMusicCue::Recruitment:
    case eMusicCue::Menu:
        return "MENU.AMF";
    case eMusicCue::MissionComplete:
        return "WINZONE.AMF";
    case eMusicCue::PhaseComplete:
    case eMusicCue::CampaignComplete:
        return "WINLEVEL.AMF";
    case eMusicCue::Briefing:
        return "HELIANIM.AMF";
    case eMusicCue::Retry:
    case eMusicCue::GameOver:
        return "GAMEOVER.AMF";
    case eMusicCue::Title:
    case eMusicCue::About:
        return "TITLE.AMF";
    default:
        return nullptr;
    }
}

} // namespace

cSound_PC2::cSound_PC2() : mSoundEffects(std::size(SampleFiles), nullptr) {
    if (!mMixer)
        return;

    SDL_AudioSpec spec;
    spec.format = SDL_AUDIO_U8;
    spec.channels = 1;
    spec.freq = EffectSampleRate;
    const auto* version = g_Fodder->mVersionCurrent;
    for (size_t i = 0; i < mSoundEffects.size(); ++i) {
        auto sample = cResources::ReadFile(version->getDataFilePath(SampleFiles[i]));
        if (!sample->empty())
            mSoundEffects[i] = MIX_LoadRawAudio(mMixer, sample->data(), sample->size(), &spec);
    }
}

cSound_PC2::~cSound_PC2() {
    for (auto* sample : mSoundEffects)
        MIX_DestroyAudio(sample);
}

void cSound_PC2::Sound_Play(int16, int16 pSoundEffect, int16 pVolume, int16) {
    if (pSoundEffect < 0 || static_cast<size_t>(pSoundEffect) >= std::size(SampleForEffect))
        return;

    const int16 sample = SampleForEffect[pSoundEffect];
    if (sample >= 0 && static_cast<size_t>(sample) < mSoundEffects.size())
        Sound_PlayAudio(mSoundEffects[sample], pVolume);
}

void cSound_PC2::Music_Play(eMusicCue pCue, int16, int16) {
    if (!mMixer || Music_IsPlaying(pCue))
        return;

    if (const char* filename = MusicFile(pCue)) {
        const auto path = g_Fodder->mVersionCurrent->getDataFilePath(filename);
        const bool playing = Setup::VirtualPathIs(path)
            ? Music_PlayBuffer(pCue, cResources::ReadFile(path))
            : Music_PlayAudio(pCue, MIX_LoadAudio(mMixer, path.c_str(), false));
        if (playing)
            return;
    }
    Music_Clear();
}
