#pragma once

#include <atomic>

class cResources_Genesis;

// Runs the cartridge's sound driver and records its YM2612 and PSG writes.
tSharedBuffer RecordGenesisSequence(const cResources_Genesis& pResources, uint8 pSequence, unsigned pSeconds,
                                    const std::atomic_bool* pCancel = nullptr);
