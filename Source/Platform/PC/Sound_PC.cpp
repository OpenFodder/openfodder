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
#include "Platform/PC/VocTable.hpp"

tSharedBuffer RenderDosMidiTrack(const cResources* cd, const cResources* demo, eMusicCue cue);

cSound_PC::cSound_PC() {
    if (!mMixer)
        return;

    for (const auto& effect : mVocTable) {
        if (effect.field_0 == 0xFF)
            break;
        auto data = g_Resource->fileGet(effect.mFilename);
        if (effect.field_0 == 9) {
            for (auto& terrain : mSoundEffects)
                terrain[effect.field_1] = data;
        } else {
            mSoundEffects[effect.field_0][effect.field_1] = std::move(data);
        }
    }
}

void cSound_PC::Sound_Play(int16 pTileset, int16 pSoundEffect, int16 pVolume, int16) {
    if (pTileset == eTileTypes_AFX)
        pTileset = eTileTypes_Ice;
    if (!mMixer || pTileset < 0 || static_cast<size_t>(pTileset) >= TerrainCount ||
        pSoundEffect < 0 || static_cast<size_t>(pSoundEffect) >= EffectCount)
        return;

    const auto& data = mSoundEffects[pTileset][pSoundEffect];
    if (!data || data->empty())
        return;

    auto* io = SDL_IOFromConstMem(data->data(), data->size());
    if (!io)
        return;

    const std::unique_ptr<MIX_Audio, decltype(&MIX_DestroyAudio)> audio(
        MIX_LoadAudio_IO(mMixer, io, true, true), MIX_DestroyAudio);
    Sound_PlayAudio(audio.get(), pVolume);
}

void cSound_PC::Music_Play(eMusicCue pCue, int16, int16) {
    if (!mMixer || Music_IsPlaying(pCue))
        return;

    if (Music_PlayBuffer(pCue, LoadDosCdTitle(pCue)))
        return;

    const auto* version = g_Fodder->mVersionCurrent;
    if (IsTitleMusic(pCue) && version->isPCFormat()) {
        const auto path = g_ResourceMan->GetFilePath(version, "CANNON2.DAT");
        if (!path.empty()) {
            if (Music_PlayAudio(pCue, MIX_LoadAudio(mMixer, path.c_str(), false)))
                return;
            g_Debugger->Error(SDL_GetError());
        }
    }
    if (!IsTitleMusic(pCue) && version->isCannonFodder1() && (version->isRetail() || version->isPCFormat())) {
        if (version->isRetail() && !mPcFormatMusicArchive) {
            if (const auto* demo = g_Fodder->mVersions->GetForCampaign("PC Format"))
                mPcFormatMusicArchive = demo->GetResources();
        }
        const auto* cd = version->isRetail() ? g_Resource.get() : nullptr;
        const auto* demo = version->isPCFormat() ? g_Resource.get() : mPcFormatMusicArchive.get();
        const bool loop = pCue == eMusicCue::Recruitment || pCue == eMusicCue::CampaignComplete ||
                          pCue == eMusicCue::Menu;
        if (Music_PlayBuffer(pCue, RenderDosMidiTrack(cd, demo, pCue), loop))
            return;
    }
    Music_Clear();
}
