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

#include <limits>

const sSoundData Tracks1[] = {
	{ "JON.SNG", "JON.INS" },
	{ "WARX4.SNG", "WARX1.INS" },
	{ "JUNBASE.SNG", "JUNBASE.INS" },
	{ "DESBASE.SNG", "DESBASE.INS" },
	{ "ICEBASE.SNG", "ICEBASE.INS" },
	{ "MORBASE.SNG", "MORBASE.INS" },
	{ "INTBASE.SNG", "INTBASE.INS" },
	{ "", "" },
	{ "AFXBASE.SNG", "AFXBASE.INS" }
};

const sSoundData Tracks2[] = {
    { "JON.SNG", "JON.INS" },
    { "KILLER.SNG", "KILLER.INS" },
    { "JUNBASE.SNG", "JUNBASE.INS" },
    { "DESBASE.SNG", "DESBASE.INS" },
    { "ICEBASE.SNG", "ICEBASE.INS" },
    { "MORBASE.SNG", "MORBASE.INS" },
    { "INTBASE.SNG", "INTBASE.INS" },
    { "", "" },
    { "AFXBASE.SNG", "AFXBASE.INS" }
};

// Call back from Audio Stream to fill audio output buffer
void SDLCALL cSound_AudioCallback(void *userdata, SDL_AudioStream *stream, int additional_amount, int total_amount) {
	cSound_Amiga  *sound = (cSound_Amiga*) userdata;
    if (additional_amount <= 0) {
        return;
    }

    std::vector<Uint8> buffer((size_t) additional_amount);
    try {
        sound->audioBufferFill((short*)buffer.data(), (int) buffer.size());
    } catch (...) {
    }

    SDL_PutAudioStreamData(stream, buffer.data(), (int) buffer.size());
}

cSound_Amiga::cSound_Amiga() {
	
	mAudioStream = nullptr;
	mLock = SDL_CreateMutex();

	mCurrentMusic = 0;
	mCurrentSfx.resize(5);
	devicePrepare();
}

cSound_Amiga::~cSound_Amiga() {

    if (mAudioStream) {
        SDL_DestroyAudioStream(mAudioStream);
        mAudioStream = nullptr;
    }
    Stop();
	SDL_DestroyMutex(mLock);
}

void cSound_Amiga::audioBufferFill( short *pBuffer, int pBufferSize ) {
	memset(pBuffer, 0, pBufferSize);
	
	if (mLock) {
		SDL_LockMutex(mLock);

		if (mCurrentMusic && !mCurrentMusic->endOfData())
			mCurrentMusic->readBuffer( pBuffer, pBufferSize / 2 );

		if (!mDosCdTitle.empty()) {
			for (int i = 0; i < pBufferSize / static_cast<int>(sizeof(int16)); ++i) {
				pBuffer[i] = static_cast<int16>(mDosCdTitle[mDosCdTitlePosition] * mDosCdTitleVolume / 0x40);
				if (++mDosCdTitlePosition == mDosCdTitle.size())
					mDosCdTitlePosition = 0;
			}
		}

		if (mCurrentSfx.size()) {
			for ( auto SfxIT : mCurrentSfx) {
				if (!SfxIT)
					continue;

				if (!SfxIT->endOfStream())
					SfxIT->readBuffer( pBuffer, pBufferSize / 2 );
			}

			for ( auto SfxIT = mCurrentSfx.begin(); SfxIT != mCurrentSfx.end();) {

				if ((*SfxIT) && (*SfxIT)->endOfStream()) {
					delete (*SfxIT);

					*SfxIT = 0;
				}

				++SfxIT;
			}
		}
		SDL_UnlockMutex(mLock);
	}
}

// Prepare the local audio device
bool cSound_Amiga::devicePrepare() {
	SDL_AudioSpec desired;
	desired.freq = 44100;
	desired.format = SDL_AUDIO_S16LE;
	desired.channels = 2;

    mAudioSpec = desired;
    mAudioStream = SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK, &desired, cSound_AudioCallback, this);

	if (!mAudioStream) {
		std::cout << "Audio Device Initialization failed: " << SDL_GetError();
		std::cout << std::endl;
		return false;
	}

	return true;
}

int16 cSound_Amiga::Track_Load(sSound* pSound, eMusicCue pCue, int16 pSong, int16 pTileset) {
    const auto* version = g_Fodder->mVersionCurrent;
    const auto& tracks = version->isCannonFodder2() ? Tracks2 : Tracks1;
    const sSoundData* track = nullptr;
    int16 number = 0;
    if (pCue == eMusicCue::Menu || pCue == eMusicCue::Mission) {
        if (pTileset >= 0 && static_cast<size_t>(pTileset) + 2 < std::size(tracks) &&
            tracks[pTileset + 2].mSongData[0])
            track = &tracks[pTileset + 2];
        number = 2;
    } else if (IsTitleMusic(pCue) || pCue == eMusicCue::CampaignComplete) {
        track = &tracks[1];
        number = version->isCannonFodder2() &&
                 (pCue == eMusicCue::Title || (pCue == eMusicCue::About && version->isPC())) ? 4 : 1;
    } else if (pCue != eMusicCue::None) {
        track = &tracks[0];
        number = static_cast<int16>(pCue);
    }

    if (pSound->mTrack != track) {
        *pSound = {};
        if (track) {
            const auto readTrack = [version](const char* name) {
                if (version->isPC())
                    return cResources::ReadFile(version->getDataPath() + name);
                return g_Resource->fileGet(name);
            };
            pSound->mCurrentMusicSongData = readTrack(track->mSongData);
            pSound->mCurrentMusicInstrumentData = readTrack(track->mInstrumentData);
        }
        pSound->mTrack = track;
    }
    return pSong >= 0 ? pSong : number;
}

void cSound_Amiga::Sound_Play( int16 pTileset, int16 pSoundEffect, int16 pVolume, int16 pIndex) {

    if (!mAudioStream || !mLock || pIndex < 0 || static_cast<size_t>(pIndex) >= mCurrentSfx.size())
        return;
	Track_Load(&mSound_Sfx, eMusicCue::Mission, -1, pTileset);

	if (mLock) {
		SDL_LockMutex(mLock);
		if (mSound_Sfx.mCurrentMusicSongData && mSound_Sfx.mCurrentMusicInstrumentData) {
			Audio::AudioStream* Sfx = Audio::makeRjp1Stream( mSound_Sfx.mCurrentMusicSongData, mSound_Sfx.mCurrentMusicInstrumentData, -pSoundEffect );
			if (Sfx) {
				Sfx->mVolume = pVolume;
				if (mCurrentSfx[pIndex]) {
					delete mCurrentSfx[pIndex];
					mCurrentSfx[pIndex] = 0;
				}
				mCurrentSfx[pIndex] = Sfx;
			}
		}

		SDL_UnlockMutex(mLock);
	}

    if (mAudioStream) {
        SDL_ResumeAudioStreamDevice(mAudioStream);
    }
}

bool cSound_Amiga::PlayDosCdTitle(eMusicCue pCue) {
    const auto title = LoadDosCdTitle(pCue);
    if (!title || !mLock)
        return false;

    auto* io = SDL_IOFromConstMem(title->data(), title->size());
    if (!io)
        return false;

    SDL_AudioSpec sourceSpec;
    Uint8* source = nullptr;
    Uint32 sourceSize = 0;
    if (!SDL_LoadWAV_IO(io, true, &sourceSpec, &source, &sourceSize))
        return false;
    const std::unique_ptr<Uint8, decltype(&SDL_free)> sourceSamples(source, SDL_free);
    if (!sourceSize || sourceSize > std::numeric_limits<int>::max())
        return false;

    Uint8* converted = nullptr;
    int convertedSize = 0;
    if (!SDL_ConvertAudioSamples(&sourceSpec, source, static_cast<int>(sourceSize),
                                 &mAudioSpec, &converted, &convertedSize))
        return false;
    const std::unique_ptr<Uint8, decltype(&SDL_free)> convertedSamples(converted, SDL_free);
    if (convertedSize < static_cast<int>(sizeof(int16)))
        return false;

    std::vector<int16> samples(convertedSize / sizeof(int16));
    std::memcpy(samples.data(), converted, samples.size() * sizeof(int16));
    SDL_LockMutex(mLock);
    mDosCdTitle.swap(samples);
    mDosCdTitlePosition = 0;
    mDosCdTitleVolume = 0x40;
    SDL_UnlockMutex(mLock);
    return true;
}

void cSound_Amiga::Music_Play(eMusicCue pCue, int16 pSong, int16 pTileset) {
    if (!mAudioStream || !mLock)
        return;
    if (mPlayingCue == pCue && mPlayingSong == pSong && mPlayingTileset == pTileset) {
        SDL_LockMutex(mLock);
        const bool playing = !mDosCdTitle.empty() || (mCurrentMusic && !mCurrentMusic->endOfData());
        SDL_UnlockMutex(mLock);
        if (playing)
            return;
    }

    Music_Stop();
    if (!PlayDosCdTitle(pCue)) {
        const int16 number = Track_Load(&mSound_Music, pCue, pSong, pTileset);
        if (!mSound_Music.mCurrentMusicSongData || mSound_Music.mCurrentMusicSongData->empty() ||
            !mSound_Music.mCurrentMusicInstrumentData || mSound_Music.mCurrentMusicInstrumentData->empty())
            return;
        auto* music = Audio::makeRjp1Stream(mSound_Music.mCurrentMusicSongData,
                                            mSound_Music.mCurrentMusicInstrumentData, number);
        if (!music)
            return;
        SDL_LockMutex(mLock);
        mCurrentMusic = music;
        SDL_UnlockMutex(mLock);
    }
    mPlayingCue = pCue;
    mPlayingSong = pSong;
    mPlayingTileset = pTileset;
    SDL_ResumeAudioStreamDevice(mAudioStream);
}

void cSound_Amiga::Music_Stop() {
	mPlayingCue = eMusicCue::None;
	mPlayingSong = -1;
    mPlayingTileset = -1;

	if (mLock) {
		SDL_LockMutex(mLock);

		delete mCurrentMusic;
		mCurrentMusic = 0;
		std::vector<int16> samples;
		mDosCdTitle.swap(samples);

		SDL_UnlockMutex(mLock);
	}
}

void cSound_Amiga::Music_SetVolume(int16 pChannel, int16 pVolume) {
    if (!mLock)
        return;
    SDL_LockMutex(mLock);
    if (!mDosCdTitle.empty()) {
        if (pChannel == -1 || pChannel == 0)
            mDosCdTitleVolume = pVolume;
    } else if (mCurrentMusic) {
        if (pChannel == -1) {
            for (auto& volume : mCurrentMusic->volumeMax)
                volume = pVolume;
        } else if (pChannel >= 0 && pChannel < mCurrentMusic->NUM_VOICES) {
            mCurrentMusic->volumeMax[pChannel] = pVolume;
        }
    }
    SDL_UnlockMutex(mLock);
}

int16 cSound_Amiga::Music_GetVolume(int16 pChannel) {
    if (!mLock)
        return 0;
    if (pChannel == -1)
        pChannel = 0;
    SDL_LockMutex(mLock);
    int16 volume = 0;
    if (!mDosCdTitle.empty()) {
        if (pChannel == 0)
            volume = mDosCdTitleVolume;
    } else if (mCurrentMusic && pChannel >= 0 && pChannel < mCurrentMusic->NUM_VOICES) {
        volume = mCurrentMusic->volumeMax[pChannel];
    }
    SDL_UnlockMutex(mLock);
    return volume;
}

void cSound_Amiga::Sound_Stop() {
	
	if (mLock) {
		SDL_LockMutex(mLock);

		for (auto& SfxIT : mCurrentSfx) {

			delete SfxIT;
			SfxIT = 0;
		}

		//mCurrentSfx.clear();

		SDL_UnlockMutex(mLock);
	}
}
