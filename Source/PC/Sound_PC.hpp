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

class cSound_PC : public cSound {
	bool					mSound;

	MIX_Mixer*				mMixer;
	MIX_Track*				mMusicTrack;
	MIX_Audio*				mMusicAudio;

	std::vector<sTrackPlaying> mMixerTracks;

	tSharedBuffer *			word_42316[7];
	tSharedBuffer 			dword_42320[0x3C];
	tSharedBuffer 			dword_42410[0x3C];
	tSharedBuffer 			dword_42500[0x3C];
	tSharedBuffer 			dword_425F0[0x3C];
	tSharedBuffer 			dword_426E0[0x3C];

	private:
	bool					devicePrepare();
	void					Sound_Voc_Load();
    void                    CleanupFinishedTracks();
    bool                    Music_PlayAudio(MIX_Audio* pAudio);

	public:

						cSound_PC();
						~cSound_PC();

	void				Sound_Play( int16 pTileset, int16 pSoundEffect, int16 pVolume, int16 pIndex);

	void				Music_Play( int16 pTrack, int16 pSong);
	void				Music_Stop();
};
