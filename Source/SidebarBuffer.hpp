#pragma once

#include <cstddef>
#include <cstdint>
#include <vector>

class SidebarBuffer {
public:
	static constexpr int Width = 48;
	struct DrawTarget {
		std::uint8_t* mPixels = nullptr;
		std::size_t mCapacity = 0;
	};

	// Temporarily draw to the displayed buffer during a multiplayer refresh.
	class FrontDrawScope {
	public:
		~FrontDrawScope();
		FrontDrawScope(const FrontDrawScope&) = delete;
		FrontDrawScope& operator=(const FrontDrawScope&) = delete;

	private:
		friend class SidebarBuffer;
		explicit FrontDrawScope(SidebarBuffer& pSidebar);

		SidebarBuffer& mSidebar;
		bool mPreviousTarget;
	};

	void Resize(std::size_t pRows);
	void BeginRebuild();
	void PublishRebuild();
	FrontDrawScope DrawToFront();

	void ClearDrawTarget();
	void ClearFrontBytes(std::size_t pOffset, std::size_t pCount);
	const std::vector<std::uint8_t>& FrontPixels() const { return mFrontPixels; }
	DrawTarget DrawDestination(std::size_t pX, std::size_t pY);
	std::vector<std::uint8_t> CaptureFrontRows(std::size_t pRow, std::size_t pRows) const;
	void RestoreFrontRows(std::size_t pRow, const std::vector<std::uint8_t>& pPixels);

private:
	std::vector<std::uint8_t>& DrawBuffer();

	std::vector<std::uint8_t> mFrontPixels;
	std::vector<std::uint8_t> mBackPixels;
	bool mDrawToBack = false;
};
