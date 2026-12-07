#pragma once

namespace ILBM {

enum class PalettePrecision { Amiga, Full };

bool IsForm(const std::vector<uint8>& pFile);
sImage Decode(const std::vector<uint8>& pFile, PalettePrecision pPrecision = PalettePrecision::Amiga);

} // namespace ILBM
