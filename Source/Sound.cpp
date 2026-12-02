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

cSound::cSound() {
	mPlayingTrack = -1;
}

tSharedBuffer RenderDosCdTitle(const cResources& pResources);

tSharedBuffer cSound::LoadDosCdTitle(int16 pTrack) {
    const auto* version = g_Fodder->mVersionCurrent;
    if (pTrack != 16 || !version || !version->isPC() || !version->isRetail() || !version->isCannonFodder1())
        return nullptr;

    if (!mDosCdTitleAudio && g_Resource)
        mDosCdTitleAudio = RenderDosCdTitle(*g_Resource);
    if (mDosCdTitleAudio)
        return mDosCdTitleAudio;

    auto overrideAudio = g_ResourceMan->FileRead(version->getDataPath() + "FODTITLE.WAV");
    return overrideAudio->empty() ? nullptr : overrideAudio;
}
