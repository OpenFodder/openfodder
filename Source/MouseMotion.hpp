#pragma once

#include <algorithm>
#include <cstdint>
#include <limits>
#include <mutex>

class MouseMotion {
public:
    void SetPosition(const cPosition& pPosition) {
        std::lock_guard<std::mutex> lock(mMutex);
        mPosition = pPosition;
    }

    void SetMotion(const cPosition& pPosition, const cPosition& pRelative) {
        std::lock_guard<std::mutex> lock(mMutex);
        mPosition = pPosition;
        // SDL already scales each sample using the configured mouse speed.
        // Apply only the latest sample at each cursor tick to preserve that feel.
        mRelative = pRelative;
    }

    cPosition GetPosition() const {
        std::lock_guard<std::mutex> lock(mMutex);
        return mPosition;
    }

    cPosition ConsumeRelative(std::int16_t pX, std::int16_t pY) {
        std::lock_guard<std::mutex> lock(mMutex);
        constexpr auto minimum = std::numeric_limits<std::int16_t>::min();
        constexpr auto maximum = std::numeric_limits<std::int16_t>::max();
        cPosition position;
        position.mX = static_cast<int>(std::clamp<std::int64_t>(pX + std::int64_t{mRelative.mX}, minimum, maximum));
        position.mY = static_cast<int>(std::clamp<std::int64_t>(pY + std::int64_t{mRelative.mY}, minimum, maximum));
        mRelative.Clear();
        return position;
    }

    void ClearRelative() {
        std::lock_guard<std::mutex> lock(mMutex);
        mRelative.Clear();
    }

private:
    mutable std::mutex mMutex;
    cPosition mPosition;
    cPosition mRelative;
};
