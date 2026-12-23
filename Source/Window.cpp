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
#include <cmath>
#include <sstream>
#include <utility>

// Native SDL dialogs (such as download progress) own their own cursor.
// A missing SDL focus means the pointer is outside SDL, where the desktop
// supplies it; keeping SDL's game cursor hidden also prevents an entry flash.
static bool GameOwnsCursor(SDL_Window* window) {
    if (!window) return false;
    const auto keyboard = SDL_GetKeyboardFocus();
    const auto mouse = SDL_GetMouseFocus();
    return (!keyboard || keyboard == window) && (!mouse || mouse == window);
}

cWindow::cWindow() {

	mOriginalResolution.mWidth = 320;
	mOriginalResolution.mHeight = 200;

	mScaler = mScalerPrevious = 2;

	mScreenSize.mWidth = mOriginalResolution.mWidth;
	mScreenSize.mHeight = mOriginalResolution.mHeight;

	mWindowMode = true;

	mWindow = 0;

	mRenderer = 0;

    mHasFocus = true;
	mResized = false;
}

cWindow::~cWindow() {

    if (mGamepad)
        SDL_CloseGamepad(mGamepad);
	SDL_DestroyRenderer( mRenderer );
	SDL_DestroyWindow( mWindow );

	SDL_Quit();
}

bool cWindow::InitWindow( const std::string& pWindowTitle ) {
	
	if (!SDL_Init(SDL_INIT_VIDEO | SDL_INIT_AUDIO)) {
        g_Debugger->Error("Failed to initialise SDL");
		exit( 1 );
		return false;
	}
	if (!SDL_InitSubSystem(SDL_INIT_GAMEPAD))
        SDL_LogWarn(SDL_LOG_CATEGORY_INPUT, "Gamepad input unavailable: %s", SDL_GetError());
	
	mWindow = SDL_CreateWindow(pWindowTitle.c_str(), GetWindowSize().mWidth, GetWindowSize().mHeight, 0);
	if (!mWindow) {
        g_Debugger->Error("Failed to create window");
		exit( 1 );
		return false;
	}

	mRenderer = SDL_CreateRenderer(mWindow, nullptr);
	if (!mRenderer) {
        g_Debugger->Error("Failed to create rendered");
		exit( 1 );
		return false;
	}

	SDL_SetHintWithPriority(SDL_HINT_MOUSE_RELATIVE_WARP_MOTION, "1", SDL_HINT_OVERRIDE);
    // Capture is explicit. Hidden edge warps must not activate SDL's automatic
    // warp-to-relative emulation when the player releases the mouse.
    SDL_SetHintWithPriority(SDL_HINT_MOUSE_EMULATE_WARP_WITH_RELATIVE, "0", SDL_HINT_OVERRIDE);
	SetMouseSpeed(g_Fodder ? (float)g_Fodder->mStartParams->mMouseSpeed : 1.5f);


    // Establish the window size before entering fullscreen so the first
    // return to windowed mode uses the configured or automatic size.
    if (const auto scale = g_Fodder->mParams->mWindowScale)
        SetWindowSize(static_cast<int>(scale));
    else
        CalculateWindowSize();
    PositionWindow();

    if (!g_Fodder->mParams->mWindowMode)
        ToggleFullscreen();

	if (!g_Fodder->mParams->mMouseAlternative || (g_Fodder->mParams->mMouseAlternative && g_Fodder->mParams->mMouseLocked)) {
		SetRelativeMouseMode(true);

		// Warp mouse to 0,0 to fix an issue with the mouse cursor appearing on first click in the window
		SDL_WarpMouseInWindow(mWindow, 0, 0);
	}
	
	SDL_HideCursor();

	return true;
}

void cWindow::ToggleVSync(bool pEnabled) {
	#ifdef EMSCRIPTEN
	return;
	#endif
	SDL_SetRenderVSync(mRenderer, pEnabled ? 1 : 0);
}

void cWindow::SetRelativeMouseMode(bool pEnable) {

    if (mWindow) {
        // Capture and native cursor visibility are independent. Neither
        // entering nor leaving relative mode should show an arrow in the game.
        if (SDL_IsMainThread() && GameOwnsCursor(mWindow))
            SDL_HideCursor();
        SDL_SetWindowRelativeMouseMode(mWindow, pEnable);
        mResetMouseRemainder = true;
        if (g_Fodder)
            g_Fodder->mMouseMotion.ClearRelative();
    }
}

void cWindow::SetMouseSpeed(float pSpeed) {
	if (pSpeed < 1.0f)
		pSpeed = 1.0f;
	if (pSpeed > 10.0f)
		pSpeed = 10.0f;

	std::ostringstream speed;
	speed.setf(std::ios::fixed);
	speed.precision(1);
	speed << pSpeed;
	SDL_SetHint(SDL_HINT_MOUSE_RELATIVE_SPEED_SCALE, speed.str().c_str());
}

std::vector<cEvent>* cWindow::EventGet() {
    return &mEvents;
}

bool cWindow::Cycle() {

    EventCheck();


    return true;
}

void cWindow::OpenGamepad(SDL_JoystickID pId) {
    if (!mGamepad) {
        mGamepad = SDL_OpenGamepad(pId);
        if (mGamepad)
            mGamepadId = pId;
    }
}

void cWindow::QueueGamepadKey(SDL_Scancode pKey, bool pPressed) {
    auto& event = mEvents.emplace_back(pPressed ? eEvent_KeyDown : eEvent_KeyUp);
    event.mFromGamepad = true;
    event.mButton = pKey;
}

void cWindow::QueueGamepadPointer(eEventType pType) {
    const auto viewport = GetViewportRect();
    if (!mGamepadPointer) {
        SDL_FPoint position{viewport.x + viewport.w * 0.5f, viewport.y + viewport.h * 0.5f};
        if (SDL_GetMouseFocus() == mWindow && !SDL_GetWindowRelativeMouseMode(mWindow))
            SDL_GetMouseState(&position.x, &position.y);
        mGamepadPointer = position;
    }
    auto& position = *mGamepadPointer;
    position.x = std::clamp(position.x, viewport.x, viewport.x + std::max(0.0f, viewport.w - 1));
    position.y = std::clamp(position.y, viewport.y, viewport.y + std::max(0.0f, viewport.h - 1));

    auto& event = mEvents.emplace_back(pType);
    event.mFromGamepad = true;
    event.mPosition = cPosition(static_cast<int>(position.x), static_cast<int>(position.y));
    if (pType != eEvent_MouseMove) {
        event.mButton = pType == eEvent_MouseLeftDown || pType == eEvent_MouseLeftUp ? 1 : 3;
        event.mButtonCount = 1;
    }
}

void cWindow::GamepadClick(size_t pButton, unsigned pSource, bool pPressed) {
    auto& sources = mGamepadClickSources[pButton];
    const bool wasPressed = sources != 0;
    if (pPressed)
        sources |= pSource;
    else
        sources &= ~pSource;

    const bool pressed = sources != 0;
    if (pressed != wasPressed) {
        if (pButton == 0)
            QueueGamepadPointer(pressed ? eEvent_MouseLeftDown : eEvent_MouseLeftUp);
        else
            QueueGamepadPointer(pressed ? eEvent_MouseRightDown : eEvent_MouseRightUp);
    }
}

void cWindow::ReleaseGamepadInputs() {
    for (auto& key : mGamepadKeys) {
        if (key != SDL_SCANCODE_UNKNOWN)
            QueueGamepadKey(std::exchange(key, SDL_SCANCODE_UNKNOWN), false);
    }
    for (size_t button = 0; button < mGamepadClickSources.size(); ++button)
        GamepadClick(button, mGamepadClickSources[button], false);
    mGamepadPointer.reset();
}

void cWindow::GamepadButton(SDL_GamepadButton pButton, bool pPressed) {
    switch (pButton) {
    case SDL_GAMEPAD_BUTTON_SOUTH: GamepadClick(0, 1, pPressed); return;
    case SDL_GAMEPAD_BUTTON_LEFT_SHOULDER: GamepadClick(0, 2, pPressed); return;
    case SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER: GamepadClick(1, 1, pPressed); return;
    default: break;
    }
    if (pButton < 0 || pButton >= SDL_GAMEPAD_BUTTON_COUNT)
        return;
    auto& key = mGamepadKeys[pButton];
    if (!pPressed) {
        if (key != SDL_SCANCODE_UNKNOWN)
            QueueGamepadKey(std::exchange(key, SDL_SCANCODE_UNKNOWN), false);
        return;
    }

    switch (pButton) {
    case SDL_GAMEPAD_BUTTON_EAST: key = SDL_SCANCODE_ESCAPE; break;
    case SDL_GAMEPAD_BUTTON_WEST: key = SDL_SCANCODE_SPACE; break;
    case SDL_GAMEPAD_BUTTON_NORTH: key = SDL_SCANCODE_M; break;
    case SDL_GAMEPAD_BUTTON_BACK: key = SDL_SCANCODE_F3; break;
    case SDL_GAMEPAD_BUTTON_START:
        key = g_Fodder->mPhase_In_Progress && !g_Fodder->mPhase_ShowMapOverview &&
            !g_Fodder->mSettingsOverlayActive ? SDL_SCANCODE_P : SDL_SCANCODE_RETURN;
        break;
    case SDL_GAMEPAD_BUTTON_DPAD_UP: key = SDL_SCANCODE_UP; break;
    case SDL_GAMEPAD_BUTTON_DPAD_DOWN: key = SDL_SCANCODE_DOWN; break;
    case SDL_GAMEPAD_BUTTON_DPAD_LEFT: key = SDL_SCANCODE_LEFT; break;
    case SDL_GAMEPAD_BUTTON_DPAD_RIGHT: key = SDL_SCANCODE_RIGHT; break;
    default: return;
    }
    QueueGamepadKey(key, true);
}

void cWindow::MoveGamepadPointer() {
    const auto now = SDL_GetTicks();
    const float elapsed = std::min<Uint64>(now - mGamepadLastTick, 50) / 1000.0f;
    mGamepadLastTick = now;
    if (!mGamepad || !mHasFocus || !elapsed)
        return;

    const float x = SDL_GetGamepadAxis(mGamepad, SDL_GAMEPAD_AXIS_LEFTX) / 32768.0f;
    const float y = SDL_GetGamepadAxis(mGamepad, SDL_GAMEPAD_AXIS_LEFTY) / 32768.0f;
    constexpr float deadZone = 0.20f;
    const float length = std::hypot(x, y);
    if (length <= deadZone)
        return;
    if (!mGamepadPointer)
        QueueGamepadPointer(eEvent_MouseMove);

    const float strength = (std::min(length, 1.0f) - deadZone) / (1.0f - deadZone);
    const float distance = GetViewportRect().h * 1.25f * strength * strength * elapsed / length;
    mGamepadPointer->x += x * distance;
    mGamepadPointer->y += y * distance;
    QueueGamepadPointer(eEvent_MouseMove);
}

void cWindow::EventCheck() {
	SDL_Event SysEvent;

	while (SDL_PollEvent(&SysEvent)) {

		cEvent Event;

		switch (SysEvent.type) {
		case SDL_EVENT_GAMEPAD_ADDED:
            OpenGamepad(SysEvent.gdevice.which);
            break;
		case SDL_EVENT_GAMEPAD_REMOVED:
            if (mGamepad && SysEvent.gdevice.which == mGamepadId) {
                ReleaseGamepadInputs();
                SDL_CloseGamepad(std::exchange(mGamepad, nullptr));
                mGamepadId = 0;
                int count = 0;
                auto* ids = SDL_GetGamepads(&count);
                for (int i = 0; i < count && !mGamepad; ++i)
                    OpenGamepad(ids[i]);
                SDL_free(ids);
            }
            break;
		case SDL_EVENT_GAMEPAD_BUTTON_DOWN:
		case SDL_EVENT_GAMEPAD_BUTTON_UP:
            if (mHasFocus && mGamepad && SysEvent.gbutton.which == mGamepadId)
                GamepadButton(static_cast<SDL_GamepadButton>(SysEvent.gbutton.button),
                              SysEvent.type == SDL_EVENT_GAMEPAD_BUTTON_DOWN);
            break;
		case SDL_EVENT_GAMEPAD_AXIS_MOTION:
            if (mHasFocus && mGamepad && SysEvent.gaxis.which == mGamepadId) {
                const auto axis = SysEvent.gaxis.axis;
                if (axis == SDL_GAMEPAD_AXIS_LEFT_TRIGGER || axis == SDL_GAMEPAD_AXIS_RIGHT_TRIGGER) {
                    const size_t button = axis == SDL_GAMEPAD_AXIS_RIGHT_TRIGGER ? 1 : 0;
                    constexpr unsigned trigger = 4;
                    const auto threshold = mGamepadClickSources[button] & trigger ? 12000 : 16000;
                    GamepadClick(button, trigger, SysEvent.gaxis.value >= threshold);
                }
            }
            break;
		case SDL_EVENT_WINDOW_FOCUS_LOST:
            ReleaseGamepadInputs();
            mResetMouseRemainder = true;
			Event.mType = eEvent_Focus;
			Event.mHasFocus = false;
			mHasFocus = false;
			break;

		case SDL_EVENT_WINDOW_FOCUS_GAINED:
            mResetMouseRemainder = true;
			Event.mType = eEvent_Focus;
			Event.mHasFocus = true;
			mHasFocus = true;
			break;
		case SDL_EVENT_WINDOW_MOUSE_ENTER:
            mResetMouseRemainder = true;
			Event.mType = eEvent_MouseEnter;
			break;
		case SDL_EVENT_WINDOW_MOUSE_LEAVE:
            mResetMouseRemainder = true;
			Event.mType = eEvent_MouseLeave;
			break;

		case SDL_EVENT_KEY_DOWN:
            if (SysEvent.key.repeat && (SysEvent.key.scancode == SDL_SCANCODE_F1 ||
                SysEvent.key.scancode == SDL_SCANCODE_F3))
                continue;
			Event.mType = eEvent_KeyDown;
			Event.mButton = SysEvent.key.scancode;
			break;

		case SDL_EVENT_KEY_UP:
			Event.mType = eEvent_KeyUp;
			Event.mButton = SysEvent.key.scancode;
			break;

		case SDL_EVENT_FINGER_MOTION:
			Event.mType = eEvent_MouseMove;
			Event.mPosition = cPosition((unsigned int)(SysEvent.tfinger.x * GetWindowWidth()),
										(unsigned int)(SysEvent.tfinger.y * GetWindowHeight()));
			break;

		case SDL_EVENT_FINGER_DOWN:
			
			Event.mType = eEvent_MouseLeftDown;
			Event.mButton = 1;
			Event.mPosition = cPosition((unsigned int)(SysEvent.tfinger.x * GetWindowWidth()),
										(unsigned int)(SysEvent.tfinger.y * GetWindowHeight()));

			Event.mButtonCount = 1;

			break;

		case SDL_EVENT_FINGER_UP:
			Event.mType = eEvent_MouseLeftUp;
			Event.mButton = 1;

			Event.mPosition = cPosition((unsigned int)(SysEvent.tfinger.x * GetWindowWidth()),
										(unsigned int)(SysEvent.tfinger.y * GetWindowHeight()));

			Event.mButtonCount = 1;
			mEvents.push_back(Event);

			Event.mType = eEvent_MouseRightUp;
			Event.mButton = 3;

			break;

		case SDL_EVENT_MOUSE_MOTION:
		{
            if (SysEvent.motion.xrel || SysEvent.motion.yrel)
                mGamepadPointer.reset();
            if (mResetMouseRemainder.exchange(false)) {
                mMouseRemainderX = 0.0f;
                mMouseRemainderY = 0.0f;
            }
            mMouseRemainderX += SysEvent.motion.xrel;
            mMouseRemainderY += SysEvent.motion.yrel;
            const int Xrel = (int)mMouseRemainderX;
            const int Yrel = (int)mMouseRemainderY;
            mMouseRemainderX -= (float)Xrel;
			mMouseRemainderY -= (float)Yrel;

			Event.mType = eEvent_MouseMove;
			Event.mPosition = cPosition((int)SysEvent.motion.x, (int)SysEvent.motion.y);
			Event.mPositionRelative = cPosition(Xrel, Yrel);
			break;
		}
		case SDL_EVENT_MOUSE_WHEEL:
			Event.mType = eEvent_MouseWheel;
			Event.mPosition = cPosition((int)SysEvent.wheel.x, (int)SysEvent.wheel.y);
			break;

		case SDL_EVENT_MOUSE_BUTTON_DOWN:
            mGamepadPointer.reset();

			switch (SysEvent.button.button) {

			case 1:
				Event.mType = eEvent_MouseLeftDown;
				Event.mButton = 1;
				break;

			case 3:
				Event.mType = eEvent_MouseRightDown;
				Event.mButton = 3;
				break;
			}

			Event.mPosition = cPosition((int)SysEvent.button.x, (int)SysEvent.button.y);
			Event.mButtonCount = SysEvent.button.clicks;
			break;

		case SDL_EVENT_MOUSE_BUTTON_UP:

			switch (SysEvent.button.button) {

			case 1:
				Event.mType = eEvent_MouseLeftUp;
				Event.mButton = 1;
				break;

			case 3:
				Event.mType = eEvent_MouseRightUp;
				Event.mButton = 3;
				break;
			}

			Event.mPosition = cPosition((int)SysEvent.button.x, (int)SysEvent.button.y);
			Event.mButtonCount = SysEvent.button.clicks;
			break;

		case SDL_EVENT_QUIT:
			Event.mType = eEvent_Quit;
			break;

		case SDL_EVENT_DROP_FILE:
			// SDL3 drop events: SysEvent.drop.data is the path string,
			// owned by SDL and only valid until the next SDL_PumpEvents.
			// Copy it into the cEvent payload so we can defer processing.
			Event.mType = eEvent_FileDrop;
			if (SysEvent.drop.data)
				Event.mDropPath = SysEvent.drop.data;
			break;
		}

		if ( Event.mType != eEvent_None )
			mEvents.push_back( Event );
	}
    MoveGamepadPointer();
    if (GameOwnsCursor(mWindow)) {
        SDL_HideCursor();
        if (SDL_GetMouseFocus() == mWindow)
            SDL_SetCursor(nullptr);
    }
}

void cWindow::CalculateWindowSize() {
    const auto display = mWindow ? SDL_GetDisplayForWindow(mWindow) : SDL_GetPrimaryDisplay();
    SDL_Rect bounds{};
    if (!mOriginalResolution.mWidth || !mOriginalResolution.mHeight ||
        !SDL_GetDisplayUsableBounds(display, &bounds))
        return;

    const double target = std::min(bounds.w / (2.0 * mOriginalResolution.mWidth),
                                   bounds.h / (2.0 * mOriginalResolution.mHeight));
    const int scale = std::clamp(static_cast<int>(std::lround(target)), 1,
                                 static_cast<int>(std::numeric_limits<uint8>::max()));
    if (mWindowMode)
        SetWindowSize(scale);
    else
        mScalerPrevious = scale;
}

int16 cWindow::CalculateFullscreenSize() {
	SDL_DisplayID display = mWindow ? SDL_GetDisplayForWindow(mWindow) : SDL_GetPrimaryDisplay();
	const SDL_DisplayMode* current = SDL_GetCurrentDisplayMode(display);
	if (!current) {
		return 1;
	}
	int16 Multiplier = 1;

	while ((mOriginalResolution.mWidth * Multiplier) <= (unsigned int) current->w && (mOriginalResolution.mHeight * Multiplier) <= (unsigned int) current->h ) {
		++Multiplier;
	}

	return --Multiplier;
}

int cWindow::LargestWindowScale() const {
    const int width = mOriginalResolution.getWidth();
    const int height = mOriginalResolution.getHeight();
    if (width <= 0 || height <= 0)
        return 1;

    const auto display = mWindow ? SDL_GetDisplayForWindow(mWindow) : SDL_GetPrimaryDisplay();
    SDL_Rect bounds{};
    if (!SDL_GetDisplayUsableBounds(display, &bounds)) {
        if (const auto* mode = SDL_GetCurrentDisplayMode(display))
            bounds = {0, 0, mode->w, mode->h};
    }

    int top = 0, left = 0, bottom = 0, right = 0;
    if (GetWindowBordersSize(&top, &left, &bottom, &right)) {
        bounds.w -= left + right;
        bounds.h -= top + bottom;
    }
    return std::clamp(std::min(bounds.w / width, bounds.h / height), 1,
        static_cast<int>(std::numeric_limits<uint8>::max()));
}

bool cWindow::CanChangeToMultiplier(const int pNewMultiplier) {
    return pNewMultiplier > 0 && pNewMultiplier <= LargestWindowScale();
}

void cWindow::FrameEnd() {
    if (g_Fodder) {
        if (const auto pointer = g_Fodder->mMouseMotion.GetGamepadPosition()) {
            SDL_RendererLogicalPresentation presentation = SDL_LOGICAL_PRESENTATION_DISABLED;
            SDL_GetRenderLogicalPresentation(mRenderer, nullptr, nullptr, &presentation);
            float x, y;
            if ((g_Fodder->mConsoleFrontendActive || presentation != SDL_LOGICAL_PRESENTATION_DISABLED) &&
                SDL_RenderCoordinatesFromWindow(mRenderer, pointer->mX, pointer->mY, &x, &y)) {
                SDL_SetRenderDrawColor(mRenderer, 255, 255, 255, 255);
                SDL_RenderLine(mRenderer, x - 4, y, x + 4, y);
                SDL_RenderLine(mRenderer, x, y - 4, x, y + 4);
            }
        }
    }
	SDL_RenderPresent( mRenderer );
    
	SDL_SetRenderDrawColor(mRenderer, 0, 0, 0, 0);
	SDL_RenderClear( mRenderer );
}

void cWindow::PositionWindow() {
	
	SDL_SetWindowPosition( mWindow, SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED );
}

void cWindow::WindowIncrease() {
	
	if (!mWindowMode)
			return;

	// Once we reach the max window size, go to full screen
	if (!CanChangeToMultiplier( mScaler + 1 )) {

		ToggleFullscreen();
		mWindowMode = false;
		return;
	}

	if (!mWindowMode)
		return;

	SetWindowSize( mScaler + 1 );
	PositionWindow();
}

void cWindow::WindowDecrease() {

    if (!mWindowMode) {
        ToggleFullscreen(true);
        PositionWindow();
        return;
    }

	if (!CanChangeToMultiplier(mScaler - 1))
		return;

	SetWindowSize( mScaler - 1 );
	PositionWindow();
}

void cWindow::RenderSurface(const cSurface& pImage, FrameView pView) {
	const bool viewport = pView == FrameView::Viewport;
	const float crop = viewport ? ViewportBorder : 0;
	const SDL_FRect source{ crop, crop,
		static_cast<float>(viewport ? mScreenSize.mWidth : pImage.GetWidth()),
		static_cast<float>(viewport ? mScreenSize.mHeight : pImage.GetHeight()) };

    const auto destination = GetViewportRect(pView);
    auto* texture = pImage.GetTexture();
    SDL_SetTextureScaleMode(texture, UseBilinearFilter() ? SDL_SCALEMODE_LINEAR : SDL_SCALEMODE_NEAREST);
    SDL_RenderTexture(mRenderer, texture, &source, &destination);
}

SDL_FRect cWindow::GetViewportRect(FrameView pView) const {
    const auto windowSize = GetWindowSize();
    SDL_FRect destination{0, 0, static_cast<float>(windowSize.mWidth), static_cast<float>(windowSize.mHeight)};
    if (mWindowMode && mWindow) {
        int width = 0, height = 0;
        if (SDL_GetWindowSize(mWindow, &width, &height)) {
            destination.w = static_cast<float>(width);
            destination.h = static_cast<float>(height);
        }
    } else if (!mWindowMode) {
        if (pView == FrameView::Viewport && mWindow && !g_Fodder->mParams->mIntegerScaling) {
            int height = 0;
            if (SDL_GetWindowSize(mWindow, nullptr, &height)) {
                destination.h = static_cast<float>(height);
                destination.w = destination.h * (4.0f / 3.0f);
            }
        }
        const auto display = mWindow ? SDL_GetDisplayForWindow(mWindow) : SDL_GetPrimaryDisplay();
        if (const auto* mode = SDL_GetCurrentDisplayMode(display)) {
            destination.x = (mode->w - destination.w) / 2.0f;
            destination.y = (mode->h - destination.h) / 2.0f;
        }
    }
    if (pView == FrameView::Viewport && mFitScene) {
        const float scale = std::min(destination.w / mScreenSize.mWidth, destination.h / mScreenSize.mHeight);
        const float width = mScreenSize.mWidth * scale;
        const float height = mScreenSize.mHeight * scale;
        destination.x += (destination.w - width) / 2.0f;
        destination.y += (destination.h - height) / 2.0f;
        destination.w = width;
        destination.h = height;
    }
    return destination;
}

bool cWindow::UseBilinearFilter() const {
    const auto& settings = *g_Fodder->mParams;
    if (settings.mBilinearFilter == BilinearFilter::Auto)
        return isFullscreen() && !settings.mIntegerScaling;
    return settings.mBilinearFilter == BilinearFilter::On;
}

bool cWindow::isFullscreen() const {
    return !mWindowMode;
}

bool cWindow::isMouseInside() const {
	return mWindow == SDL_GetMouseFocus();
}

bool cWindow::isResized() const {
	return mResized;
}

/**
 * Is either mouse button currently pressed
 */
bool cWindow::isMouseButtonPressed_Global() const {
    return  (SDL_GetMouseState(NULL, NULL) & SDL_BUTTON_MASK(SDL_BUTTON_LEFT)) ||
            (SDL_GetMouseState(NULL, NULL) & SDL_BUTTON_MASK(SDL_BUTTON_RIGHT));
}

/**
 * Is the window currently grabbed
 */
bool cWindow::isGrabbed() const {
    if (!mWindow) {
        return false;
    }
    return SDL_GetWindowMouseGrab(mWindow);
}

void cWindow::ToggleFullscreen(bool pStepDown) {
    if (mWindowMode) {
        mScalerPrevious = mScaler;
        mWindowMode = false;
        SetWindowSize(CalculateFullscreenSize());
        if (mWindow)
            SDL_SetWindowFullscreen(mWindow, true);
    } else {
        mWindowMode = true;
        if (mWindow)
            SDL_SetWindowFullscreen(mWindow, false);
        // Minus steps through sizes, while F11 restores the previous window size.
        SetWindowSize(pStepDown ? LargestWindowScale() : mScalerPrevious);
    }
}

void cWindow::ClearResized() {
	mResized = false;
}

void cWindow::SetMousePosition(const cPosition& pPosition) {

    SDL_WarpMouseGlobal((float)pPosition.getX(), (float)pPosition.getY());
}

void cWindow::SetMousePositionInWindow(float pX, float pY) {
    if (!mWindow) {
        return;
    }
    SDL_WarpMouseInWindow(mWindow, pX, pY);
}

void cWindow::SetScreenSize(const cDimension& pDimension) {
    mScreenSize = pDimension;
    mFitScene = false;
}

void cWindow::SetSceneSize(const cDimension& pDimension) {
    mScreenSize = pDimension;
    mFitScene = pDimension.mWidth && pDimension.mHeight;
}

void cWindow::SetOriginalRes(const cDimension& pDimension) {
    if (mOriginalResolution == pDimension)
        return;
    mOriginalResolution = pDimension;
    SetWindowSize(mWindowMode ? mScaler : CalculateFullscreenSize());
}

void cWindow::SetWindowTitle( const std::string& pWindowTitle ) {

	SDL_SetWindowTitle( mWindow, pWindowTitle.c_str() );
}

bool cWindow::GetWindowBordersSize(int* pTop, int* pLeft, int* pBottom, int* pRight) const {
    if (!mWindow) {
        if (pTop) *pTop = 0;
        if (pLeft) *pLeft = 0;
        if (pBottom) *pBottom = 0;
        if (pRight) *pRight = 0;
        return false;
    }
    return SDL_GetWindowBordersSize(mWindow, pTop, pLeft, pBottom, pRight);
}

void cWindow::SetWindowSize(const int pMultiplier) {
    if (pMultiplier < 1)
        return;

    const bool scaleChanged = mScaler != pMultiplier;
    mScaler = pMultiplier;
    if (!mWindow)
        return;
    if (!mWindowMode) {
        mResized |= scaleChanged;
        return;
    }

    int width = 0, height = 0;
    const auto wanted = GetWindowSize();
    if (SDL_GetWindowSize(mWindow, &width, &height) &&
        (width != wanted.getWidth() || height != wanted.getHeight())) {
        SDL_SetWindowSize(mWindow, wanted.mWidth, wanted.mHeight);
        mResized = true;
    }
}

cPosition cWindow::GetWindowPosition() const {
    cPosition Pos;

    SDL_GetWindowPosition(mWindow, &Pos.mX, &Pos.mY);

    return Pos;
}

cDimension cWindow::GetWindowSize() const {
	return cDimension( mOriginalResolution.mWidth * mScaler, mOriginalResolution.mHeight * mScaler ); 
}

int32 cWindow::GetWindowWidth() const {
	return mOriginalResolution.mWidth * mScaler;
}

int32 cWindow::GetWindowHeight() const {
	return mOriginalResolution.mHeight * mScaler;
}

cDimension cWindow::GetScale() const {
    cDimension Result = GetWindowSize() / GetScreenSize();
    if (Result.mHeight == 0)
        Result.mHeight = 1;
    if (Result.mWidth == 0)
        Result.mWidth = 1;
    return Result;
}

float cWindow::GetRefreshRate() {
	SDL_DisplayID display = mWindow ? SDL_GetDisplayForWindow(mWindow) : SDL_GetPrimaryDisplay();
	const SDL_DisplayMode* mode = SDL_GetCurrentDisplayMode(display);
	if (!mode) {
		std::cerr << "SDL_GetCurrentDisplayMode failed: " << SDL_GetError() << std::endl;
		return 50; // Fallback to 50Hz if query fails
	}
	return mode->refresh_rate;
}

bool cWindowNull::InitWindow(const std::string& pWindowTitle) {


    return true;
}

cWindow::Scene::Scene(cWindow& pWindow, int pWidth, int pHeight, bool pAbsolutePointer)
    : mWindow(pWindow), mAbsolutePointer(pAbsolutePointer) {
    SDL_GetRenderLogicalPresentation(mWindow.GetRenderer(), &mPreviousWidth, &mPreviousHeight, &mPreviousMode);
    SDL_SetRenderLogicalPresentation(mWindow.GetRenderer(), pWidth, pHeight, SDL_LOGICAL_PRESENTATION_LETTERBOX);
    if (mAbsolutePointer) {
        mPreviousRelative = SDL_GetWindowRelativeMouseMode(mWindow.GetWindow());
        mWindow.SetRelativeMouseMode(false);
    }
}

cWindow::Scene::~Scene() {
    SDL_SetRenderLogicalPresentation(mWindow.GetRenderer(), mPreviousWidth, mPreviousHeight, mPreviousMode);
    if (mAbsolutePointer)
        mWindow.SetRelativeMouseMode(mPreviousRelative);
}

SDL_FPoint cWindow::Scene::Pointer(const std::optional<cPosition>& pClick) const {
    SDL_FPoint pointer{};
    if (pClick) {
        pointer = {static_cast<float>(pClick->mX), static_cast<float>(pClick->mY)};
    } else if (const auto gamepad = g_Fodder ? g_Fodder->mMouseMotion.GetGamepadPosition() : std::nullopt) {
        pointer = {static_cast<float>(gamepad->mX), static_cast<float>(gamepad->mY)};
    } else {
        SDL_GetMouseState(&pointer.x, &pointer.y);
    }
    SDL_RenderCoordinatesFromWindow(mWindow.GetRenderer(), pointer.x, pointer.y, &pointer.x, &pointer.y);
    return pointer;
}

cWindow::Texture cWindow::CreateTexture(SDL_Surface* pSurface, bool pBilinear) const {
    Texture texture(pSurface ? SDL_CreateTextureFromSurface(mRenderer, pSurface) : nullptr, SDL_DestroyTexture);
    if (texture)
        SDL_SetTextureScaleMode(texture.get(), pBilinear ? SDL_SCALEMODE_LINEAR : SDL_SCALEMODE_NEAREST);
    return texture;
}
