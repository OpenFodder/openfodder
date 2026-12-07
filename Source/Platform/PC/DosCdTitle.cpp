#include "stdafx.hpp"

#ifdef OPENFODDER_DOS_CD_MIDI
#include <fluidsynth.h>

#ifdef _WIN32
#include <windows.h>
#endif

#include <array>
#include <cmath>
#include <filesystem>
#include <string_view>

namespace {

constexpr int SampleRate = 48000;
constexpr double FramesPerStep = SampleRate * 319776.0 / 8000000.0;

uint16 ReadWord(const std::vector<uint8>& data, size_t offset) {
    return data[offset] | (data[offset + 1] << 8);
}

size_t CueFrame(size_t step) {
    return static_cast<size_t>(std::lround(step * FramesPerStep));
}

struct VocalCue {
    size_t start;
    size_t stop;
    size_t sampleOffset;
    size_t sampleLength;
    double sampleStep;
    int sample;
};

bool ReadVocalCues(const std::vector<uint8>& bank, const std::vector<uint8>& driver,
                   std::vector<VocalCue>& cues) {
    constexpr size_t PitchTable = 0x29B8;
    if (bank.size() < 10 || driver.size() < PitchTable + 66 || ReadWord(bank, 0) != 1)
        return false;

    const size_t table = ReadWord(bank, 2);
    size_t cursor = ReadWord(bank, 4);
    if (cursor < 8 || cursor >= table || table > bank.size() - 6)
        return false;

    const int pitchScale = 256 + static_cast<int8_t>(bank[7]);
    size_t step = 0;
    while (table - cursor >= 7 && bank[cursor] == 7) {
        const int sample = bank[cursor + 1];
        const size_t descriptor = table + sample * 6;
        const int pitch = bank[cursor + 6] - 0x20;
        if (bank[cursor + 2] != 0 || bank[cursor + 3] != 1 || bank[cursor + 4] != 2 ||
            descriptor > bank.size() - 6 || pitch < 0 || pitch >= 66 || pitch % 2)
            return false;

        const size_t offset = ReadWord(bank, descriptor) + ReadWord(bank, descriptor + 2) * 16u;
        const size_t length = ReadWord(bank, descriptor + 4);
        const int rate = ReadWord(driver, PitchTable + pitch) * pitchScale / 256;
        if (!length || offset <= table || offset > bank.size() ||
            length > bank.size() - offset || rate == 0)
            return false;

        const int period = 1000000 / rate;
        const size_t stop = step + bank[cursor + 5] + 1;
        cues.push_back({step, stop, offset, length, 1000000.0 / (SampleRate * period), sample});
        step = stop;
        cursor += 7;
    }
    return !cues.empty() && table - cursor == 2 && bank[cursor] == 5 && bank[cursor + 1] == 0x20 &&
           step * FramesPerStep <= 180 * SampleRate;
}

#ifdef _WIN32
void LogWindowsMidiBank(int level, const char* message, void*) {
    const std::string_view text(message);
    // FluidSynth tries its SF2 reader first. The Windows DLS bank also has a Microsoft metadata chunk.
    if ((level == FLUID_ERR && text == "Not a SoundFont file") ||
        (level == FLUID_WARN && text == "Ignoring unknown top-level DLS chunk 'msyn' ofs=0x28"))
        return;

    fluid_default_log_function(level, message, nullptr);
}

int LoadWindowsMidiBank(fluid_synth_t* synth, const std::string& path) {
    const auto oldError = fluid_set_log_function(FLUID_ERR, LogWindowsMidiBank, nullptr);
    const auto oldWarning = fluid_set_log_function(FLUID_WARN, LogWindowsMidiBank, nullptr);
    const int result = fluid_synth_sfload(synth, path.c_str(), 1);
    fluid_set_log_function(FLUID_WARN, oldWarning, nullptr);
    fluid_set_log_function(FLUID_ERR, oldError, nullptr);
    if (result < 0)
        g_Debugger->Error("Could not load Windows General MIDI instruments from " + path);
    return result;
}
#endif

bool IsMidi(const uint8* data, size_t size) {
    return size >= 22 && std::string_view(reinterpret_cast<const char*>(data), 4) == "MThd";
}

bool RenderMidi(const uint8* data, size_t size, std::vector<int16>& pcm, bool trimPadding = false) {
    if (!IsMidi(data, size))
        return false;

    const std::unique_ptr<fluid_settings_t, decltype(&delete_fluid_settings)> settings(
        new_fluid_settings(), delete_fluid_settings);
    if (!settings)
        return false;
    fluid_settings_setnum(settings.get(), "synth.sample-rate", SampleRate);
    fluid_settings_setnum(settings.get(), "synth.gain", 0.45);
    fluid_settings_setstr(settings.get(), "player.timing-source", "sample");

    auto instruments = g_ResourceMan->GetGlobalDataFilePath("General-MIDI.sf2");
#ifdef _WIN32
    bool useWindowsBank = false;
    if (instruments.empty()) {
        wchar_t directory[MAX_PATH];
        const auto length = GetSystemDirectoryW(directory, MAX_PATH);
        if (length > 0 && length < MAX_PATH) {
            instruments = (std::filesystem::path(directory) / "drivers" / "gm.dls").u8string();
            useWindowsBank = true;
        }
    }
#endif
    if (instruments.empty()) {
        char defaultPath[4096] = {};
        if (fluid_settings_copystr(settings.get(), "synth.default-soundfont",
                                   defaultPath, sizeof(defaultPath)) == FLUID_OK)
            instruments = defaultPath;
    }
    if (instruments.empty())
        return false;

    const std::unique_ptr<fluid_synth_t, decltype(&delete_fluid_synth)> synth(
        new_fluid_synth(settings.get()), delete_fluid_synth);
    if (!synth)
        return false;
#ifdef _WIN32
    const int bankId = useWindowsBank ? LoadWindowsMidiBank(synth.get(), instruments) :
                                      fluid_synth_sfload(synth.get(), instruments.c_str(), 1);
#else
    const int bankId = fluid_synth_sfload(synth.get(), instruments.c_str(), 1);
#endif
    if (bankId < 0)
        return false;

    const std::unique_ptr<fluid_player_t, decltype(&delete_fluid_player)> player(
        new_fluid_player(synth.get()), delete_fluid_player);
    if (!player || fluid_player_add_mem(player.get(), data, size) != FLUID_OK ||
        fluid_player_play(player.get()) != FLUID_OK)
        return false;

    const auto render = [&](int16* buffer, int frames) {
        return fluid_synth_write_s16(synth.get(), frames, buffer, 0, 2, buffer, 1, 2) == FLUID_OK;
    };
    if (!pcm.empty())
        return render(pcm.data(), static_cast<int>(pcm.size() / 2));

    constexpr int BlockFrames = 1024;
    constexpr size_t MaxSamples = 4 * 60 * SampleRate * 2;
    constexpr size_t PaddingSamples = 4 * SampleRate * 2;
    std::array<int16, BlockFrames * 2> block;
    size_t audibleEnd = 0;
    while (pcm.size() < MaxSamples && fluid_player_get_status(player.get()) != FLUID_PLAYER_DONE) {
        if (!render(block.data(), BlockFrames))
            return false;
        pcm.insert(pcm.end(), block.begin(), block.end());
        if (std::any_of(block.begin(), block.end(), [](int16 sample) { return std::abs(sample) > 16; }))
            audibleEnd = pcm.size();
        // The PC Format MIDI files pad their end markers with several minutes of silence.
        if (trimPadding && audibleEnd && pcm.size() - audibleEnd >= PaddingSamples) {
            pcm.resize(audibleEnd + SampleRate / 2);
            break;
        }
    }
    return audibleEnd != 0;
}

struct DosMusicCue {
    eMusicCue cue;
    int cdSong;
    const char* demoFile;
    int cdFallback;
};

const DosMusicCue* FindMusicCue(eMusicCue cue) {
    // Slot numbers in the DOS CD executable's FODMUS.ROL cue table.
    static constexpr DosMusicCue cues[] = {
        {eMusicCue::Recruitment, 0, "INGROL00.MID", -1},
        {eMusicCue::MissionComplete, 1, "INGROL06.MID", 2},
        {eMusicCue::Briefing, 3, "INGROL07.MID", 0},
        {eMusicCue::GameOver, 4, "INGROL08.MID", -1},
        {eMusicCue::PhaseComplete, 2, "INGROL12.MID", -1},
        {eMusicCue::Retry, 5, "INGROL15.MID", -1},
        {eMusicCue::CampaignComplete, 2, "INGROL12.MID", -1},
        {eMusicCue::Menu, -1, "INGROL01.MID", 0},
    };
    const auto entry = std::find_if(std::begin(cues), std::end(cues), [cue](const auto& item) {
        return item.cue == cue;
    });
    return entry != std::end(cues) ? entry : nullptr;
}

bool RenderBankSong(const tSharedBuffer& bank, int song, std::vector<int16>& pcm) {
    if (!bank || bank->size() < 2 || song < 0)
        return false;
    const size_t count = ReadWord(*bank, 0);
    const size_t tableEnd = 2 + count * sizeof(uint32);
    if (static_cast<size_t>(song) >= count || tableEnd > bank->size())
        return false;

    const auto readOffset = [&](size_t index) {
        const size_t offset = 2 + index * sizeof(uint32);
        return ReadWord(*bank, offset) | (static_cast<uint32>(ReadWord(*bank, offset + 2)) << 16);
    };
    const size_t start = readOffset(song);
    const size_t stop = static_cast<size_t>(song + 1) < count ? readOffset(song + 1) : bank->size();
    return start >= tableEnd && start < stop && stop <= bank->size() &&
           RenderMidi(bank->data() + start, stop - start, pcm);
}

void MixVocals(const std::vector<uint8>& bank, const std::vector<VocalCue>& cues, std::vector<int16>& pcm) {
    for (size_t i = 0; i < cues.size(); ++i) {
        const auto& cue = cues[i];
        if (cue.sample == 0)
            continue;

        const size_t start = CueFrame(cue.start);
        size_t stop = CueFrame(cue.stop);
        // Restore the recurring verse tail while preserving the later rapid retriggers.
        if (cue.sample == 1 && cue.stop - cue.start == 12 && i + 1 < cues.size() && cues[i + 1].sample == 2)
            stop = pcm.size() / 2;
        const size_t duration = std::min(stop - start, static_cast<size_t>(cue.sampleLength / cue.sampleStep));
        for (size_t frame = 0; frame < duration; ++frame) {
            const double position = frame * cue.sampleStep;
            const size_t sample = static_cast<size_t>(position);
            const int first = bank[cue.sampleOffset + sample] - 128;
            const int next = sample + 1 < cue.sampleLength ? bank[cue.sampleOffset + sample + 1] - 128 : 0;
            const int vocal = static_cast<int>(std::lround(256 * (first + (next - first) * (position - sample))));
            for (size_t channel = 0; channel < 2; ++channel) {
                auto& output = pcm[2 * (start + frame) + channel];
                output = static_cast<int16>(std::clamp(output + vocal, -32768, 32767));
            }
        }
    }
}

tSharedBuffer EncodePcm(const std::vector<int16>& pcm) {
    const auto byteCount = static_cast<uint32>(pcm.size() * sizeof(int16));
    auto result = std::make_shared<std::vector<uint8>>();
    result->reserve(44 + byteCount);
    const auto chunk = [&](std::string_view id) { result->insert(result->end(), id.begin(), id.end()); };
    const auto littleEndian = [&](uint32 value, int width) {
        for (int byte = 0; byte < width; ++byte)
            result->push_back(static_cast<uint8>(value >> (8 * byte)));
    };
    chunk("RIFF");
    littleEndian(36 + byteCount, 4);
    chunk("WAVEfmt ");
    littleEndian(16, 4);
    littleEndian(1, 2);
    littleEndian(2, 2);
    littleEndian(SampleRate, 4);
    littleEndian(SampleRate * 4, 4);
    littleEndian(4, 2);
    littleEndian(16, 2);
    chunk("data");
    littleEndian(byteCount, 4);
    for (int16 sample : pcm)
        littleEndian(static_cast<uint16>(sample), 2);
    return result;
}

} // namespace
#endif

tSharedBuffer RenderDosCdTitle(const cResources& pResources) {
#ifdef OPENFODDER_DOS_CD_MIDI
    const auto* archive = dynamic_cast<const cResource_PC_CD*>(&pResources);
    if (!archive)
        return nullptr;
    const auto midi = archive->FindPackFile("FODTITLE.ROL");
    const auto bank = archive->FindPackFile("WARVOX.SB");
    const auto driver = archive->FindPackFile("PLAYER.BIN");
    std::vector<VocalCue> cues;
    if (midi && bank && driver && ReadVocalCues(*bank, *driver, cues)) {
        std::vector<int16> pcm(CueFrame(cues.back().stop) * 2);
        constexpr size_t HeaderSize = 8;
        if (midi->size() > HeaderSize &&
            RenderMidi(midi->data() + HeaderSize, midi->size() - HeaderSize, pcm)) {
            MixVocals(*bank, cues, pcm);
            return EncodePcm(pcm);
        }
    }
#endif
    return nullptr;
}

tSharedBuffer RenderDosMidiTrack(const cResources* cd, const cResources* demo, eMusicCue request) {
#ifdef OPENFODDER_DOS_CD_MIDI
    const auto* cue = FindMusicCue(request);
    if (!cue)
        return nullptr;

    const auto bank = cd ? cd->FindPackFile("FODMUS.ROL") : nullptr;
    std::vector<int16> pcm;
    if (RenderBankSong(bank, cue->cdSong, pcm))
        return EncodePcm(pcm);

    pcm.clear();
    const auto midi = demo ? demo->FindPackFile(cue->demoFile) : nullptr;
    if (midi && RenderMidi(midi->data(), midi->size(), pcm, true))
        return EncodePcm(pcm);

    pcm.clear();
    if (RenderBankSong(bank, cue->cdFallback, pcm))
        return EncodePcm(pcm);
#endif
    return nullptr;
}
