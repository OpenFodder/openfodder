"""Render the DOS CD title MIDI and its Sound Blaster vocal cue sheet."""

import argparse
from array import array
from collections import namedtuple
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import wave


RATE = 48000
Cue = namedtuple("Cue", "start steps sample pitch")


def read_cues(bank):
    songs, sample_table, cursor, _, transpose = struct.unpack_from("<HHHBB", bank)
    if songs != 1 or not 8 <= cursor < sample_table <= len(bank) - 6:
        raise ValueError("Unexpected WARVOX.SB header")

    cues = []
    step = 0
    while cursor + 7 <= sample_table and bank[cursor] == 7:
        _, sample, hold, repetitions, divider, ticks, pitch = bank[cursor:cursor + 7]
        if (hold, repetitions, divider) != (0, 1, 2):
            raise ValueError(f"Unsupported vocal cue at offset {cursor:#x}")
        cues.append(Cue(step, ticks + 1, sample, pitch))
        step += ticks + 1
        cursor += 7
    if not cues or bank[cursor:sample_table] != b"\x05\x20":
        raise ValueError("Unexpected WARVOX.SB sequence ending")

    samples = {}
    for index in {cue.sample for cue in cues}:
        offset, segment, size = struct.unpack_from("<3H", bank, sample_table + index * 6)
        start = offset + segment * 16
        if not size or not sample_table < start <= len(bank) - size:
            raise ValueError(f"Sample {index} is outside WARVOX.SB")
        samples[index] = bank[start:start + size]
    return cues, samples, transpose


def read_midi(data):
    songs, start = struct.unpack_from("<HH", data)
    if songs != 1 or data[start:start + 4] != b"MThd" or data[start + 14:start + 18] != b"MTrk":
        raise ValueError("Unexpected FODTITLE.ROL header")
    end = start + 22 + int.from_bytes(data[start + 18:start + 22], "big")
    if end > len(data):
        raise ValueError("Truncated FODTITLE.ROL")
    return data[start:end]


def resample(sample, period_us):
    # The DSP receives the integer microsecond period, rather than the pitch table's nominal rate.
    step = 1_000_000 / (RATE * period_us)
    output = array("h")
    for frame in range(round(len(sample) / step)):
        position = frame * step
        index = int(position)
        first = sample[index] - 128
        second = sample[index + 1] - 128 if index + 1 < len(sample) else 0
        output.append(round((first + (second - first) * (position - index)) * 256))
    return output


def mix_vocals(cues, samples, transpose, player, restore_verse_tails):
    # FODTITLE.ROL uses 319776 us per quarter note. Each cue step covers an eighth
    # of a quarter note, matching the 40 ms steps of the original DOS playback.
    frames_per_step = RATE * 319776 / 8_000_000
    frames = round((cues[-1].start + cues[-1].steps) * frames_per_step)
    result = array("i", [0]) * frames
    pitches = {}
    for index, cue in enumerate(cues):
        if cue.sample == 0:  # Silence still terminates any previous sample in the driver.
            continue
        key = (cue.sample, cue.pitch)
        if key not in pitches:
            pitch_offset = cue.pitch - 0x20
            if pitch_offset < 0 or pitch_offset % 2:
                raise ValueError(f"Unsupported pitch command {cue.pitch:#x}")
            nominal_rate, = struct.unpack_from("<H", player, 0x29B8 + pitch_offset)
            scale = 256 + (transpose if transpose < 128 else transpose - 256)
            period = 1_000_000 // (nominal_rate * scale // 256)
            pitches[key] = resample(samples[cue.sample], period)
        pcm = pitches[key]
        start = round(cue.start * frames_per_step)
        stop = round((cue.start + cue.steps) * frames_per_step)
        if (restore_verse_tails and cue.sample == 1 and cue.steps == 12
                and index + 1 < len(cues) and cues[index + 1].sample == 2):
            # This recurring verse transition clips the end of the first vocal.
            # Keep later rapid retriggers and deliberate breaks as authored.
            stop = min(start + len(pcm), frames)
        for offset in range(min(len(pcm), stop - start)):
            result[start + offset] += pcm[offset]
    return result


def render_midi(executable, soundfont, midi, folder):
    midi_path = folder / "FODTITLE.MID"
    wav_path = folder / "music.wav"
    midi_path.write_bytes(midi)
    subprocess.run([executable, "-ni", "-r", str(RATE), "-g", "0.45",
                    "-T", "wav", "-O", "s16", "-F", str(wav_path),
                    str(soundfont), str(midi_path)], check=True)
    with wave.open(str(wav_path), "rb") as recording:
        if (recording.getframerate(), recording.getnchannels(), recording.getsampwidth()) != (RATE, 2, 2):
            raise ValueError("Expected 48 kHz stereo PCM from FluidSynth")
        music = array("h")
        music.frombytes(recording.readframes(recording.getnframes()))
    if sys.byteorder != "little":
        music.byteswap()
    if not any(music):
        raise ValueError("FluidSynth rendered silent MIDI")
    return music


def write_mix(path, music, vocals):
    frames = len(vocals)
    music = music[:frames * 2]
    music.extend(array("h", [0]) * (frames * 2 - len(music)))
    output = array("i", music)
    for frame, vocal in enumerate(vocals):
        output[frame * 2] += vocal
        output[frame * 2 + 1] += vocal
    peak = max(max(output), -min(output))
    gain = min(1.0, 32767 / max(1, peak))
    pcm = array("h", (round(value * gain) for value in output))
    if sys.byteorder != "little":
        pcm.byteswap()
    with wave.open(str(path), "wb") as recording:
        recording.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        recording.writeframes(pcm.tobytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("extracted", type=Path, help="Folder containing the extracted DOS CD entries")
    parser.add_argument("output", type=Path, help="Output WAV path")
    parser.add_argument("--soundfont", type=Path, required=True)
    parser.add_argument("--fluidsynth", default="fluidsynth")
    parser.add_argument("--restore-verse-tails", action="store_true")
    args = parser.parse_args()

    try:
        files = {path.name.casefold(): path for path in args.extracted.iterdir() if path.is_file()}
        midi = read_midi(files["fodtitle.rol"].read_bytes())
        cues, samples, transpose = read_cues(files["warvox.sb"].read_bytes())
        player = files["player.bin"].read_bytes()
        vocals = mix_vocals(cues, samples, transpose, player, args.restore_verse_tails)
        with TemporaryDirectory() as folder:
            music = render_midi(args.fluidsynth, args.soundfont.resolve(), midi, Path(folder))
        write_mix(args.output, music, vocals)
    except (OSError, ValueError, KeyError, struct.error, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
