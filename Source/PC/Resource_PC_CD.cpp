/*
 *  Open Fodder
 *  ---------------
 *
 *  Copyright (C) 2008-2026 Open Fodder
 *
 *  This program is free software; you can redistribute it and/or modify
 *  it under the terms of the GNU General Public License as published by
 *  the Free Software Foundation; either version 3 of the License, or
 *  (at your option) any later version.
 *
 *  This program is distributed in the hope that it will be useful,
 *  but WITHOUT ANY WARRANTY; without even the implied warranty of
 *  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 *  GNU General Public License for more details.
 *
 *  You should have received a copy of the GNU General Public License along
 *  with this program; if not, write to the Free Software Foundation, Inc.,
 *  51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
 *
 */

#include "stdafx.hpp"

#include <algorithm>
#include <array>
#include <cctype>
#include <string_view>

namespace {

template <typename T>
T ReadLittleEndian(const uint8* pBytes) {
    uint32 value = 0;
    for (size_t i = 0; i < sizeof(T); ++i)
        value |= static_cast<uint32>(pBytes[i]) << (8 * i);
    return static_cast<T>(value);
}

std::string ArchiveName(std::string_view pName) {
    std::string name(pName);
    std::transform(name.begin(), name.end(), name.begin(), [](unsigned char c) {
        return static_cast<char>(std::tolower(c));
    });
    return name;
}

// DAT entries use adaptive Huffman symbols for literals and dictionary match lengths.
class DatDecoder {
public:
    DatDecoder(const uint8* pBegin, const uint8* pEnd) : mNextByte(pBegin), mEnd(pEnd) {
        for (int symbol = 0; symbol < SymbolCount; ++symbol) {
            mFrequency[symbol] = 1;
            SetChild(symbol, LeafOffset + symbol);
        }

        for (int node = SymbolCount, child = 0; node <= Root; ++node, child += 2) {
            mFrequency[node] = mFrequency[child] + mFrequency[child + 1];
            SetChild(node, child);
        }

        std::fill_n(mDictionary.begin(), DictionarySize - MaxMatchLength, ' ');
    }

    tSharedBuffer Decode(uint32 pSize) {
        auto result = std::make_shared<std::vector<uint8>>();
        const auto emit = [&](uint8 byte) {
            result->push_back(byte);
            mDictionary[mWritePosition] = byte;
            mWritePosition = (mWritePosition + 1) & DictionaryMask;
        };

        while (result->size() < pSize) {
            const int symbol = ReadSymbol();
            if (mExhausted)
                return nullptr;

            if (symbol < LiteralCount) {
                emit(static_cast<uint8>(symbol));
                continue;
            }

            const int length = symbol - LiteralCount + MinMatchLength;
            const int distance = ReadDistance();
            if (mExhausted || distance == 0 || static_cast<size_t>(length) > pSize - result->size())
                return nullptr;

            int source = (mWritePosition - distance + DictionarySize) & DictionaryMask;
            for (int i = 0; i < length; ++i) {
                emit(mDictionary[source]);
                source = (source + 1) & DictionaryMask;
            }
        }
        return result;
    }

private:
    static constexpr int DictionarySize = 4096;
    static constexpr int DictionaryMask = DictionarySize - 1;
    static constexpr int MinMatchLength = 3;
    static constexpr int MaxMatchLength = 60;
    static constexpr int LiteralCount = 256;
    static constexpr int SymbolCount = LiteralCount + MaxMatchLength - MinMatchLength + 1;
    static constexpr int LeafOffset = 2 * SymbolCount - 1;
    static constexpr int Root = LeafOffset - 1;
    static constexpr int RebuildFrequency = 0x8000;

    const uint8* mNextByte;
    const uint8* mEnd;
    unsigned mBits = 0;
    int mBitsLeft = 0;
    bool mExhausted = false;
    int mWritePosition = DictionarySize - MaxMatchLength;
    std::array<uint8, DictionarySize> mDictionary{};
    std::array<int, LeafOffset> mFrequency{};
    std::array<int, LeafOffset> mChild{};
    std::array<int, LeafOffset + SymbolCount> mParent{};

    int ReadBit() {
        if (mBitsLeft == 0) {
            if (mNextByte == mEnd) {
                mExhausted = true;
                return 0;
            }
            mBits = *mNextByte++;
            mBitsLeft = 8;
        }
        return (mBits >> --mBitsLeft) & 1;
    }

    int ReadDistance() {
        // The canonical prefix encodes six high bits, followed by six raw bits.
        constexpr int codesByLength[] = {1, 3, 8, 12, 24, 16};
        int code = ReadBit();
        code = (code << 1) | ReadBit();
        int firstCode = 0;
        int firstValue = 0;
        for (const int count : codesByLength) {
            code = (code << 1) | ReadBit();
            if (code - firstCode < count) {
                int distance = firstValue + code - firstCode;
                for (int bit = 0; bit < 6; ++bit)
                    distance = (distance << 1) | ReadBit();
                return distance + 1;
            }
            firstCode = (firstCode + count) << 1;
            firstValue += count;
        }
        return 0;
    }

    int ReadSymbol() {
        int child = mChild[Root];
        while (child < LeafOffset)
            child = mChild[child + ReadBit()];

        if (mExhausted)
            return 0;

        if (mFrequency[Root] == RebuildFrequency)
            RebuildTree();

        int node = mParent[child];
        do {
            const int frequency = ++mFrequency[node];
            int last = node;
            while (last < Root && mFrequency[last + 1] < frequency)
                ++last;

            if (last != node) {
                std::swap(mFrequency[node], mFrequency[last]);
                const int oldChild = mChild[node];
                SetChild(node, mChild[last]);
                SetChild(last, oldChild);
            }
            node = mParent[last];
        } while (node != 0);

        return child - LeafOffset;
    }

    void SetChild(int pNode, int pChild) {
        mChild[pNode] = pChild;
        mParent[pChild] = pNode;
        if (pChild < LeafOffset)
            mParent[pChild + 1] = pNode;
    }

    void RebuildTree() {
        // Halve leaf frequencies, then merge neighboring nodes in frequency order.
        int leaves = 0;
        for (int node = 0; node <= Root; ++node) {
            if (mChild[node] >= LeafOffset) {
                mFrequency[leaves] = (mFrequency[node] + 1) / 2;
                mChild[leaves++] = mChild[node];
            }
        }

        for (int node = leaves, child = 0; node <= Root; ++node, child += 2) {
            const int frequency = mFrequency[child] + mFrequency[child + 1];
            const auto end = mFrequency.begin() + node;
            const auto insertion = std::upper_bound(mFrequency.begin() + child + 2, end, frequency);
            const auto index = insertion - mFrequency.begin();
            std::move_backward(insertion, end, end + 1);
            std::move_backward(mChild.begin() + index, mChild.begin() + node, mChild.begin() + node + 1);
            mFrequency[index] = frequency;
            mChild[index] = child;
        }

        for (int node = 0; node <= Root; ++node)
            SetChild(node, mChild[node]);
    }
};

} // namespace

cResource_PC_CD::cResource_PC_CD(const std::string& pDataFile)
    : mData(g_ResourceMan->FileRead(g_Fodder->mVersionCurrent->getDataFilePath(pDataFile))) {
    if (!LoadDirectory()) {
        mFiles.clear();
        g_Debugger->Error("Could not read DAT archive " + pDataFile);
    }
}

bool cResource_PC_CD::LoadDirectory() {
    constexpr size_t HeaderSize = 4;
    constexpr size_t EntryFieldsSize = 2 * sizeof(uint32);
    if (!mData || mData->size() < HeaderSize)
        return false;

    const auto* data = mData->data();
    const size_t directoryEnd = ReadLittleEndian<uint16>(data);
    if (directoryEnd < HeaderSize || directoryEnd > mData->size())
        return false;

    for (size_t cursor = HeaderSize; cursor < directoryEnd;) {
        const size_t nameLength = data[cursor++];
        if (nameLength + EntryFieldsSize > directoryEnd - cursor)
            return false;

        auto name = ArchiveName(std::string_view(reinterpret_cast<const char*>(data + cursor), nameLength));
        cursor += nameLength;
        const auto offset = ReadLittleEndian<uint32>(data + cursor);
        const auto packedSize = ReadLittleEndian<uint32>(data + cursor + sizeof(uint32));
        cursor += EntryFieldsSize;

        if (offset < directoryEnd || offset > mData->size() || packedSize > mData->size() - offset)
            return false;

        mFiles.emplace_back(std::move(name), offset, packedSize);
    }
    return true;
}

tSharedBuffer cResource_PC_CD::fileGet(std::string pFilename) {
    auto local = cResources::fileGet(pFilename);
    if (!local->empty())
        return local;

    if (auto archived = FindPackFile(pFilename))
        return archived;

    g_Debugger->Error("Could not load " + pFilename + " from DAT archive");
    std::exit(1);
}

tSharedBuffer cResource_PC_CD::FindPackFile(const std::string& pFilename) const {
    const auto name = ArchiveName(pFilename);
    const auto entry = std::find_if(mFiles.begin(), mFiles.end(), [&](const auto& file) {
        return file.mName == name;
    });
    if (entry == mFiles.end() || entry->mSize < sizeof(uint32))
        return nullptr;

    const auto* data = mData->data() + entry->mAddressStart;
    const auto size = ReadLittleEndian<uint32>(data);
    const auto* compressed = data + sizeof(uint32);
    if (auto result = DatDecoder(compressed, data + entry->mSize).Decode(size))
        return result;

    // The DOS CF2 release has a truncated JUNSUB1.BLK. The original loader
    // continued into the next entry. Preserve its output for this disk layout.
    constexpr size_t Cf2JungleLegacySpan = 10586;
    if (name == "junsub1.blk" && entry->mAddressStart == 568684 &&
        entry->mSize == 4084 && size == 14118 &&
        Cf2JungleLegacySpan <= mData->size() - entry->mAddressStart)
        return DatDecoder(compressed, data + Cf2JungleLegacySpan).Decode(size);

    return nullptr;
}

void cResource_PC_CD::ExtractFiles() {
    for (const auto& file : mFiles)
        fileGet(file.mName);
}
