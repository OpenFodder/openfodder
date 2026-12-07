#include "stdafx.hpp"
#include "Resource_SNES.hpp"
#include "FileSystem.hpp"
#include "MapTileDrawing.hpp"
#include <charconv>

namespace {

constexpr size_t RomSize = 0x180000;
constexpr size_t PhaseDirectory = 0x930d;
constexpr size_t SpriteLists = 0x9bdd;
constexpr size_t MapBlockDirectory = 0x989d;
constexpr size_t TerrainBlockDirectory = 0x985a;
constexpr size_t TerrainRules = 0x2095e;
constexpr size_t TerrainRulesSize = MapTileRuleCount * (2 + 8 + 2);
constexpr size_t PhaseCount = 72;
constexpr size_t PhaseEntrySize = 10;

constexpr const char* TileStems[] = { "des", "ice", "int", "jun", "mor", "jun" };

class BitReader {
    const uint8* mInput;
    size_t mRemaining;
    uint32 mBuffer = 0;
    unsigned mBits = 0;

public:
    BitReader(const uint8* pInput, size_t pSize) : mInput(pInput), mRemaining(pSize) {}

    bool Read(unsigned pBitCount, size_t& pValue) {
        while (mBits < pBitCount) {
            if (!mRemaining)
                return false;
            mBuffer = (mBuffer << 8) | *mInput++;
            --mRemaining;
            mBits += 8;
        }
        mBits -= pBitCount;
        pValue = (mBuffer >> mBits) & ((1u << pBitCount) - 1u);
        return true;
    }
};

tSharedBuffer Decompress(const uint8* pBlock, size_t pBytes, size_t pOutputLimit) {
    if (!pBlock || pBytes < 4)
        return {};
    const size_t size = readBEDWord(pBlock);
    if (!size || size > pOutputLimit)
        return {};

    auto output = std::make_shared<std::vector<uint8>>();
    output->reserve(size);
    BitReader bits(pBlock + 4, pBytes - 4);
    unsigned lengthBits = 4;
    unsigned distanceBits = 1;
    while (output->size() < size) {
        size_t command;
        if (!bits.Read(1, command))
            return {};
        if (command) {
            size_t length, distance;
            if (!bits.Read(lengthBits, length) || !bits.Read(distanceBits, distance))
                return {};
            if (distance >= output->size() || length >= size - output->size())
                return {};
            const size_t mask = size_t{3} << (lengthBits - 2);
            if ((length & mask) == mask && lengthBits < 14)
                ++lengthBits;
            else if (!(length & mask) && lengthBits > 4)
                --lengthBits;
            for (size_t i = 0; i <= length; ++i)
                output->push_back((*output)[output->size() - distance - 1]);
        } else {
            size_t value;
            if (!bits.Read(8, value))
                return {};
            output->push_back(static_cast<uint8>(value));
        }
        if (distanceBits < 14 && (output->size() & (size_t{1} << distanceBits)))
            ++distanceBits;
    }
    return output;
}

} // namespace

SDL_Scancode cResources_SNES::ControlSettings::MapKey(SDL_Scancode pKey) const {
    if (pKey == mMap)
        return SDL_SCANCODE_M;
    if (pKey == mWeapon)
        return SDL_SCANCODE_SPACE;
    if (pKey == SDL_SCANCODE_M || pKey == SDL_SCANCODE_SPACE)
        return SDL_SCANCODE_UNKNOWN;
    return pKey;
}

bool cResources_SNES::Locate(const sFodderParameters& pParams) {
    const auto& release = Version();
    mRom.reset();
    mHeader = 0;
    mMapBlocks.fill(nullptr);

    const auto& cartridge = release.mFiles.front();
    const auto path = pParams.mSNESRom.empty()
        ? g_ResourceMan->GetGlobalDataFilePath(release.mDataPath + "/" + cartridge.mName)
        : FileSystem::Resolve(pParams.mSNESRom).u8string();
    if (!path.empty()) {
        auto rom = g_ResourceMan->FileRead(path);
        const size_t header = rom->size() == RomSize + 512 ? 512 : 0;
        if (rom->size() == RomSize + header &&
            cartridge.MatchesChecksum(cResourceMan::BufferMD5(rom->data() + header, RomSize))) {
            mRom = std::move(rom);
            mHeader = header;
            return true;
        }
    }
    if (!pParams.mSNESRom.empty() || pParams.mDefaultPlatform == ePlatform::SNES)
        g_Debugger->Error("Cannon Fodder SNES ROM missing or unsupported. Use the European revision 0 ROM in Data/SNES or pass --snes-rom PATH.");
    return false;
}

const uint8* cResources_SNES::Read(size_t pOffset, size_t pBytes) const {
    if (!mRom || pOffset > RomSize || pBytes > RomSize - pOffset)
        return nullptr;
    return mRom->data() + mHeader + pOffset;
}

uint16 cResources_SNES::ReadWord(size_t pOffset) const {
    const auto* value = Read(pOffset, 2);
    return value ? readLE<uint16>(value) : 0;
}

size_t cResources_SNES::ReadLoROMOffset(size_t pPointer) const {
    const auto* address = Read(pPointer, 3);
    if (!address || address[1] < 0x80)
        return RomSize;
    return size_t(address[2] & 0x7f) * 0x8000 + ((address[1] & 0x7f) << 8) + address[0];
}

int cResources_SNES::TerrainIndex(eTileTypes pType, eTileSub pSub) {
    switch (pType) {
    case eTileTypes_Desert: return 0;
    case eTileTypes_Ice: return 1;
    case eTileTypes_Int: return 2;
    case eTileTypes_Jungle: return pSub == eTileSub_1 ? 5 : 3;
    case eTileTypes_Moors: return 4;
    default: return -1;
    }
}

tSharedBuffer cResources_SNES::fileGet(const std::string& pName) const {
    auto output = std::make_shared<std::vector<uint8>>();
    if (pName.size() != 11)
        return output;

    const auto stem = pName.substr(0, 3);
    const auto terrainStem = std::find_if(std::begin(TileStems), std::end(TileStems),
        [&](const char* candidate) { return FileSystem::Equal(stem, candidate); });
    if (terrainStem == std::end(TileStems))
        return output;

    const auto bank = pName.substr(3, 4);
    const bool base = FileSystem::Equal(bank, "base");
    const bool sub1 = FileSystem::Equal(bank, "sub1");
    if ((!base && !sub1 && !FileSystem::Equal(bank, "sub0")) ||
        (sub1 && !FileSystem::Equal(stem, "jun")))
        return output;

    // Both jungle variants share the base bank. Only sub1 uses the second jungle table.
    const size_t terrain = sub1 ? TerrainIndex(eTileTypes_Jungle, eTileSub_1) : terrainStem - std::begin(TileStems);
    const size_t first = base ? 0 : MapSubBankFirstTile;
    const size_t count = base ? MapSubBankFirstTile : MapTileRuleCount - MapSubBankFirstTile;
    const auto extension = pName.substr(7);
    size_t offset = 0;
    size_t stride = 2;
    if (FileSystem::Equal(extension, ".bht")) {
        offset = MapTileRuleCount * 2;
        stride = 8;
    } else if (FileSystem::Equal(extension, ".swp")) {
        offset = MapTileRuleCount * (2 + 8);
    } else if (!FileSystem::Equal(extension, ".hit")) {
        return output;
    }

    if (const auto* data = Read(TerrainRules + terrain * TerrainRulesSize + offset + first * stride, count * stride))
        output->assign(data, data + count * stride);
    return output;
}

tSharedBuffer cResources_SNES::LoadTerrainTiles(size_t pTerrain) const {
    if (pTerrain >= std::size(TileStems))
        return {};
    const auto offset = ReadLoROMOffset(TerrainBlockDirectory + pTerrain * 3);
    return Decompress(Read(offset, 4), offset < RomSize ? RomSize - offset : 0, 1600 * 32);
}

std::shared_ptr<cMapData> cResources_SNES::LoadRetailPhase(const cCampaign&, const std::string& pName) const {
    if (!mRom || pName.size() < 5 || !FileSystem::Equal(pName.substr(0, 4), "mapm"))
        return {};
    size_t phase = 0;
    const auto* end = pName.data() + pName.size();
    const auto result = std::from_chars(pName.data() + 4, end, phase);
    if (result.ec != std::errc{} || result.ptr != end || phase < 1 || phase > PhaseCount)
        return {};

    const size_t entry = PhaseDirectory + (phase - 1) * PhaseEntrySize;
    const auto width = ReadWord(entry);
    const auto height = ReadWord(entry + 2);
    const auto terrain = ReadWord(entry + 4);
    const auto blockIndex = ReadWord(entry + 6);
    const auto mapOffset = ReadWord(entry + 8);
    const size_t cells = size_t(width) * height;
    if (!cells || terrain >= std::size(TileStems) || blockIndex >= mMapBlocks.size())
        return {};

    auto& block = mMapBlocks[blockIndex];
    if (!block) {
        const auto offset = ReadLoROMOffset(MapBlockDirectory + blockIndex * 3);
        block = Decompress(Read(offset, 4), offset < RomSize ? RomSize - offset : 0, 0x4000);
    }
    if (!block || mapOffset > block->size() || cells > (block->size() - mapOffset) / 2)
        return {};

    size_t spriteOffset = SpriteLists;
    uint16 spriteCount = 0;
    for (size_t i = 0; i < phase; ++i) {
        const auto* count = Read(spriteOffset, 2);
        if (!count)
            return {};
        spriteCount = readLE<uint16>(count);
        spriteOffset += 2;
        if (i + 1 < phase)
            spriteOffset += size_t(spriteCount) * 6;
    }
    const uint8* sourceSprites = Read(spriteOffset, size_t(spriteCount) * 6);
    if (!sourceSprites || !spriteCount)
        return {};

    constexpr size_t header = MapTileDrawing::MapHeaderBytes;
    auto map = std::make_shared<std::vector<uint8>>(header + cells * 2);
    const std::string stem = TileStems[terrain];
    const std::string base = stem + "base.blk";
    const std::string sub = stem + (terrain == 5 ? "sub1.blk" : "sub0.blk");
    std::copy(base.begin(), base.end(), map->begin());
    std::copy(sub.begin(), sub.end(), map->begin() + 16);
    writeBEWord(map->data() + 0x54, width);
    writeBEWord(map->data() + 0x56, height);

    // The cartridge groups the high and low bytes of the map into separate planes.
    const uint8* tiles = block->data() + mapOffset;
    for (size_t i = 0; i < cells; ++i) {
        (*map)[header + i * 2] = tiles[i];
        (*map)[header + i * 2 + 1] = tiles[cells + i];
    }

    auto sprites = std::make_shared<std::vector<uint8>>(size_t(spriteCount) * 10);
    for (size_t i = 0; i < spriteCount; ++i) {
        auto* sprite = sprites->data() + i * 10;
        writeBEWord(sprite, 0x7c);
        for (size_t field = 0; field < 3; ++field)
            writeBEWord(sprite + 4 + 2 * field, readLE<uint16>(sourceSprites + i * 6 + field * 2));
    }
    return std::make_shared<cOriginalMap>(std::move(map), std::move(sprites), false);
}
