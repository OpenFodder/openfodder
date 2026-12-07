#include "stdafx.hpp"
#ifdef OPENFODDER_HAVE_GME
#include "Music_SNES.hpp"
#include "Resource_SNES.hpp"

namespace {

constexpr size_t SpcHeaderSize = 0x100;
constexpr size_t SpcRamSize = 0x10000;
constexpr size_t SpcRegisters = SpcHeaderSize + SpcRamSize;
constexpr size_t CartridgeDriver = 0xd3b4;
constexpr size_t WaveBank = 0x2179;

struct SongBank {
    size_t first;
    size_t end;
};

SongBank GetSongBank(eMusicCue pCue) {
    switch (pCue) {
    case eMusicCue::Recruitment: return {0x12d6ac, 0x12e644};
    case eMusicCue::Briefing: return {0x12bdd2, 0x12cb36};
    case eMusicCue::MissionComplete:
    case eMusicCue::CampaignComplete: return {0x12e646, 0x12e966};
    case eMusicCue::PhaseComplete: return {0x12cdd6, 0x12d6aa};
    case eMusicCue::Retry:
    case eMusicCue::GameOver: return {0x12cb38, 0x12cdd4};
    default: return {};
    }
}

void PutWord(uint8* pTarget, uint16 pValue) {
    pTarget[0] = static_cast<uint8>(pValue);
    pTarget[1] = static_cast<uint8>(pValue >> 8);
}

class SpcImage {
    const cResources_SNES& mResources;
    tSharedBuffer mData = std::make_shared<std::vector<uint8>>(SpcRegisters + 0x100);

    uint8* Ram() { return mData->data() + SpcHeaderSize; }

    bool CopyToRam(size_t pAddress, const uint8* pData, size_t pSize) {
        if (!pData || pAddress > SpcRamSize || pSize > SpcRamSize - pAddress)
            return false;
        std::copy_n(pData, pSize, Ram() + pAddress);
        return true;
    }

    bool Upload(size_t pFirst, size_t pEnd, size_t& pAddress) {
        for (auto rom = pFirst; rom < pEnd;) {
            const auto* record = mResources.Read(rom, 4);
            if (!record)
                return false;
            const uint8 type = record[0];
            const uint8 index = record[1];
            const size_t size = readLE<uint16>(record + 2);
            rom += 4;
            if (rom > pEnd || size > pEnd - rom)
                return false;
            const auto* data = mResources.Read(rom, size);
            if (!data)
                return false;
            rom += size;
            if (type == 2) {
                // Instrument fields are stored column-wise for the SPC driver.
                if (size != 18 || index >= 128)
                    return false;
                for (size_t field = 0; field < size; ++field)
                    Ram()[0x15f9 + field * 128 + index] = data[field];
                continue;
            }
            if (type > 3 || !CopyToRam(pAddress, data, size))
                return false;
            if (type == 0 && index < 128) {
                Ram()[0x14f9 + index] = static_cast<uint8>(pAddress);
                Ram()[0x1579 + index] = static_cast<uint8>(pAddress >> 8);
            } else if (type == 1 && index < 64) {
                Ram()[0x1fd9 + index] = static_cast<uint8>(pAddress);
                Ram()[0x2019 + index] = static_cast<uint8>(pAddress >> 8);
            }
            pAddress += size;
        }
        return true;
    }

    void InitPlayback(eMusicCue pCue, size_t pSong, bool pStereo) {
        const bool hill = pCue == eMusicCue::Recruitment;
        const bool briefing = pCue == eMusicCue::Briefing;
        auto* header = mData->data();
        constexpr std::string_view signature = "SNES-SPC700 Sound File Data v0.30";
        std::copy(signature.begin(), signature.end(), header);
        header[0x21] = 0x1a;
        header[0x22] = 0x1a;
        header[0x23] = 0x1b; // No ID666 tags.
        header[0x24] = 30;
        // Resume at the audio driver's command poll with its idle stack.
        PutWord(header + 0x25, hill ? 0x05b1 : 0x05bb);
        header[0x28] = 0xff;
        header[0x2a] = 1;
        header[0x2b] = 0xfb;

        auto* ram = Ram();
        PutWord(ram + 0x1fc, 0x07ae);
        PutWord(ram + 0x1fe, 0x029a);
        PutWord(ram + 0x27, static_cast<uint16>(pSong));
        ram[0x12] = hill ? 0x54 : 0xc6;
        ram[0x13] = hill ? 0x06 : 0x3b;
        std::fill_n(ram + 0x18, 3, 127);
        ram[0x29] = hill ? 0x3c : 0x41;
        ram[0x2b] = hill ? 0x53 : 0x8a;
        ram[0x50] = 1;
        ram[0x51] = pStereo ? 1 : 0; // Cartridge driver's stereo panning switch.
        ram[0x57] = 2;
        ram[0x58] = 0xfe;
        ram[0x59] = hill ? 0x3c : 0x42;
        ram[0xf1] = 3; // Enable both music timers.
        ram[0xf4] = hill ? 0x89 : 0x09;
        // Result cues begin on the combat timer and then set their own tempo.
        ram[0xfa] = GetSongBank(pCue).first && !hill ? 0x43 : hill ? 0x70 : 0x53;
        ram[0xfb] = 0x50;
        if (hill || briefing) {
            ram[0x1229] = 0xb0;
            ram[0x122a] = 0x84;
            ram[0x1f14] = hill ? 6 : 0;
        }

        auto* dsp = mData->data() + SpcRegisters;
        dsp[0x0c] = 127;
        dsp[0x1c] = 127;
        dsp[0x5d] = 1; // Sample directory page.
        dsp[0x6d] = 255;
        for (unsigned voice = 0; voice < 8; ++voice)
            dsp[voice * 16 + 4] = static_cast<uint8>(voice);
    }

public:
    explicit SpcImage(const cResources_SNES& pResources) : mResources(pResources) {}

    bool LoadDriverAndWaves(size_t& pAddress) {
        const auto* driver = mResources.Read(CartridgeDriver, 4);
        if (!driver)
            return false;
        const size_t length = readLE<uint16>(driver);
        if (!CopyToRam(readLE<uint16>(driver + 2), mResources.Read(CartridgeDriver + 4, length), length))
            return false;
        std::fill_n(Ram() + 0x1e79, 128, 255);

        pAddress = WaveBank;
        return Upload(0x120000, 0x12a7cc, pAddress);
    }

    tSharedBuffer BuildMusic(eMusicCue pCue, bool pStereo) {
        size_t address;
        if (!LoadDriverAndWaves(address))
            return {};
        size_t song = address;
        if (!Upload(0x12e968, 0x12f912, address) ||
            !Upload(0x12f914, 0x1303b2, address) ||
            !Upload(0x1303b4, 0x130ddc, address) ||
            !Upload(0x130dde, 0x131014, address))
            return {};

        if (const auto bank = GetSongBank(pCue); bank.first) {
            // The cartridge resets the upload pointer before loading a scene bank.
            address = WaveBank;
            song = address;
            if (!Upload(bank.first, bank.end, address))
                return {};
            if ((pCue == eMusicCue::Recruitment || pCue == eMusicCue::Briefing) &&
                (!Upload(0x12a7ce, 0x12b2ce, address) || !Upload(0x12b2d0, 0x12bdd0, address)))
                return {};
        }
        InitPlayback(pCue, song, pStereo);
        return std::move(mData);
    }

    tSharedBuffer BuildEffect(uint8 pInstrument, uint8 pNote, uint8 pVoice) {
        if (pVoice >= 16)
            return {};
        size_t address;
        if (!LoadDriverAndWaves(address))
            return {};
        InitPlayback(eMusicCue::None, 0, false);
        auto* ram = Ram();
        ram[0x4f] = pVoice; // Voice selected by the cartridge's command 0x0d.
        ram[0x14c9 + pVoice] = 0x40; // Leave headroom for mixing simultaneous effects.
        ram[0xf4] = 0x0c;  // Play a note independently of the song sequencer.
        ram[0xf5] = pInstrument;
        ram[0xf6] = pNote;
        ram[0xf7] = 0x7f;
        return std::move(mData);
    }
};

} // namespace

tSharedBuffer LoadSNESMusic(const cResources_SNES& pResources, eMusicCue pCue, bool pStereo) {
    if (!IsTitleMusic(pCue) && pCue != eMusicCue::Menu && !GetSongBank(pCue).first)
        return {};
    return SpcImage(pResources).BuildMusic(pCue, pStereo);
}

tSharedBuffer LoadSNESEffect(const cResources_SNES& pResources, uint8 pInstrument, uint8 pNote, uint8 pVoice) {
    return SpcImage(pResources).BuildEffect(pInstrument, pNote, pVoice);
}
#endif
