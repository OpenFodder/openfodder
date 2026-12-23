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

#include <atomic>

enum class FrameView { Viewport, FullSurface };

class cWindow {
	
	protected:
		SDL_Window*			mWindow;
		SDL_Renderer*		mRenderer;

        std::vector<cEvent> mEvents;
        float mMouseRemainderX = 0.0f;
        float mMouseRemainderY = 0.0f;
        std::atomic<bool> mResetMouseRemainder{false};

        SDL_Gamepad* mGamepad = nullptr;
        SDL_JoystickID mGamepadId = 0;
        std::array<SDL_Scancode, SDL_GAMEPAD_BUTTON_COUNT> mGamepadKeys{};
        std::array<unsigned, 2> mGamepadClickSources{};
        std::optional<SDL_FPoint> mGamepadPointer;
        uint64 mGamepadLastTick = 0;

        void OpenGamepad(SDL_JoystickID pId);
        void ReleaseGamepadInputs();
        void GamepadButton(SDL_GamepadButton pButton, bool pPressed);
        void GamepadClick(size_t pButton, unsigned pSource, bool pPressed);
        void MoveGamepadPointer();
        void QueueGamepadPointer(eEventType pType);
        void QueueGamepadKey(SDL_Scancode pKey, bool pPressed);
        int LargestWindowScale() const;

		cDimension			mOriginalResolution;

		cDimension			mScreenSize;

		uint8				mScaler, mScalerPrevious;

		bool				mWindowMode;
        bool                mHasFocus;
		bool				mResized;
        bool                mFitScene = false;

	protected:


	public:

        class Scene {
            cWindow& mWindow;
            int mPreviousWidth = 0;
            int mPreviousHeight = 0;
            SDL_RendererLogicalPresentation mPreviousMode = SDL_LOGICAL_PRESENTATION_DISABLED;
            bool mPreviousRelative = false;
            bool mAbsolutePointer;

        public:
            Scene(cWindow& pWindow, int pWidth, int pHeight, bool pAbsolutePointer = false);
            ~Scene();
            Scene(const Scene&) = delete;
            Scene& operator=(const Scene&) = delete;

            SDL_FPoint Pointer(const std::optional<cPosition>& pClick) const;
        };

        using Texture = std::unique_ptr<SDL_Texture, decltype(&SDL_DestroyTexture)>;
        Texture CreateTexture(SDL_Surface* pSurface, bool pBilinear) const;

							cWindow();
		virtual				~cWindow();

		void		        CalculateWindowSize();
		int16				CalculateFullscreenSize();

		bool				CanChangeToMultiplier( const int pNewMultiplier );

        bool                Cycle();

        std::vector<cEvent>* EventGet();
		virtual void		EventCheck();
		virtual void		FrameEnd();

		virtual bool		InitWindow( const std::string& pWindowTitle );
			
		virtual void		PositionWindow();

		static constexpr int ViewportBorder = 16;
		virtual void RenderSurface(const cSurface& pImage, FrameView pView = FrameView::Viewport);

		void				WindowIncrease();
		void				WindowDecrease();

        bool                isFullscreen() const;
        bool                UseBilinearFilter() const;
        bool                isGrabbed() const;
		bool				isMouseInside() const;
		bool				isResized() const;
        bool                isMouseButtonPressed_Global() const;

        void				SetMousePosition(const cPosition& pPosition);
        void                SetMousePositionInWindow(float pX, float pY);
		void				SetMouseSpeed(float pSpeed);

		void				SetScreenSize( const cDimension& pDimension );
		void				SetOriginalRes( const cDimension& pDimension );
        void                SetSceneSize(const cDimension& pDimension);
        SDL_FRect           GetViewportRect(FrameView pView = FrameView::Viewport) const;

		void				SetWindowTitle( const std::string& pWindowTitle );
		void				SetWindowSize(const int pMultiplier);
        bool                GetWindowBordersSize(int* pTop, int* pLeft, int* pBottom, int* pRight) const;

		void				ToggleFullscreen(bool pStepDown = false);
		void				ClearResized();

		SDL_Renderer*		GetRenderer() const { return mRenderer; };
		SDL_Window*			GetWindow() const { return mWindow; }

        cPosition           GetWindowPosition() const;
        int32				GetWindowWidth() const;
		int32				GetWindowHeight() const;
        int                 GetScaler() const { return mScaler; }

		cDimension	        GetWindowSize() const;
		cDimension	        GetScreenSize() const { return mScreenSize; }
		bool			    GetWindowMode() const { return mWindowMode; }
        bool                hasFocusEvent() const { return mHasFocus; }
		void				clearFocus() { mHasFocus = false; }
        cDimension          GetScale() const;

		void				SetRelativeMouseMode(bool pEnable);
		void				ToggleVSync(bool pEnabled);
		float				GetRefreshRate();

		
};

class cWindowNull : public cWindow {

public:
	virtual ~cWindowNull() {}
    virtual bool InitWindow(const std::string& pWindowTitle);
};
