# English DOS CD title audio

The DOS executable loads `FODTITLE.ADL` or `FODTITLE.ROL` for the title and passes `WARVOX.SB` to the music driver in the same call. `FODTITLE.ROL` contains a standard MIDI file starting at byte 8. `WARVOX.SB` holds 150 cues and 11 unsigned 8-bit PCM samples, including one silent sample. The cues choose a sample, a pitch and a delay. The Sound Blaster DSP plays one sample at a time, so the next cue can interrupt a voice that is still playing.

The first audible vocal is about 10.24 seconds into the DOS arrangement. In one recurring verse transition, the next cue fires after 480 ms and cuts off roughly another 100 ms of the preceding sample's audible tail. Later sections use short retriggers as part of the rhythm.

## Original DOS executable

Music driver 5 uses `PLAYER.BIN` with AdLib music and Sound Blaster samples. This was verified with the English CD executable in DOSBox-X using SB16 at address 220h, IRQ 7 and DMA 1. Driver 6 selects the Roland title file and the Sound Blaster sample bank. In the tested DOSBox-X setup it produced the samples alone, even with a General MIDI SoundFont configured.

The PowerShell launcher selects driver 5 in a temporary copy of the original game.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File Tools/Audio/StartDosCdTitle.ps1 -GameDirectory 'D:\Games\_Dos\C_Drive\GAMES\CANNON' -DosBoxX 'D:\Games\_Dos\_DOSBox-X\dosbox-x.exe'
```

## OpenFodder

Native builds with FluidSynth 2.4 or later render the title together with its vocal cues directly from `CF_ENG.DAT`. CMake finds FluidSynth through its package config. On Windows, the renderer uses the system General MIDI bank when FluidSynth supports DLS. A supplied `Data/General-MIDI.sf2` takes priority, and on other platforms FluidSynth can also use its configured default SoundFont.

Builds without a MIDI renderer can play a rendered `FODTITLE.WAV` beside `CF_ENG.DAT` in `Data/Dos_CD`.

The renderer takes `FODTITLE.ROL`, `WARVOX.SB` and `PLAYER.BIN` extracted from the CD archive, a General MIDI SoundFont and FluidSynth. It uses the Sound Blaster driver’s pitch table and rounds the playback periods as the DOS driver does. Cue positions follow the MIDI file’s tempo to keep the layers together.

```powershell
python Tools/Audio/RenderDosCdTitle.py <extracted-folder> FODTITLE.WAV --soundfont <soundfont.sf2>
```

Add `--restore-verse-tails` to audition the recurring verse transition with the full vocal tails layered over the following cue. That option preserves cue positions and the later short retriggers.
