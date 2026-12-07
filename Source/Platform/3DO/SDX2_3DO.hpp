#pragma once

#include <algorithm>
#include <cstdint>

// Even codes replace the predictor. Odd codes add to the previous sample
// on the same channel.
inline int16_t DecodeThreeDOSDX2(uint8_t pEncoded, int& pPredictor) {
    const int code = pEncoded < 128 ? pEncoded : int(pEncoded) - 256;
    const int magnitude = code < 0 ? -code : code;
    const int delta = 2 * code * magnitude;
    pPredictor = std::clamp(delta + ((pEncoded & 1) ? pPredictor : 0), -32768, 32767);
    return static_cast<int16_t>(pPredictor);
}
