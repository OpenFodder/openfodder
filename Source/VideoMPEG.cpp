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
#include "VideoMPEG.hpp"

#include <cstdio>
#include <filesystem>

// PL_MPEG by Dominic Szablewski (MIT), upstream revision
// c871f2be022ece7ef4f64230b4fb8e1fb9eb6023.
#define PL_MPEG_IMPLEMENTATION
#include "Utils/pl_mpeg.h"

cVideoMPEG::~cVideoMPEG() {
    SDL_DestroyAudioStream(mAudioStream);
    SDL_DestroyTexture(mTexture);
    if (mDecoder)
        plm_destroy(mDecoder);
}

std::string cVideoMPEG::FindIntroPath() {
    static const char* names[] = {
        "Intro.mpg", "INTRO.MPG", "intro.mpg",
        "Track02.mpg", "TRACK02.MPG", "track02.mpg",
    };

    for (const auto& base : g_ResourceMan->getValidPaths()) {
        for (const char* name : names) {
            const auto candidate = base + g_ResourceMan->PathGenerate(name, eData);
            if (g_ResourceMan->FileExists(candidate))
                return candidate;
        }
    }

    return {};
}

bool cVideoMPEG::LoadIntroFromData() {
    auto* renderer = g_Window ? g_Window->GetRenderer() : nullptr;
    if (!g_ResourceMan || !renderer)
        return false;

    g_ResourceMan->refresh();
    const auto path = FindIntroPath();
    if (path.empty())
        return false;

#ifdef _WIN32
    auto* file = _wfopen(std::filesystem::u8path(path).c_str(), L"rb");
#else
    auto* file = std::fopen(path.c_str(), "rb");
#endif
    if (!file)
        return false;

    mDecoder = plm_create_with_file(file, 1);
    // The CD32 stream's system header does not advertise its video stream.
    if (!plm_probe(mDecoder, 1024 * 1024) || !plm_has_headers(mDecoder)) {
        g_Debugger->Notice("Could not read CD32 intro streams.");
        return false;
    }

    const int width = plm_get_width(mDecoder);
    const int height = plm_get_height(mDecoder);
    if (width <= 0 || height <= 0 || plm_get_framerate(mDecoder) <= 0)
        return false;

    mTexture = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_IYUV, SDL_TEXTUREACCESS_STREAMING, width, height);
    if (!mTexture) {
        g_Debugger->Notice("Could not create CD32 intro texture.");
        return false;
    }

    plm_set_video_decode_callback(mDecoder, [](plm_t*, plm_frame_t* frame, void* user) {
        auto& video = *static_cast<cVideoMPEG*>(user);
        video.mHasFrame = SDL_UpdateYUVTexture(video.mTexture, nullptr,
            frame->y.data, frame->y.width, frame->cb.data, frame->cb.width,
            frame->cr.data, frame->cr.width);
    }, this);

    const int sampleRate = plm_get_samplerate(mDecoder);
    if (!g_Fodder->mParams->mDisableSound && sampleRate > 0) {
        const SDL_AudioSpec spec{SDL_AUDIO_F32, 2, sampleRate};
        mAudioStream = SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK, &spec, nullptr, nullptr);
        if (mAudioStream && !SDL_ResumeAudioStreamDevice(mAudioStream)) {
            SDL_DestroyAudioStream(mAudioStream);
            mAudioStream = nullptr;
        }
    }

    if (mAudioStream) {
        plm_set_audio_lead_time(mDecoder, 0.05);
        plm_set_audio_decode_callback(mDecoder, [](plm_t*, plm_samples_t* samples, void* user) {
            auto& video = *static_cast<cVideoMPEG*>(user);
            SDL_PutAudioStreamData(video.mAudioStream, samples->interleaved,
                static_cast<int>(samples->count * 2 * sizeof(float)));
        }, this);
    } else {
        plm_set_audio_enabled(mDecoder, 0);
    }

    return true;
}

bool cVideoMPEG::Update(double pDeltaSeconds) {
    if (!plm_has_ended(mDecoder)) {
        plm_decode(mDecoder, pDeltaSeconds);
        if (plm_has_ended(mDecoder) && mAudioStream)
            SDL_FlushAudioStream(mAudioStream);
    }

    return !plm_has_ended(mDecoder) ||
        (mAudioStream && SDL_GetAudioStreamQueued(mAudioStream) > 0);
}

void cVideoMPEG::Render() {
    if (!mHasFrame)
        return;

    auto* renderer = g_Window->GetRenderer();
    int width = 0;
    int height = 0;
    if (!SDL_GetRenderOutputSize(renderer, &width, &height) || width <= 0 || height <= 0)
        return;

    const float scale = std::min(static_cast<float>(width) / mTexture->w, static_cast<float>(height) / mTexture->h);
    const float videoWidth = mTexture->w * scale;
    const float videoHeight = mTexture->h * scale;
    const SDL_FRect dest{(width - videoWidth) * 0.5f, (height - videoHeight) * 0.5f, videoWidth, videoHeight};
    SDL_SetRenderDrawColor(renderer, 0, 0, 0, 255);
    SDL_RenderClear(renderer);
    SDL_RenderTexture(renderer, mTexture, nullptr, &dest);
    g_Window->FrameEnd();
}
