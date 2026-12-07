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
#include "VideoMPEG.hpp"
#include <utility>

void cFodder::Intro_OpenFodder() {
	// The startup carrier can still be CF2 here, before a campaign is selected.
	if (mVersionCurrent->isConsole())
		return;

	if (!mOpenFodder_Intro_Done && !mParams->mSkipIntro) {
		mPhase_Aborted = false;
		mGame_Data.mMission_Number = 0;

        Mouse_Setup();

        // The setup wizard can leave a demo (notably PC Format) active.
        // Its briefing sheet exists, but only its bundled terrain intros
        // are available. Picking from all retail terrains exits in fileGet.
        std::vector<eTileTypes> IntroTilesets;
        for (const auto& Tileset : mVersionCurrent->getTileTypes()) {
            if (Tileset.Type < eTileTypes_Hid)
                IntroTilesets.push_back(Tileset.Type);
        }
        if (!IntroTilesets.empty()) {
            const auto Tileset = IntroTilesets[((uint8)tool_RandomGet()) % IntroTilesets.size()];
            Briefing_Intro_Helicopter_Play(true, Tileset);
        }
		mOpenFodder_Intro_Done = true;

        while (Music_Decrease_Channel_Volume()) {
            sleepLoop(1);
        }
	}
}


void cFodder::Intro_LegionMessage() {
    int16 Duration = 150;
    bool DoBreak = false;

    mSurface->clearBuffer();
    mGraphics->PaletteSet();

    Intro_Print_String(&mVersionCurrent->getIntroData()->at(0).mText[0]);
	Intro_Print_String(&mVersionCurrent->getIntroData()->at(0).mText[1]);
	Intro_Print_String(&mVersionCurrent->getIntroData()->at(0).mText[2]);
    mSurface->Save();

    while (mSurface->isPaletteAdjusting() || DoBreak == false) {

        if (mSurface->isPaletteAdjusting()) {
            mSurface->palette_FadeTowardNew();

            if (!DoBreak) {
                Video_Sleep();
                Video_Sleep();
                Video_Sleep();
                continue;
            }
        }

        if (Duration >= 0)
            --Duration;
        else {
            if (DoBreak == false) {
                mSurface->paletteNew_SetToBlack();

                Duration = 0;
                DoBreak = true;
            }
        }

        Video_Sleep();
    }
}

void cFodder::Intro_Main() {
	if (!mIntroDone) {
		mImage_Aborted = 0;
		mVersionPlatformSwitchDisabled = true;

		// Custom maps can use retail console assets without starting a campaign.
		if (!mParams->mSkipIntro && mCustom_Mode != eCustomMode_Map) {
			mWindow->SetScreenSize(mVersionCurrent->GetSecondScreenSize());
			mGraphics->PlayIntro();
			RequestRedraw();
		}

		mGraphics->LoadUiSprites();
		mVersionPlatformSwitchDisabled = false;
		mIntroDone = true;
	}
}

void cGraphics::PlayIntro() {
#ifdef OPENFODDER_ENABLE_FFMPEG
	mGame.Intro_PlayVideo();
#endif

	const auto& version = *mGame.mVersionCurrent;
	if (version.isRetail() || version.isPCFormat())
		mGame.Intro_Retail();
	else if (version.isAmigaTheOne())
		mGame.Intro_AmigaTheOne();
}

void cFodder::Intro_Retail() {

    // Disabled: GOG CD Version doesn't require the game manual check
    CopyProtection();
    mGraphics->LoadSpriteFont();

	Music_Play(eMusicCue::Title);
    Music_SetFullVolume();

    if (mVersionCurrent->isCannonFodder1())
        Intro_LegionMessage();

    if (mVersionCurrent->isCannonFodder2())
        sleepLoop(1000);

    mPhase_Aborted = false;

    if (ShowImage_ForDuration("cftitle", CANNON_BASED(0x177, 0x280)))
        return;

    if (Intro_Play()) {

        while (Music_Decrease_Channel_Volume()) {
            sleepLoop(1);
        }

        return;
    }

    if (ShowImage_ForDuration("virgpres", 0x15E))
        return;

    if (ShowImage_ForDuration("sensprod", 0x15E))
        return;

    if (ShowImage_ForDuration("cftitle", 0x258))
        return;
}

void cFodder::Intro_AmigaTheOne() {
    static bool ShownWarning = false;

    if (!ShownWarning) {
        ShownWarning = true;
        ShowImage_ForDuration("PRETENTIOUS1", 0x60, 3, false);
    }

    if (ShowImage_ForDuration("sensprod.lbm", 0x60))
        return;

    if (ShowImage_ForDuration("virgpres.lbm", 0x60))
        return;

    if (ShowImage_ForDuration("cftitle.lbm", 0x100))
        return;
}

int16 cFodder::Intro_Play() {

    mGraphics->LoadSpriteFont();
    for (word_3B2CF = 1; mVersionCurrent->getIntroData()->at(word_3B2CF).mImageNumber != 0; ++word_3B2CF) {

        mIntro_PlayTextDuration = 0x12C;

        mSurface->palette_SetToBlack();

        if (mVersionCurrent->getIntroData()->at(word_3B2CF).mImageNumber == 0 && mVersionCurrent->getIntroData()->at(word_3B2CF).mText == 0)
            break;

        if (mVersionCurrent->getIntroData()->at(word_3B2CF).mImageNumber != 0xFF) {

            std::stringstream ImageName;
            ImageName << (char)mVersionCurrent->getIntroData()->at(word_3B2CF).mImageNumber;

            mGraphics->LoadAndDrawImage(ImageName.str(), 0xD0);
        }
        else {
            mIntro_PlayTextDuration = 0x96;
            mSurface->clearBuffer();
        }

        mGraphics->PaletteSet();
        const sIntroString* IntroString = mVersionCurrent->getIntroData()->at(word_3B2CF).mText;
        if (IntroString) {
            while (IntroString->mPosition) {

                Intro_Print_String(IntroString);
                ++IntroString;
            }
        }
        //loc_16710

        int16 Duration = mIntro_PlayTextDuration;
        bool DoBreak = false;

        mSurface->Save();

        while (mSurface->isPaletteAdjusting() || DoBreak == false) {

            if (mSurface->isPaletteAdjusting()) {
                mSurface->palette_FadeTowardNew();
                if (!DoBreak) {
                    Video_Sleep();
                    Video_Sleep();
                    Video_Sleep();
                    continue;
                }
            }

            if (Duration) {
                --Duration;
                if (mMouseButtonStatus) {

                    if (mVersionCurrent->getIntroData()->size() >= 2)
                        word_3B2CF = ((int16)mVersionCurrent->getIntroData()->size()) - 2;

                    mImage_Aborted = -1;
                    mSurface->paletteNew_SetToBlack();
                    DoBreak = true;
                }
            }
            else {
                if (DoBreak == false) {
                    mSurface->paletteNew_SetToBlack();
                    DoBreak = true;
                }
            }

            Video_Sleep();
        }


    }

    return mImage_Aborted;
}

void cFodder::Intro_PlayVideo() {
    if (!mVersionCurrent->isRetail() || !mVersionCurrent->isCannonFodder1()) {
		return;
	}

	if (mStartParams && (mStartParams->mDisableVideo || mStartParams->mDisableIntroVideo))
		return;
#ifdef OPENFODDER_ENABLE_FFMPEG
	cVideoMPEG introVideo;
	if (!introVideo.LoadIntroFromData())
		return;

	if (!introVideo.Play())
		return;

	mMouseButtonStatus = false;
	mPhase_Aborted = false;

    Mouse_Setup();

	uint64 lastTick = SDL_GetTicks();
	while (introVideo.isPlaying()) {
		uint64 nowTick = SDL_GetTicks();
		double deltaSeconds = (nowTick - lastTick) / 1000.0;
		lastTick = nowTick;

		introVideo.Update(deltaSeconds);
		introVideo.Render();

		mWindow->Cycle();
		eventsProcess();

		if (mMouseButtonStatus || mPhase_Aborted) {
			break;
		}

		SDL_Delay(1);
        RequestRedraw();
	}

	introVideo.Stop();
	mMouseButtonStatus = false;
	mPhase_Aborted = false;
    #endif
}


void cFodder::Intro_Print_String(const sIntroString* pString) {

    auto PosY = pString->mPosition + PLATFORM_BASED(-0x19, 9);

    String_CalculateWidth(320, mFont_Intro_Width, pString->mText);
    String_Print(eGFX_FONT, mFont_Intro_Width, 0, mGUI_Temp_X, PosY, pString->mText);
}

namespace {
bool ConsumeSceneDismissal(cWindow& pWindow, bool pAnyKey) {
    auto& events = *pWindow.EventGet();
    const auto first = std::remove_if(events.begin(), events.end(), [pAnyKey](const cEvent& pEvent) {
        return pEvent.mType == eEvent_MouseLeftDown ||
            (pEvent.mType == eEvent_KeyDown && (pAnyKey || pEvent.mButton == SDL_SCANCODE_ESCAPE ||
                pEvent.mButton == SDL_SCANCODE_RETURN || pEvent.mButton == SDL_SCANCODE_SPACE));
    });
    const bool dismissed = first != events.end();
    events.erase(first, events.end());
    return dismissed;
}
}

bool cGraphics::RunScene(uint64 pDuration, const std::function<bool()>& pDismiss,
    const std::function<bool(uint64)>& pDrawFrame) {
    const auto start = SDL_GetTicks();
    while (!mGame.mExit) {
        const auto elapsed = SDL_GetTicks() - start;
        if (pDuration && elapsed >= pDuration)
            return false;

        mGame.mSound->Music_Update();
        mGame.mWindow->Cycle();
        const bool dismissed = pDismiss();
        mGame.eventsProcess();
        if (dismissed || mGame.mExit || !pDrawFrame(elapsed))
            return true;
        SDL_Delay(10);
    }
    return true;
}

bool cGraphics::PlayIntroCard(SDL_Texture* pTexture, int pWidth, int pHeight, uint64 pDuration, uint64 pFadeDuration) {
    auto& window = *mGame.mWindow;
    return RunScene(pDuration, [&] { return ConsumeSceneDismissal(window, true); }, [&](uint64 elapsed) {
        cWindow::Scene scene(window, pWidth, pHeight);
        if (pFadeDuration) {
            const auto fade = std::min({elapsed, pDuration - elapsed, pFadeDuration});
            const auto brightness = static_cast<Uint8>((fade * 15 / pFadeDuration) * 17);
            SDL_SetTextureColorMod(pTexture, brightness, brightness, brightness);
        }
        SDL_RenderTexture(window.GetRenderer(), pTexture, nullptr, nullptr);
        window.FrameEnd();
        return true;
    });
}

void cFodder::ShowCampaignResults(bool pWon) {
    const bool switchDisabled = std::exchange(mVersionPlatformSwitchDisabled, true);
    mGraphics->ShowResults(pWon);
    mVersionPlatformSwitchDisabled = switchDisabled;
}

void cGraphics::ShowResults(bool pWon) {
    if (!pWon)
        return;

    mGame.mMouseX = -1;
    mGame.mMouseY = -1;
    const auto& version = *mGame.mVersionCurrent;
    mGame.mWindow->SetScreenSize(version.GetSecondScreenSize());

    if (version.isAmigaTheOne()) {
        LoadAndDrawImage("PRETENTIOUS3", 0x100);
    } else {
        mGame.Music_Play(eMusicCue::CampaignComplete);
        LoadAndDrawImage("WON", 0x100);
    }

    mGame.Image_FadeIn();
    mGame.mMouse_Exit_Loop = false;

    for (int count = 10000; count >= 0; --count) {
        mGame.Video_Sleep();
        if (mGame.mPhase_Aborted || mGame.mMouse_Exit_Loop)
            break;
    }
    mGame.Image_FadeOut();
    mGame.mWindow->SetScreenSize(version.GetScreenSize());
}

void cGraphics::ShowConsoleResults(bool pWon) {
    auto& window = *mGame.mWindow;
    auto* renderer = window.GetRenderer();
    if (mGame.mStartParams->mDisableVideo || !renderer)
        return;
    const auto art = LoadConsoleResultArt(pWon);
    if (!art.mPicture)
        return;
    const auto picture = window.CreateTexture(art.mPicture.get(), false);
    if (!picture)
        return;
    const auto caption = art.mCaption ? window.CreateTexture(art.mCaption.get(), false) :
        cWindow::Texture(nullptr, SDL_DestroyTexture);
    const int width = art.mPicture->w;
    cWindow::Scene scene(window, width, art.mPicture->h);
    const auto draw = [&](int captionX) {
        SDL_SetRenderDrawColor(renderer, 0, 0, 0, 255);
        SDL_RenderClear(renderer);
        SDL_RenderTexture(renderer, picture.get(), nullptr, nullptr);
        if (caption) {
            const SDL_FRect destination{float(captionX), 0, float(art.mCaption->w), float(art.mCaption->h)};
            SDL_RenderTexture(renderer, caption.get(), nullptr, &destination);
        }
        window.FrameEnd();
    };

    draw(width);
    if (pWon) {
        mGame.Music_Play(eMusicCue::CampaignComplete);
        mGame.Music_SetFullVolume();
    }

    const uint64 duration = caption ? 15240 : pWon ? 0 : 10000;
    RunScene(duration, [&] { return ConsumeSceneDismissal(window, false); }, [&](uint64 elapsed) {
        draw(width - static_cast<int>(elapsed / 20));
        return true;
    });

    mGame.mMouse_EventLastButtonsPressed = 0;
    mGame.mMouseButtonStatus = 0;
    mGame.mMouse_Button_Left_Toggle = 0;
    mGame.mMouse_Exit_Loop = false;
}
