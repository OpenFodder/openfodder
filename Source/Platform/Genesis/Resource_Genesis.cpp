#include "stdafx.hpp"
#include "Resource_Genesis.hpp"
#include "FileSystem.hpp"
#include "MapTileDrawing.hpp"
#include <charconv>

namespace {

constexpr size_t RomSize = 0x200000;
constexpr size_t PhaseDirectory = 0x1a8d0;
constexpr size_t MapBlocks = 0x674d0;
constexpr size_t SpriteLists = 0x6c14c;
constexpr size_t PhaseCount = 72;
constexpr size_t SpriteBytes = 10;
constexpr size_t JungleSub1First = MapTileRuleCount;
constexpr size_t JungleSub1Offset = JungleSub1First - MapSubBankFirstTile;
constexpr uint16 CartridgeTileMask = 0x03ff;
constexpr const char* TileStems[] = {"jun", "des", "ice", "mor", "int"};

uint16 ConvertTile(uint16 pTile, bool pJungleSub1) {
    if (pJungleSub1 && (pTile & CartridgeTileMask) >= JungleSub1First)
        return pTile - JungleSub1Offset;
    return pTile;
}

} // namespace

bool cResources_Genesis::Locate(const sFodderParameters& pParams) {
    const auto& release = Version();
    const auto& cartridge = release.mFiles.front();
    const auto path = pParams.mGenesisRom.empty()
        ? g_ResourceMan->GetGlobalDataFilePath(release.mDataPath + "/" + cartridge.mName)
        : FileSystem::Resolve(pParams.mGenesisRom).u8string();
    mRom.reset();
    if (!path.empty()) {
        auto rom = g_ResourceMan->FileRead(path);
        if (rom->size() == RomSize && cartridge.MatchesChecksum(cResourceMan::BufferMD5(rom->data(), rom->size()))) {
            mRom = std::move(rom);
            return true;
        }
    }

    if (!pParams.mGenesisRom.empty() || pParams.mDefaultPlatform == ePlatform::Genesis)
        g_Debugger->Error("Cannon Fodder Genesis ROM missing or unsupported. Put Cannon Fodder (Europe).gen in Data/Genesis or pass --genesis-rom PATH.");
    return false;
}

const uint8* cResources_Genesis::Read(size_t pOffset, size_t pBytes) const {
    if (!mRom || pOffset > mRom->size() || pBytes > mRom->size() - pOffset)
        return nullptr;
    return mRom->data() + pOffset;
}

size_t cResources_Genesis::ReadPointer(size_t pOffset) const {
    const auto* value = Read(pOffset, 4);
    return value ? readBEDWord(value) : RomSize;
}

int cResources_Genesis::TerrainIndex(eTileTypes pType) {
    switch (pType) {
    case eTileTypes_Jungle: return 0;
    case eTileTypes_Desert: return 1;
    case eTileTypes_Ice: return 2;
    case eTileTypes_Moors: return 3;
    case eTileTypes_Int: return 4;
    default: return -1;
    }
}

tSharedBuffer cResources_Genesis::fileGet(const std::string& pName) const {
    auto output = std::make_shared<std::vector<uint8>>();
    auto name = pName;
    std::transform(name.begin(), name.end(), name.begin(), [](unsigned char ch) { return std::tolower(ch); });
    if (name.size() != 11)
        return output;
    const auto stem = std::find_if(std::begin(TileStems), std::end(TileStems),
        [&](const char* pStem) { return name.compare(0, 3, pStem) == 0; });
    if (stem == std::end(TileStems))
        return output;
    const size_t terrain = stem - std::begin(TileStems);

    const auto bank = name.substr(3, 4);
    const bool jungleSub1 = terrain == 0 && bank == "sub1";
    if (bank != "base" && bank != "sub0" && !jungleSub1)
        return output;
    const size_t first = bank == "base" ? 0 : jungleSub1 ? JungleSub1First : MapSubBankFirstTile;
    const size_t count = bank == "base" ? MapSubBankFirstTile : MapTileRuleCount - MapSubBankFirstTile;

    const auto extension = name.substr(7);
    size_t table = 0;
    size_t stride = 2;
    if (extension == ".hit")
        table = 0x4214;
    else if (extension == ".swp")
        table = 0x41ec;
    else if (extension == ".bht") {
        table = 0x4228;
        stride = 8;
    } else
        return output;

    if (const auto* data = Read(ReadPointer(table + terrain * 4) + first * stride, count * stride)) {
        output->assign(data, data + count * stride);
        if (jungleSub1 && extension == ".swp") {
            for (size_t i = 0; i < count; ++i) {
                auto* word = output->data() + i * 2;
                const auto tile = readBEWord(word);
                if (tile != 0xffff)
                    writeBEWord(word, ConvertTile(tile, true));
            }
        }
    }
    return output;
}

std::shared_ptr<cMapData> cResources_Genesis::LoadRetailPhase(const cCampaign&, const std::string& pName) const {
    if (!mRom || pName.size() < 5 || !FileSystem::Equal(pName.substr(0, 4), "mapm"))
        return {};
    size_t phase = 0;
    const auto* end = pName.data() + pName.size();
    const auto parsed = std::from_chars(pName.data() + 4, end, phase);
    if (parsed.ec != std::errc{} || parsed.ptr != end || phase < 1 || phase > PhaseCount)
        return {};

    const auto* entry = Read(PhaseDirectory + (phase - 1) * 10, 10);
    const auto terrain = readBEWord(entry);
    const auto width = readBEWord(entry + 2);
    const auto height = readBEWord(entry + 4);
    const auto block = readBEWord(entry + 6);
    const auto offset = readBEWord(entry + 8);
    const size_t cells = size_t(width) * height;
    if (terrain >= std::size(TileStems) || !cells || block % 4 || block / 4 >= 20)
        return {};
    const auto* tiles = Read(ReadPointer(MapBlocks + block) + offset, cells * 2);
    const size_t spriteStart = ReadPointer(SpriteLists + (phase - 1) * 4);
    const size_t spriteEnd = ReadPointer(SpriteLists + phase * 4);
    if (!tiles || spriteEnd <= spriteStart || (spriteEnd - spriteStart) % SpriteBytes)
        return {};
    const auto* spriteData = Read(spriteStart, spriteEnd - spriteStart);
    if (!spriteData)
        return {};

    // Three jungle phases use the second sub-bank, stored at IDs 400-559.
    // Each phase uses a single sub-bank, so move it to the usual engine slot.
    bool jungleSub1 = false;
    if (terrain == 0) {
        for (size_t i = 0; i < cells; ++i) {
            if ((((tiles[i] << 8) | tiles[cells + i]) & CartridgeTileMask) >= JungleSub1First) {
                jungleSub1 = true;
                break;
            }
        }
    }

    auto map = std::make_shared<std::vector<uint8>>(MapTileDrawing::MapHeaderBytes + cells * 2);
    const std::string stem = TileStems[terrain];
    const auto base = stem + "base.blk";
    const auto sub = stem + (jungleSub1 ? "sub1.blk" : "sub0.blk");
    std::copy(base.begin(), base.end(), map->begin());
    std::copy(sub.begin(), sub.end(), map->begin() + 16);
    writeBEWord(map->data() + 0x54, width);
    writeBEWord(map->data() + 0x56, height);
    for (size_t i = 0; i < cells; ++i) {
        const uint16 tile = (uint16(tiles[i]) << 8) | tiles[cells + i];
        writeBEWord(map->data() + MapTileDrawing::MapHeaderBytes + i * 2, ConvertTile(tile, jungleSub1));
    }

    auto sprites = std::make_shared<std::vector<uint8>>(spriteData, spriteData + spriteEnd - spriteStart);
    return std::make_shared<cOriginalMap>(std::move(map), std::move(sprites), false);
}
