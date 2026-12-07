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

#pragma once

struct plm_t;

class cVideoMPEG {
public:
    cVideoMPEG() = default;
    ~cVideoMPEG();
    cVideoMPEG(const cVideoMPEG&) = delete;
    cVideoMPEG& operator=(const cVideoMPEG&) = delete;

    bool LoadIntroFromData();
    bool Update(double pDeltaSeconds);
    void Render();

private:
    static std::string FindIntroPath();

    plm_t* mDecoder = nullptr;
    SDL_Texture* mTexture = nullptr;
    SDL_AudioStream* mAudioStream = nullptr;
    bool mHasFrame = false;
};
