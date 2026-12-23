#include "stdafx.hpp"
#include "Graphics_3DO.hpp"
#include "Resource_3DO.hpp"
#include "SDX2_3DO.hpp"
#include "Video_3DO.hpp"

namespace {
constexpr uint32 ticksPerSecond = 240;

struct Packet {
    uint32 tick;
    const uint8* bytes;
    uint32 size;
};

uint32 Read24(const uint8* pBytes) {
    return (uint32(pBytes[0]) << 16) | (uint32(pBytes[1]) << 8) | pBytes[2];
}

class Payload {
    const uint8* mNext;
    const uint8* mEnd;
    uint32 mMask = 0;
    uint32 mBits = 0;

public:
    Payload(const uint8* pBegin, const uint8* pEnd) : mNext(pBegin), mEnd(pEnd) {}

    const uint8* Take(size_t pCount) {
        if (pCount > static_cast<size_t>(mEnd - mNext))
            return nullptr;
        const auto* bytes = mNext;
        mNext += pCount;
        return bytes;
    }

    bool TakeFlag(bool& pFlag) {
        if (!mMask) {
            const auto* word = Take(4);
            if (!word)
                return false;
            mBits = readBEDWord(word);
            mMask = 0x80000000;
        }
        pFlag = (mBits & mMask) != 0;
        mMask >>= 1;
        return true;
    }
};

struct Cinepak {
    using ColorQuad = std::array<uint32, 4>;
    using Codebook = std::array<ColorQuad, 256>;
    struct Books {
        Codebook fine{};
        Codebook coarse{};
    };

    int width = 0;
    int height = 0;
    std::vector<uint32> pixels;
    std::vector<Books> strips;

    Cinepak() = default;
    Cinepak(int pWidth, int pHeight)
        : width(pWidth), height(pHeight), pixels(static_cast<size_t>(pWidth) * pHeight, 0xff000000) {}

    static void UpdateCodebook(Payload pData, Codebook& pBook, bool pSparse, bool pMonochrome) {
        const auto clamp = [](int pChannel) { return uint32(std::clamp(pChannel, 0, 255)); };
        for (auto& quad : pBook) {
            bool present = true;
            if (pSparse && !pData.TakeFlag(present))
                break;
            if (!present)
                continue;
            const auto* bytes = pData.Take(pMonochrome ? 4 : 6);
            if (!bytes)
                break;
            const int u = pMonochrome ? 0 : static_cast<int8>(bytes[4]);
            const int v = pMonochrome ? 0 : static_cast<int8>(bytes[5]);
            for (size_t i = 0; i < quad.size(); ++i) {
                const int luma = bytes[i];
                quad[i] = 0xff000000u | (clamp(luma + v * 2) << 16) |
                    (clamp(luma - (u >> 1) - v) << 8) | clamp(luma + u * 2);
            }
        }
    }

    bool DrawBlocks(Payload pData, const Books& pBooks, uint8 pMode, const SDL_Rect& pStrip) {
        for (int y = pStrip.y; y < pStrip.y + pStrip.h; y += 4) {
            for (int x = pStrip.x; x < pStrip.x + pStrip.w; x += 4) {
                bool changed = true;
                if (pMode == 0x31 && !pData.TakeFlag(changed))
                    return false;
                if (!changed)
                    continue;
                bool fine = false;
                if (pMode != 0x32 && !pData.TakeFlag(fine))
                    return false;
                const auto* indices = pData.Take(fine ? 4 : 1);
                if (!indices)
                    return false;

                for (int dy = 0; dy < 4; ++dy) {
                    auto* row = pixels.data() + (y + dy) * width + x;
                    for (int dx = 0; dx < 4; ++dx) {
                        const int quadrant = (dy / 2) * 2 + dx / 2;
                        const int sample = (dy % 2) * 2 + dx % 2;
                        row[dx] = fine ? pBooks.fine[indices[quadrant]][sample]
                            : pBooks.coarse[*indices][quadrant];
                    }
                }
            }
        }
        return true;
    }

    bool DecodeStrip(const uint8* pData, const uint8* pEnd, Books& pBooks, const SDL_Rect& pBounds) {
        while (pEnd - pData >= 4) {
            const auto type = *pData;
            const auto length = Read24(pData + 1);
            if (length < 4 || length > static_cast<size_t>(pEnd - pData))
                return false;
            const auto* next = pData + length;
            const Payload contents(pData + 4, next);

            if (type >= 0x20 && type <= 0x27) {
                auto& book = type & 2 ? pBooks.coarse : pBooks.fine;
                UpdateCodebook(contents, book, (type & 1) != 0, (type & 4) != 0);
            } else if (type >= 0x30 && type <= 0x32) {
                return DrawBlocks(contents, pBooks, type, pBounds);
            }
            pData = next;
        }
        return false;
    }

    bool Decode(const Packet& pFrame) {
        // 3DO's Cinepak frames have a six-byte extension before their first strip.
        constexpr std::array<uint8, 6> extension{0xfe, 0, 0, 6, 0, 0};
        const auto* data = pFrame.bytes;
        if (pFrame.size < 16 || readBEWord(data + 4) != width || readBEWord(data + 6) != height ||
            !std::equal(extension.begin(), extension.end(), data + 10))
            return false;

        const auto count = readBEWord(data + 8);
        if (!count || count > 32)
            return false;
        if (strips.size() < count)
            strips.resize(count);

        const bool separateCodebooks = (data[0] & 1) != 0;
        const auto* end = data + pFrame.size;
        data += 16;
        int previousBottom = 0;
        for (size_t i = 0; i < count; ++i) {
            if (end - data < 12)
                return false;
            const auto length = Read24(data + 1);
            if (length < 12 || length > static_cast<size_t>(end - data))
                return false;

            const int top = readBEWord(data + 4);
            const int bottom = readBEWord(data + 8) + (top ? 0 : previousBottom);
            const int x = readBEWord(data + 6);
            const int right = readBEWord(data + 10);
            const int y = top ? top : previousBottom;
            const SDL_Rect bounds{x, y, right - x, bottom - y};
            if (right > width || bottom > height || bounds.w <= 0 || bounds.h <= 0 ||
                (x | y | right | bottom) % 4 != 0)
                return false;
            if (i && !separateCodebooks)
                strips[i] = strips[i - 1];
            if (!DecodeStrip(data + 12, data + length, strips[i], bounds))
                return false;
            data += length;
            previousBottom = bottom;
        }
        return true;
    }
};

struct Movie {
    tSharedBuffer file;
    std::vector<Packet> video;
    std::vector<Packet> audio;
    int width = 0;
    int height = 0;
    int sampleRate = 0;
    int channels = 0;
    bool sdx2 = false;

    bool Parse() {
        if (file->size() < 28 || readBEDWord(file->data()) != 'SHDR')
            return false;
        const auto blockSize = readBEDWord(file->data() + 24);
        if (blockSize < 28 || blockSize % 4 || blockSize > file->size() || file->size() % blockSize)
            return false;

        for (size_t block = 0; block < file->size(); block += blockSize) {
            const auto* chunk = file->data() + block;
            const auto* end = chunk + blockSize;
            while (end - chunk >= 8) {
                const auto tag = readBEDWord(chunk);
                if (tag == 'FILL')
                    break;
                const auto size = readBEDWord(chunk + 4);
                if (size < 8 || size % 4 || size > static_cast<size_t>(end - chunk))
                    return false;
                if (size >= 20 && (tag == 'FILM' || tag == 'SNDS') && !ReadChunk(tag, chunk, size))
                    return false;
                chunk += size;
            }
        }
        return width && height && !video.empty();
    }

    bool ReadChunk(uint32 pTag, const uint8* pChunk, uint32 pSize) {
        const auto subtype = readBEDWord(pChunk + 16);
        if (pTag == 'FILM' && subtype == 'FHDR') {
            if (pSize < 44 || readBEDWord(pChunk + 24) != 'cvid' || width)
                return false;
            const auto w = readBEDWord(pChunk + 32);
            const auto h = readBEDWord(pChunk + 28);
            if (!w || w > 320 || !h || h > 240 || (w | h) % 4)
                return false;
            width = int(w);
            height = int(h);
        } else if (pTag == 'FILM' && subtype == 'FRME') {
            return width && AppendPacket(video, pChunk, pSize, 28);
        } else if (pTag == 'SNDS' && subtype == 'SHDR') {
            if (pSize < 64)
                return false;
            const auto codec = readBEDWord(pChunk + 52);
            const auto bits = readBEDWord(pChunk + 40);
            const auto rate = readBEDWord(pChunk + 44);
            const auto count = readBEDWord(pChunk + 48);
            sdx2 = codec == 'SDX2';
            if (((sdx2 && bits == 16) || (codec == 'NONE' && bits == 8)) &&
                rate >= 8000 && rate <= 48000 && (count == 1 || count == 2)) {
                sampleRate = int(rate);
                channels = int(count);
            }
        } else if (pTag == 'SNDS' && subtype == 'SSMP' && channels) {
            return AppendPacket(audio, pChunk, pSize, 24) && audio.back().size % channels == 0;
        }
        return true;
    }

    static bool AppendPacket(std::vector<Packet>& pPackets, const uint8* pChunk, uint32 pSize, uint32 pHeader) {
        if (pSize < pHeader)
            return false;
        const auto size = readBEDWord(pChunk + pHeader - 4);
        const auto tick = readBEDWord(pChunk + 8);
        if (!size || size > pSize - pHeader || (!pPackets.empty() && tick < pPackets.back().tick))
            return false;
        pPackets.push_back({tick, pChunk + pHeader, size});
        return true;
    }
};
}

struct cVideo_3DO::Playback {
    Movie movie;
    Cinepak picture;
    std::unique_ptr<SDL_Texture, decltype(&SDL_DestroyTexture)> texture{nullptr, SDL_DestroyTexture};
    std::unique_ptr<SDL_AudioStream, decltype(&SDL_DestroyAudioStream)> sound{nullptr, SDL_DestroyAudioStream};
    std::array<int, 2> predictors{};
    std::vector<int16> audioBuffer;
    size_t nextVideo = 0;
    size_t nextAudio = 0;
    uint64 end = 0;
};

cVideo_3DO::cVideo_3DO(const cResources_3DO& pResources, SDL_Renderer* pRenderer,
    const char* pFilename, bool pAudio, bool pBilinear) {
    auto playback = std::make_unique<Playback>();
    auto& movie = playback->movie;
    movie.file = pResources.fileGet(pFilename);
    if (!pRenderer || !movie.Parse())
        return;

    playback->picture = Cinepak(movie.width, movie.height);
    playback->texture.reset(SDL_CreateTexture(pRenderer, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_STREAMING,
        movie.width, movie.height));
    if (!playback->texture)
        return;
    SDL_SetTextureScaleMode(playback->texture.get(), pBilinear ? SDL_SCALEMODE_LINEAR : SDL_SCALEMODE_NEAREST);

    playback->end = uint64(movie.video.back().tick) + ticksPerSecond / 15;
    if (!movie.audio.empty()) {
        const auto& last = movie.audio.back();
        playback->end = std::max(playback->end, uint64(last.tick) +
            uint64(last.size) * ticksPerSecond / (movie.channels * movie.sampleRate));
    }
    if (pAudio && !movie.audio.empty()) {
        const SDL_AudioSpec spec{movie.sdx2 ? SDL_AUDIO_S16 : SDL_AUDIO_S8, movie.channels, movie.sampleRate};
        playback->sound.reset(SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK, &spec, nullptr, nullptr));
    }
    mPlayback = std::move(playback);
}

cVideo_3DO::~cVideo_3DO() = default;

bool cVideo_3DO::Update(uint64 pElapsedMs) {
    if (!mPlayback)
        return false;
    auto& play = *mPlayback;
    const auto tick = pElapsedMs * ticksPerSecond / 1000;
    if (tick >= play.end)
        return false;

    const auto& movie = play.movie;
    const auto first = play.nextVideo;
    while (play.nextVideo < movie.video.size() && movie.video[play.nextVideo].tick <= tick) {
        if (!play.picture.Decode(movie.video[play.nextVideo++]))
            return false;
    }
    if (first != play.nextVideo && !SDL_UpdateTexture(play.texture.get(), nullptr,
        play.picture.pixels.data(), movie.width * sizeof(uint32)))
        return false;

    if (play.sound) {
        // Queue ahead of playback so decoding or a renderer stall cannot underrun one packet.
        const bool starting = play.nextAudio == 0;
        while (play.nextAudio < movie.audio.size() && movie.audio[play.nextAudio].tick <= tick + ticksPerSecond / 2) {
            const auto& packet = movie.audio[play.nextAudio++];
            bool queued;
            if (movie.sdx2) {
                play.audioBuffer.resize(packet.size);
                for (size_t i = 0; i < packet.size; ++i)
                    play.audioBuffer[i] = DecodeThreeDOSDX2(packet.bytes[i], play.predictors[i % movie.channels]);
                queued = SDL_PutAudioStreamData(play.sound.get(), play.audioBuffer.data(),
                    int(play.audioBuffer.size() * sizeof(int16)));
            } else {
                queued = SDL_PutAudioStreamData(play.sound.get(), packet.bytes, int(packet.size));
            }
            if (!queued) {
                play.sound.reset();
                break;
            }
        }
        if (play.sound && starting && play.nextAudio)
            SDL_ResumeAudioStreamDevice(play.sound.get());
    }
    return true;
}

SDL_Texture* cVideo_3DO::Texture() const {
    return mPlayback && mPlayback->nextVideo ? mPlayback->texture.get() : nullptr;
}

namespace {
constexpr std::array keys{SDL_SCANCODE_RETURN, SDL_SCANCODE_SPACE, SDL_SCANCODE_C};

class ThreeDOScene {
    cWindow& mWindow;
    SDL_Renderer* mRenderer;
    cWindow::Scene mScene;
    bool mClicked = false;
    SDL_FPoint mClick{};
    std::array<bool, keys.size()> mHeld{};
    std::array<bool, keys.size()> mPressed{};

public:
    explicit ThreeDOScene(cWindow& pWindow)
        : mWindow(pWindow), mRenderer(pWindow.GetRenderer()), mScene(pWindow, 320, 240, true) {
        const auto* down = SDL_GetKeyboardState(nullptr);
        for (size_t i = 0; i < keys.size(); ++i)
            mHeld[i] = down[keys[i]];
    }

    void ReadInput() {
        mClicked = false;
        mPressed.fill(false);
        for (const auto& event : *mWindow.EventGet()) {
            if (event.mType == eEvent_MouseLeftDown) {
                mClicked = true;
                mClick = mScene.Pointer(event.mPosition);
            }
            if (event.mType == eEvent_KeyDown || event.mType == eEvent_KeyUp) {
                const auto found = std::find(keys.begin(), keys.end(), static_cast<SDL_Scancode>(event.mButton));
                if (found == keys.end())
                    continue;
                const auto index = found - keys.begin();
                const bool down = event.mType == eEvent_KeyDown;
                if (down && !mHeld[index])
                    mPressed[index] = true;
                mHeld[index] = down;
            }
        }
    }

    bool Pressed(SDL_Scancode pKey) const {
        const auto found = std::find(keys.begin(), keys.end(), pKey);
        return found != keys.end() && mPressed[found - keys.begin()];
    }

    bool Clicked(const SDL_FRect& pRect) const { return mClicked && SDL_PointInRectFloat(&mClick, &pRect); }

    void Clear(SDL_Color pColor = {16, 22, 18, 255}) {
        SDL_SetRenderDrawColor(mRenderer, pColor.r, pColor.g, pColor.b, pColor.a);
        SDL_RenderClear(mRenderer);
    }

    void Draw(SDL_Texture* pTexture, const SDL_FRect& pSource, float pX, float pY) {
        const SDL_FRect dest{pX, pY, pSource.w, pSource.h};
        SDL_RenderTexture(mRenderer, pTexture, &pSource, &dest);
    }

    void Present() {
        mWindow.FrameEnd();
        SDL_Delay(10);
    }
};
}

void cGraphics_3DO::PlayIntro() {
    if (mGame.mStartParams->mDisableVideo || !mGame.mWindow->GetRenderer())
        return;

    mGame.mMouseButtonStatus = false;
    mGame.mPhase_Aborted = false;
    mGame.Mouse_Setup();
    ThreeDOScene view(*mGame.mWindow);
    const bool movieAudio = !mGame.mStartParams->mDisableSound;

    const auto poll = [&] {
        mGame.mWindow->Cycle();
        view.ReadInput();
        mGame.eventsProcess();
    };
    const auto accepted = [&] {
        return view.Pressed(SDL_SCANCODE_RETURN) || view.Pressed(SDL_SCANCODE_SPACE);
    };
    constexpr SDL_FRect screen{0, 0, 320, 240};
    const auto showImage = [&](SDL_Surface* image, uint64 duration) {
        const auto texture = mGame.mWindow->CreateTexture(image, mGame.mWindow->UseBilinearFilter());
        if (!texture)
            return;

        const SDL_FRect card{0, 0, float(image->w), float(image->h)};
        if (mGame.mPhase_Aborted)
            return;
        RunScene(duration, [&] {
            view.ReadInput();
            return accepted() || view.Clicked(screen);
        }, [&](uint64) {
            view.Clear({0, 0, 0, 255});
            view.Draw(texture.get(), card, (320 - card.w) / 2, (240 - card.h) / 2);
            mGame.mWindow->FrameEnd();
            return !mGame.mPhase_Aborted;
        });
    };
    const auto showCard = [&](const char* filename, uint64 duration) {
        const auto image = LoadCel(filename);
        showImage(image.get(), duration);
    };
    const auto showMovie = [&](const char* filename) {
        if (mGame.mStartParams->mDisableIntroVideo || mGame.mExit || mGame.mPhase_Aborted)
            return;

        auto* renderer = mGame.mWindow->GetRenderer();
        cVideo_3DO movie(mResources, renderer, filename, movieAudio, mGame.mWindow->UseBilinearFilter());
        if (!movie.Loaded())
            return;
        if (movieAudio)
            mGame.mSound->Music_Stop();
        RunScene(0, [&] {
            view.ReadInput();
            const auto& events = *mGame.mWindow->EventGet();
            return std::any_of(events.begin(), events.end(), [](const cEvent& event) {
                return event.mType == eEvent_KeyDown || event.mType == eEvent_MouseLeftDown ||
                    event.mType == eEvent_MouseRightDown;
            });
        }, [&](uint64 elapsed) {
            if (!movie.Update(elapsed))
                return false;
            view.Clear({0, 0, 0, 255});
            if (auto* frame = movie.Texture()) {
                float w = 0;
                float h = 0;
                SDL_GetTextureSize(frame, &w, &h);
                view.Draw(frame, {0, 0, w, h}, (320 - w) / 2, (240 - h) / 2);
            }
            mGame.mWindow->FrameEnd();
            return !mGame.mPhase_Aborted;
        });
        // During a movie, Escape dismisses the clip just like the other controls.
        mGame.mPhase_Aborted = false;
        mGame.mPhase_Aborted2 = false;
        mGame.mPhase_EscapeKeyAbort = false;
    };

    showCard("Tit3do.cel", 1400);
    showMovie("ZZKrisalis.stream");
    for (const auto* logo : {"VIRGINLOGO.cel", "CanTitle.cel"})
        showCard(logo, 1400);

    if (!mGame.mExit && !mGame.mPhase_Aborted) {
        mGame.Music_Play(eMusicCue::Title);
        mGame.Music_SetFullVolume();
    }
    const auto title = LoadCel("TITLESCR.cel");
    const auto texture = mGame.mWindow->CreateTexture(title.get(), mGame.mWindow->UseBilinearFilter());
    while (texture && !mGame.mExit && !mGame.mPhase_Aborted) {
        poll();
        if (accepted() || view.Clicked(screen))
            break;
        if (view.Pressed(SDL_SCANCODE_C)) {
            for (const auto* card : {"Credit1.cel", "Credit2.cel", "Credit3.cel", "Credit4.cel"})
                showCard(card, 1800);
            mGame.mPhase_Aborted = false;
            mGame.mPhase_Aborted2 = false;
            mGame.mPhase_EscapeKeyAbort = false;
        }
        view.Clear({0, 0, 0, 255});
        const SDL_FRect card{0, 0, float(title->w), float(title->h)};
        view.Draw(texture.get(), card, (320 - card.w) / 2, (240 - card.h) / 2);
        view.Present();
    }

    if (!mGame.mExit && !mGame.mPhase_Aborted)
        showMovie("ZZcannon.stream");
    mGame.mMouseButtonStatus = false;
    mGame.mMouse_EventLastButtonsPressed = 0;
    mGame.mMouse_Button_Left_Toggle = 0;
    mGame.mMouse_Exit_Loop = false;
    mGame.mPhase_Aborted = false;
    mGame.mPhase_Aborted2 = false;
    mGame.mPhase_EscapeKeyAbort = false;
}


void cGraphics_3DO::ShowResults(bool pWon) {
    if (mGame.mStartParams->mDisableVideo || !mGame.mWindow->GetRenderer())
        return;

    const auto first = LoadRawScreen(pWon ? "WINGAME.RGB" : "LOSEGAME.RGB");
    if (!first)
        return;

    ThreeDOScene view(*mGame.mWindow);
    if (pWon) {
        mGame.Music_Play(eMusicCue::CampaignComplete);
        mGame.Music_SetFullVolume();
    }

    constexpr SDL_FRect source{0, 0, 320, 224};
    constexpr SDL_FRect screen{0, 0, 320, 240};
    const auto show = [&](SDL_Surface* image) {
        const auto texture = mGame.mWindow->CreateTexture(image, mGame.mWindow->UseBilinearFilter());
        if (!texture)
            return;
        if (mGame.mPhase_Aborted)
            return;
        RunScene(4000, [&] {
            view.ReadInput();
            return view.Pressed(SDL_SCANCODE_RETURN) || view.Pressed(SDL_SCANCODE_SPACE) || view.Clicked(screen);
        }, [&](uint64) {
            view.Clear({0, 0, 0, 255});
            view.Draw(texture.get(), source, 0, 8);
            mGame.mWindow->FrameEnd();
            return !mGame.mPhase_Aborted;
        });
    };
    show(first.get());
    if (pWon) {
        for (const auto* filename : {"CRED1.RAW", "CRED2.RAW", "CRED3.RAW", "CRED4.RAW", "CRED5.RAW"}) {
            if (mGame.mExit || mGame.mPhase_Aborted)
                break;
            const auto credit = LoadRawScreen(filename);
            show(credit.get());
        }
    }

    mGame.mMouse_EventLastButtonsPressed = 0;
    mGame.mMouseButtonStatus = 0;
    mGame.mMouse_Button_Left_Toggle = 0;
    mGame.mMouse_Exit_Loop = false;
}
