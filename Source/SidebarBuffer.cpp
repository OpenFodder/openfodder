#include "SidebarBuffer.hpp"

#include <algorithm>

SidebarBuffer::FrontDrawScope::FrontDrawScope(SidebarBuffer& pSidebar)
	: mSidebar(pSidebar), mPreviousTarget(pSidebar.mDrawToBack) {
	mSidebar.mDrawToBack = false;
}

SidebarBuffer::FrontDrawScope::~FrontDrawScope() {
	mSidebar.mDrawToBack = mPreviousTarget;
}

void SidebarBuffer::Resize(std::size_t pRows) {
	mFrontPixels.assign(pRows * Width, 0);
	mBackPixels.assign(pRows * Width, 0);
	mDrawToBack = false;
}

void SidebarBuffer::BeginRebuild() {
	mBackPixels = mFrontPixels;
	mDrawToBack = true;
}

void SidebarBuffer::PublishRebuild() {
	mFrontPixels = mBackPixels;
	mDrawToBack = false;
}

SidebarBuffer::FrontDrawScope SidebarBuffer::DrawToFront() {
	return FrontDrawScope(*this);
}

std::vector<std::uint8_t>& SidebarBuffer::DrawBuffer() {
	return mDrawToBack ? mBackPixels : mFrontPixels;
}

void SidebarBuffer::ClearDrawTarget() {
	auto& pixels = DrawBuffer();
	std::fill(pixels.begin(), pixels.end(), 0);
}

void SidebarBuffer::ClearFrontBytes(std::size_t pOffset, std::size_t pCount) {
	if (pOffset < mFrontPixels.size())
		std::fill_n(mFrontPixels.begin() + pOffset, std::min(pCount, mFrontPixels.size() - pOffset), 0);
}

SidebarBuffer::DrawTarget SidebarBuffer::DrawDestination(std::size_t pX, std::size_t pY) {
	auto& pixels = DrawBuffer();
	if (pX >= Width || pY >= pixels.size() / Width)
		return {};
	const std::size_t offset = pY * Width + pX;
	return { pixels.data() + offset, pixels.size() - offset };
}

std::vector<std::uint8_t> SidebarBuffer::CaptureFrontRows(std::size_t pRow, std::size_t pRows) const {
	const std::size_t height = mFrontPixels.size() / Width;
	if (pRow >= height)
		return {};

	const auto start = mFrontPixels.begin() + pRow * Width;
	return { start, start + std::min(pRows, height - pRow) * Width };
}

void SidebarBuffer::RestoreFrontRows(std::size_t pRow, const std::vector<std::uint8_t>& pPixels) {
	if (pRow >= mFrontPixels.size() / Width)
		return;

	const std::size_t offset = pRow * Width;
	std::copy_n(pPixels.begin(), std::min(pPixels.size(), mFrontPixels.size() - offset), mFrontPixels.begin() + offset);
}
