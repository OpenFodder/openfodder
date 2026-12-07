#pragma once

#include <algorithm>
#include <cstdint>
#include <limits>
#include <mutex>
#include <optional>

class MouseMotion {
public:
    void SetPosition(const cPosition& pPosition, bool pFromGamepad = false) {
        std::lock_guard<std::mutex> lock(mMutex);
        mPosition = pPosition;
        mFromGamepad = pFromGamepad;
        if (pFromGamepad)
            mRelative.Clear();
    }

    void SetMotion(const cPosition& pPosition, const cPosition& pRelative) {
        std::lock_guard<std::mutex> lock(mMutex);
        mPosition = pPosition;
        mFromGamepad = false;
        // SDL already scales each sample using the configured mouse speed.
        // Apply only the latest sample at each cursor tick to preserve that feel.
        mRelative = pRelative;
    }

    cPosition GetPosition() const {
        std::lock_guard<std::mutex> lock(mMutex);
        return mPosition;
    }

    std::optional<cPosition> GetGamepadPosition() const {
        std::lock_guard<std::mutex> lock(mMutex);
        if (mFromGamepad)
            return mPosition;
        return std::nullopt;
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
    bool mFromGamepad = false;
};
