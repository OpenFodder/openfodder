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

#include "Platform/Sound_Mixer.hpp"

#include <array>

class cSound_PC : public cSound_Mixer {
    static constexpr size_t TerrainCount = 5;
    static constexpr size_t EffectCount = 0x3C;

    std::array<std::array<tSharedBuffer, EffectCount>, TerrainCount> mSoundEffects;
    std::shared_ptr<cResources> mPcFormatMusicArchive;

public:
    cSound_PC();

    void Sound_Play(int16 pTileset, int16 pSoundEffect, int16 pVolume, int16 pIndex) override;
    void Music_Play(eMusicCue pCue, int16 pSong, int16 pTileset) override;
};
