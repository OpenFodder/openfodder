#include "stdafx.hpp"

#if defined(OPENFODDER_HAVE_GME) && !defined(OPENFODDER_NO_MIXER)
#include "Music_Genesis.hpp"
#include "Resource_Genesis.hpp"

extern "C" {
#include <z80.h>
}

namespace {

constexpr uint32 PalMasterClock = 53203424;
constexpr uint32 Z80Clock = PalMasterClock / 15;
constexpr uint32 FmClock = PalMasterClock / 7;
constexpr uint32 VgmRate = 44100;
constexpr uint32 PalFramesPerSecond = 50;
constexpr size_t DriverStart = 0x13c51e;
constexpr size_t DriverEnd = 0x13dda4;
constexpr size_t FifoWriteIndex = 0x36;
constexpr size_t Fifo = 0x1b40;

void PutLong(std::vector<uint8>& pData, size_t pOffset, uint32 pValue) {
    for (unsigned i = 0; i < 4; ++i)
        pData[pOffset + i] = static_cast<uint8>(pValue >> (i * 8));
}

struct SoundBus {
    const cResources_Genesis& mResources;
    z80 mCpu{};
    std::array<uint8, 0x2000> mRam{};
    std::array<uint8, 2> mRegister{};
    std::vector<uint8> mVgm = std::vector<uint8>(0x40);
    uint32 mSamples = 0;
    unsigned mBank = 0;
    unsigned mTimerA = 0;
    unsigned mTimerMode = 0;
    unsigned long mTimerExpires = 0;

    explicit SoundBus(const cResources_Genesis& pResources) : mResources(pResources) {}

    void WaitUntil(uint32 pSample) {
        size_t wait = pSample - mSamples;
        while (wait) {
            const auto ticks = std::min<size_t>(wait, 0xffff);
            mVgm.insert(mVgm.end(), {0x61, static_cast<uint8>(ticks), static_cast<uint8>(ticks >> 8)});
            wait -= ticks;
        }
        mSamples = pSample;
    }

    void WaitForCpu() {
        WaitUntil(static_cast<uint32>(uint64_t(mCpu.cyc) * VgmRate / Z80Clock));
    }

    void Command(std::initializer_list<uint8> pBytes) {
        auto index = mRam[FifoWriteIndex];
        for (const auto byte : pBytes) {
            mRam[Fifo + index] = byte;
            index = (index + 1) & 0x3f;
        }
        mRam[FifoWriteIndex] = index;
    }

    static uint8 Read(void* pContext, uint16 pAddress) {
        auto& bus = *static_cast<SoundBus*>(pContext);
        if (pAddress < 0x4000)
            return bus.mRam[pAddress & 0x1fff];
        if (pAddress >= 0x8000) {
            const auto* byte = bus.mResources.Read((bus.mBank << 15) + (pAddress & 0x7fff), 1);
            return byte ? *byte : 0xff;
        }
        if (pAddress == 0x4000 && (bus.mTimerMode & 0x05) == 0x05 && bus.mCpu.cyc >= bus.mTimerExpires)
            return 1;
        return 0;
    }

    static void Write(void* pContext, uint16 pAddress, uint8 pValue) {
        auto& bus = *static_cast<SoundBus*>(pContext);
        if (pAddress < 0x4000) {
            bus.mRam[pAddress & 0x1fff] = pValue;
        } else if (pAddress == 0x6000) {
            bus.mBank = (bus.mBank >> 1) | ((pValue & 1) << 8);
        } else if (pAddress == 0x7f11) {
            bus.WaitForCpu();
            bus.mVgm.insert(bus.mVgm.end(), {0x50, pValue});
        } else if (pAddress >= 0x4000 && pAddress <= 0x4003) {
            const auto port = (pAddress & 2) >> 1;
            auto& reg = bus.mRegister[port];
            if (!(pAddress & 1)) {
                reg = pValue;
                return;
            }
            if (port == 0) {
                // The cartridge polls Timer A to pace the sample player.
                switch (reg) {
                case 0x24: bus.mTimerA = (bus.mTimerA & 3) | (pValue << 2); break;
                case 0x25: bus.mTimerA = (bus.mTimerA & ~3u) | (pValue & 3); break;
                case 0x27:
                    if ((pValue & 0x10) || (!(bus.mTimerMode & 1) && (pValue & 1))) {
                        constexpr unsigned fmClocksPerTick = 72;
                        bus.mTimerExpires = bus.mCpu.cyc + (1024 - bus.mTimerA) * fmClocksPerTick * 7 / 15;
                    }
                    bus.mTimerMode = pValue;
                    break;
                }
            }
            bus.WaitForCpu();
            bus.mVgm.insert(bus.mVgm.end(), {static_cast<uint8>(0x52 + port), reg, pValue});
        }
    }
};

} // namespace

tSharedBuffer RecordGenesisSequence(const cResources_Genesis& pResources, uint8 pSequence, unsigned pSeconds,
                                    const std::atomic_bool* pCancel) {
    const auto* driver = pResources.Read(DriverStart, DriverEnd - DriverStart);
    if (!driver || !pSeconds || pSeconds > 120)
        return {};
    SoundBus bus(pResources);
    std::copy_n(driver, DriverEnd - DriverStart, bus.mRam.begin());
    z80_init(&bus.mCpu);
    bus.mCpu.userdata = &bus;
    bus.mCpu.read_byte = SoundBus::Read;
    bus.mCpu.write_byte = SoundBus::Write;
    bus.mCpu.port_in = [](z80*, uint8) { return uint8{0xff}; };
    bus.mCpu.port_out = [](z80*, uint8, uint8) {};

    // Same FIFO commands and PAL bank addresses as the cartridge boot routine.
    bus.Command({0xff, 0x0b, 0xa4, 0xdd, 0x13, 0x61, 0xee, 0x13, 0x82, 0xee, 0x13, 0x3e, 0x39, 0x14});
    const unsigned frames = pSeconds * PalFramesPerSecond;
    for (unsigned frame = 1; frame <= frames; ++frame) {
        if (pCancel && pCancel->load(std::memory_order_relaxed))
            return {};
        if (frame == 3)
            bus.Command({0xff, 0x10, pSequence});
        const auto end = uint64_t(frame) * Z80Clock / PalFramesPerSecond;
        while (bus.mCpu.cyc < end)
            z80_step(&bus.mCpu);
        z80_gen_int(&bus.mCpu, 0xff);
    }
    bus.WaitForCpu();
    bus.mVgm.push_back(0x66);
    std::copy_n("Vgm ", 4, bus.mVgm.begin());
    PutLong(bus.mVgm, 0x04, static_cast<uint32>(bus.mVgm.size() - 4));
    PutLong(bus.mVgm, 0x08, 0x150);
    PutLong(bus.mVgm, 0x0c, Z80Clock);
    PutLong(bus.mVgm, 0x18, bus.mSamples);
    PutLong(bus.mVgm, 0x24, PalFramesPerSecond);
    PutLong(bus.mVgm, 0x2c, FmClock);
    PutLong(bus.mVgm, 0x34, 0x0c);
    return std::make_shared<std::vector<uint8>>(std::move(bus.mVgm));
}
#endif
