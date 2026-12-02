#pragma once

#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <mutex>

class FrameHandoff {
public:
    using RequestId = std::uint64_t;

    struct Status {
        bool mPending;
        bool mCompleted;
    };

    RequestId Request(std::chrono::milliseconds pInterval) {
        std::lock_guard<std::mutex> lock(mMutex);
        if (mStopped)
            return 0;

        mInterval = pInterval;
        ++mRequested;
        mChanged.notify_all();
        return mRequested;
    }

    bool WaitForReadyRequest() {
        std::unique_lock<std::mutex> lock(mMutex);
        while (!mStopped) {
            if (mRequested == mCompleted) {
                mChanged.wait(lock);
            } else {
                const auto readyAt = mLastRedraw + mInterval;
                if (Clock::now() >= readyAt)
                    return true;
                mChanged.wait_until(lock, readyAt);
            }
        }
        return false;
    }

    RequestId BeginRedraw() {
        std::lock_guard<std::mutex> lock(mMutex);
        const auto now = Clock::now();
        if (mStopped || mRequested == mCompleted || now < mLastRedraw + mInterval)
            return 0;

        mLastRedraw = now;
        return mRequested;
    }

    void CompleteRedraw(RequestId pRequest) {
        std::lock_guard<std::mutex> lock(mMutex);
        mCompleted = pRequest;
        mChanged.notify_all();
    }

    bool WaitForRedraw(RequestId pRequest) {
        std::unique_lock<std::mutex> lock(mMutex);
        mChanged.wait(lock, [&] { return mStopped || mCompleted >= pRequest; });
        return !mStopped && pRequest != 0;
    }

    bool IsComplete(RequestId pRequest) const {
        std::lock_guard<std::mutex> lock(mMutex);
        return pRequest != 0 && mCompleted >= pRequest;
    }

    Status GetStatus() const {
        std::lock_guard<std::mutex> lock(mMutex);
        return { mRequested != mCompleted, mRequested == mCompleted && mCompleted != 0 };
    }

    void Stop() {
        std::lock_guard<std::mutex> lock(mMutex);
        mStopped = true;
        mChanged.notify_all();
    }

private:
    using Clock = std::chrono::steady_clock;
    mutable std::mutex mMutex;
    std::condition_variable mChanged;
    Clock::time_point mLastRedraw{};
    std::chrono::milliseconds mInterval{};
    RequestId mRequested = 0;
    RequestId mCompleted = 0;
    bool mStopped = false;
};
