#pragma once

namespace MapTileDrawing {

constexpr int TileSize = 16;
constexpr int TileEntryBytes = sizeof(uint16);
constexpr int MapHeaderBytes = 0x60;

enum class Pass { Viewport, Overview };

struct Region {
	const std::vector<uint8>& mMap;
	int64 mFirstTileOffset;
	int mMapColumns;
	int mColumns;
	int mRows;
	cPosition mCrop;
	cPosition mDestination;
};

template<class DrawTile>
void DrawTiles(const Region& pRegion, cSurface& pSurface, DrawTile pDrawTile) {
	const auto& map = pRegion.mMap;
	const auto mapSize = static_cast<int64>(map.size());
	const int64 mapStride = static_cast<int64>(pRegion.mMapColumns) * TileEntryBytes;
	const int surfaceStride = static_cast<int>(pSurface.GetWidth());
	int64 mapRow = pRegion.mFirstTileOffset;
	size_t surfaceRow = static_cast<size_t>(pRegion.mDestination.mY) * surfaceStride + pRegion.mDestination.mX;

	for (int row = 0; row < pRegion.mRows; ++row) {
		const int top = row == 0 ? pRegion.mCrop.mY : 0;
		// A row starting before the map is blank, even if later columns would reach it.
		if (mapRow >= 0 && mapRow + TileEntryBytes <= mapSize) {
			int64 mapOffset = mapRow;
			uint8* destination = pSurface.GetSurfaceBuffer() + surfaceRow;
			for (int column = 0; column < pRegion.mColumns && mapOffset + TileEntryBytes <= mapSize; ++column) {
				const int left = column == 0 ? pRegion.mCrop.mX : 0;
				const uint8* entry = map.data() + mapOffset;
				const uint16 tile = (entry[0] | (entry[1] << 8)) & 0x1FF;
				pDrawTile(tile, destination, surfaceStride, left, top);
				mapOffset += TileEntryBytes;
				destination += TileSize - left;
			}
		}

		surfaceRow += surfaceStride * (TileSize - top);
		mapRow += mapStride;
	}
}

inline void DrawIndexedTiles(const Region& region, cSurface& surface, Pass pass,
                             const std::vector<uint8>& tiles) {
    DrawTiles(region, surface, [&](uint16 tile, uint8* destination, int stride, int left, int top) {
        if (tile >= tiles.size() / (TileSize * TileSize)) {
            if (pass == Pass::Overview)
                return;
            tile = 0;
        }

        const uint8* source = tiles.data() + tile * TileSize * TileSize + top * TileSize + left;
        for (int row = top; row < TileSize; ++row) {
            std::copy_n(source, TileSize - left, destination);
            source += TileSize;
            destination += stride;
        }
    });
}

} // namespace MapTileDrawing
