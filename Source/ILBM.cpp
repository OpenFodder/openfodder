#include "stdafx.hpp"
#include "ILBM.hpp"

namespace {

bool DecodeIlbmRow(const uint8*& pInput, const uint8* pEnd, uint8* pOutput, size_t pRemaining) {
	while (pRemaining) {
		if (pInput == pEnd)
			return false;

		const auto control = static_cast<int8>(*pInput++);
		if (control == -128)
			continue;

		const bool repeat = control < 0;
		const size_t count = repeat ? 1 - control : 1 + control;
		const size_t inputBytes = repeat ? 1 : count;
		if (count > pRemaining || inputBytes > static_cast<size_t>(pEnd - pInput))
			return false;

		if (repeat)
			std::fill_n(pOutput, count, *pInput);
		else
			std::copy_n(pInput, count, pOutput);
		pInput += inputBytes;
		pOutput += count;
		pRemaining -= count;
	}
	return true;
}

bool DecodeIlbmBody(sImage& pImage, const uint8* pBody, size_t pBodySize) {
	const size_t rowBytes = ((static_cast<size_t>(pImage.mDimension.mWidth) + 15) / 16) * 2;
	const size_t height = pImage.mDimension.mHeight;
	const size_t planes = pImage.mPlanes;
	if (!rowBytes || !height || !planes || planes > 8)
		return false;

	const size_t planeBytes = rowBytes * height;
	const size_t imageBytes = planeBytes * planes;
	// A two-byte repeat packet can produce at most 128 bytes.
	if (pBodySize < (imageBytes + 63) / 64)
		return false;

	pImage.mData->resize(imageBytes);
	const uint8* end = pBody + pBodySize;
	// The file interleaves planes for each row. The renderer stores whole planes.
	for (size_t row = 0; row < height; ++row) {
		for (size_t plane = 0; plane < planes; ++plane) {
			uint8* destination = pImage.mData->data() + plane * planeBytes + row * rowBytes;
			if (!DecodeIlbmRow(pBody, end, destination, rowBytes))
				return false;
		}
	}
	return true;
}

} // namespace

bool ILBM::IsForm(const std::vector<uint8>& pFile) {
	return pFile.size() >= 4 && std::memcmp(pFile.data(), "FORM", 4) == 0;
}

sImage ILBM::Decode(const std::vector<uint8>& pFile, PalettePrecision pPrecision) {
	if (!IsForm(pFile) || pFile.size() < 12 || std::memcmp(pFile.data() + 8, "ILBM", 4) != 0)
		return {};

	const size_t formSize = readBEDWord(pFile.data() + 4);
	if (formSize < 4)
		return {};

	sImage image;
	const size_t formEnd = 8 + std::min(formSize, pFile.size() - 8);
	for (size_t offset = 12; formEnd - offset >= 8;) {
		const uint8* chunk = pFile.data() + offset;
		const size_t chunkSize = readBEDWord(chunk + 4);
		const uint8* data = chunk + 8;
		offset += 8;
		const size_t remaining = formEnd - offset;
		if (chunkSize > remaining || (chunkSize == remaining && (chunkSize & 1)))
			return {};
		offset += chunkSize + (chunkSize & 1);

		switch (readBEDWord(chunk)) {
		case 'BMHD':
			if (chunkSize < 20 || !image.mData->empty())
				return {};
			image.mDimension = { readBEWord(data), readBEWord(data + 2) };
			image.mPlanes = data[8];
			break;
		case 'BODY':
			if (!DecodeIlbmBody(image, data, chunkSize))
				return {};
			break;
		case 'CMAP':
			if (pPrecision == PalettePrecision::Full) {
				const size_t colors = std::min(chunkSize / 3, std::size(image.mPalette));
				for (size_t i = 0; i < colors; ++i) {
					image.mPalette[i].mRed = data[i * 3] >> 2;
					image.mPalette[i].mGreen = data[i * 3 + 1] >> 2;
					image.mPalette[i].mBlue = data[i * 3 + 2] >> 2;
				}
			} else {
				image.LoadAmigaRgbPalette(data, chunkSize);
			}
			break;
		}
	}
	return image;
}
