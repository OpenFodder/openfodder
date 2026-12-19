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

const int16 MOUSE_POSITION_X_ADJUST = -32;
const int16 MOUSE_POSITION_Y_ADJUST = 4;

void cFodder::Mouse_Setup() {

    mDirectMoveKeysHeld[0] = 0;
    mDirectMoveKeysHeld[1] = 0;
    mDirectMoveActive = false;
    mDirectMoveSuppressed = false;
    mDirectMoveDirX = 0;
    mDirectMoveDirY = 0;
    mDirectMoveReissueTicks = 0;
    mDirectMoveInVehicle = false;
    mDirectMoveSquad = -1;
    mDirectMoveLeader = 0;
    mDirectInteractQueued = false;
    mDirectInteractHeld = false;
    mDirectMoveStopQueued = false;

    mMouseMotion.ClearRelative();
    mMouse_EventLastButtonsPressed = 0;
    mGamepadMouseButtons = 0;
    mButtonPressLeft = 0;
    mButtonPressRight = 0;
    mMouseButtonStatus = 0;

    mMouseX = (getCameraWidth() / 2) - 9;
    mMouseY = (getCameraHeight() / 2) - 9;
    mInputMouseX = mMouseX;
    mInputMouseY = mMouseY;
}

void cFodder::Mouse_Cursor_Handle() {
    // Native cursor visibility is maintained by cWindow on the GUI thread,
    // independently of input ticks and relative capture.
	static int32 CaptureBlockFrames = 0;
    static bool MouseCapturedGlobal = false;
    const auto viewport = mWindow->GetViewportRect();
    const auto screen = mWindow->GetScreenSize();
    const float scaleX = viewport.w > 0 && screen.mWidth ? viewport.w / screen.mWidth : 1.0f;
    const float scaleY = viewport.h > 0 && screen.mHeight ? viewport.h / screen.mHeight : 1.0f;
    static bool CursorCaptured = true;
    static cPosition edgePush;
    const int edgePadding = 2;
    constexpr int releaseDistance = 4;
    const uint64 recaptureDelayMs = 150;

	mMouseButtonStatus = mMouse_EventLastButtonsPressed | mGamepadMouseButtons;

    const auto SetInputFromWindowPos = [&](float x, float y) {
        mInputMouseX = static_cast<int>((x - viewport.x) / scaleX) + MOUSE_POSITION_X_ADJUST;
        mInputMouseY = static_cast<int>((y - viewport.y) / scaleY) + MOUSE_POSITION_Y_ADJUST;
    };
    auto UpdateInputFromWindowPos = [&]() {
        float x = 0.0f;
        float y = 0.0f;
        SDL_GetMouseState(&x, &y);
        SetInputFromWindowPos(x, y);
    };

    const auto ReleaseCursor = [&]() {
        CursorCaptured = false;
        edgePush.Clear();
        mMouse_LeftWindow = static_cast<uint64>(SDL_GetTicks());
        mWindow->SetRelativeMouseMode(false);
        SDL_GetRelativeMouseState(nullptr, nullptr);
        mWindow_MouseInside = false;

        if (MouseCapturedGlobal) {
            SDL_CaptureMouse(false);
            MouseCapturedGlobal = false;
        }

        int width = 0, height = 0;
        if (SDL_GetWindowSize(mWindow->GetWindow(), &width, &height) && width > 0 && height > 0) {
            const float x = viewport.x + (mMouseX - MOUSE_POSITION_X_ADJUST) * scaleX;
            const float y = viewport.y + (mMouseY - MOUSE_POSITION_Y_ADJUST) * scaleY;
            mWindow->SetMousePositionInWindow(std::clamp(x, 0.0f, static_cast<float>(width - 1)),
                std::clamp(y, 0.0f, static_cast<float>(height - 1)));
        }
    };

    if (const auto gamepad = mMouseMotion.GetGamepadPosition()) {
        edgePush.Clear();
        SetInputFromWindowPos(static_cast<float>(gamepad->mX), static_cast<float>(gamepad->mY));
        return;
    }

    if (mStartParams->mMouseAlternative) {
        const auto position = mMouseMotion.GetPosition();
        SetInputFromWindowPos(static_cast<float>(position.mX), static_cast<float>(position.mY));
        return;
    }

    if (!mWindow_Focus) {
        edgePush.Clear();
        if (CursorCaptured) {
            CursorCaptured = false;
            mWindow->SetRelativeMouseMode(false);
            SDL_GetRelativeMouseState(nullptr, nullptr);
        }
        mWindow_MouseInside = false;
        if (MouseCapturedGlobal) {
            SDL_CaptureMouse(false);
            MouseCapturedGlobal = false;
        }
        if (mWindow->isMouseInside()) {
            // Register mouse position even when not focused but cursor on window
            UpdateInputFromWindowPos();
        }
        return;
    }

    // An unlocked pointer can cross a letterbox gutter before leaving the window.
    // Recapture it only after it moves back inside the rendered scene.
    if (!CursorCaptured) {
        const uint64 now = static_cast<uint64>(SDL_GetTicks());
        const bool canRecapture = (now - mMouse_LeftWindow) > recaptureDelayMs;
        const bool inside = mWindow_MouseInside || mWindow->isMouseInside();

        if (canRecapture && inside) {
            float wx = 0.0f, wy = 0.0f;
            SDL_GetMouseState(&wx, &wy);
            const bool awayFromEdge =
                wx > viewport.x + edgePadding && wy > viewport.y + edgePadding &&
                wx < viewport.x + viewport.w - edgePadding && wy < viewport.y + viewport.h - edgePadding;
            if (!awayFromEdge)
                return;

            UpdateInputFromWindowPos();
            mMouseX = mInputMouseX;
            mMouseY = mInputMouseY;

            CaptureBlockFrames = 1;
            CursorCaptured = true;
            mWindow->SetRelativeMouseMode(true);
            SDL_GetRelativeMouseState(nullptr, nullptr);
        }
        return;
    }

    if (mWindow->isResized()) {
        mWindow->ClearResized();
        mMouseMotion.ClearRelative();
        edgePush.Clear();
    } else if (CaptureBlockFrames > 0) {
        --CaptureBlockFrames;
        mMouseMotion.ClearRelative();
    } else {
        const auto position = mMouseMotion.ConsumeRelative(mMouseX, mMouseY);
        if (!mParams->mMouseLocked && !mWindow->isFullscreen() && !mMouseButtonStatus) {
            // Reaching an edge leaves the pointer available for controls on that row.
            // Only further motion out of the scene releases capture.
            const auto outside = [](int pTravel, int pCurrent, int pNext, int pMin, int pMax) {
                if (pCurrent == pMin && pNext <= pMin)
                    return std::min(pTravel, 0) + pNext - pMin;
                if (pCurrent == pMax && pNext >= pMax)
                    return std::max(pTravel, 0) + pNext - pMax;
                return 0;
            };
            edgePush.mX = outside(edgePush.mX, mMouseX, position.mX, MOUSE_POSITION_X_ADJUST,
                MOUSE_POSITION_X_ADJUST + screen.getWidth() - 1);
            edgePush.mY = outside(edgePush.mY, mMouseY, position.mY, MOUSE_POSITION_Y_ADJUST,
                MOUSE_POSITION_Y_ADJUST + screen.getHeight() - 1);
            if (std::abs(edgePush.mX) >= releaseDistance || std::abs(edgePush.mY) >= releaseDistance) {
                ReleaseCursor();
                return;
            }
        } else {
            edgePush.Clear();
        }
        mInputMouseX = position.mX;
        mInputMouseY = position.mY;
    }
}

void cFodder::Mouse_ReadInputs() {

    if (mParams->mDemoPlayback) {

        auto State = mGame_Data.mDemoRecorded.GetState(mGame_Data.mDemoRecorded.mTick);
        if (State) {
            mInputMouseX = State->mInputMouseX;
            mInputMouseY = State->mInputMouseY;

            mMouseButtonStatus = State->mMouseButtonStatus;
        }
        else {
            if(mGame_Data.mDemoRecorded.mTick > mGame_Data.mDemoRecorded.GetTotalTicks() + 100 )
                mPhase_Aborted = true;
        }
    }
    else {
        Mouse_Cursor_Handle();
    }

    if (mParams->mDemoRecord && !mParams->mDemoPlayback)
        mGame_Data.mDemoRecorded.AddState(mGame_Data.mDemoRecorded.mTick, cStateRecorded{ mInputMouseX, mInputMouseY, mMouseButtonStatus });

    Mouse_UpdateButtons();

    int16 Data4 = mInputMouseX;

    if (mSidebar_SmallMode == 0)
        goto loc_13B3A;

    if (Data4 >= MOUSE_POSITION_X_ADJUST + 16)
        goto loc_13B58;

    goto loc_13B41;

loc_13B3A:;
    if (Data4 >= MOUSE_POSITION_X_ADJUST)
        goto loc_13B58;

loc_13B41:;
    if (mSidebar_SmallMode)
        Data4 = MOUSE_POSITION_X_ADJUST + 16;
    else
        Data4 = MOUSE_POSITION_X_ADJUST;

    goto loc_13B66;

loc_13B58:;

    if (Data4 > (int16)mWindow->GetScreenSize().getWidth() + MOUSE_POSITION_X_ADJUST - 1)
        Data4 = (int16)mWindow->GetScreenSize().getWidth() + MOUSE_POSITION_X_ADJUST - 1;

loc_13B66:;
    mMouseX = Data4;

    int16 Data0 = mInputMouseY;

    if (Data0 < MOUSE_POSITION_Y_ADJUST)
        Data0 = MOUSE_POSITION_Y_ADJUST;
    else {

        if (Data0 > (int16)mWindow->GetScreenSize().getHeight() + MOUSE_POSITION_Y_ADJUST - 1)
            Data0 = (int16)mWindow->GetScreenSize().getHeight() + MOUSE_POSITION_Y_ADJUST - 1;
    }

    mMouseY = Data0;
}

void cFodder::Mouse_UpdateButtons() {

    mButtonPressLeft = 0;
    if (mMouseButtonStatus & 1) {
        mButtonPressLeft -= 1;
        if (mMouse_Button_Left_Toggle == 0) {
            mMouse_Button_Left_Toggle = -1;
            mMouse_Exit_Loop = true;

            if (mButtonPressRight) {
                mMouse_Button_LeftRight_Toggle = true;
                mMouse_Button_LeftRight_Toggle2 = true;
            }
        }

    }
    else {
        mMouse_Button_LeftRight_Toggle2 = false;
        mMouse_Button_Left_Toggle = 0;
    }

    mButtonPressRight = 0;
    if (mMouseButtonStatus & 2) {
        mButtonPressRight -= 1;
        if (mMouse_Button_Right_Toggle == 0) {
            mSquad_Member_Fire_CoolDown_Override = true;
            mMouse_Button_Right_Toggle = -1;
        }
    }
    else {
        mMouse_Button_Right_Toggle = 0;
    }

}

void cFodder::Mouse_DrawCursor() {
    if (mParams->mDisableVideo)
        return;

    if (mMouseSpriteNew >= 0) {
        mMouseSpriteCurrent = mMouseSpriteNew;
        mMouseSpriteNew = -1;
    }

    if (mGraphics)
        mGraphics->DrawMouseCursor(static_cast<int16>(mMouseX + mMouseX_Offset + SIDEBAR_WIDTH),
            static_cast<int16>(mMouseY + mMouseY_Offset + 12));
}

void cFodder::Mouse_UpdateCursor() {
    int16 Data0, Data4, Data8;

    // Sidebar
    if (mMouseX < 32) {
        mMouseSpriteNew = eSprite_pStuff_Mouse_Cursor;
        mMouseX_Offset = 0;
        mMouseY_Offset = 0;
        return;
    }

    if (!mButtonPressRight) {

        Data0 = mMouseX + (mCameraX >> 16);
        Data4 = mMouseY + (mCameraY >> 16);

        Data0 -= 0x0F;
        Data4 -= 3;

        //loc_30B36
        for (auto& Vehicle : mSprites_HumanVehicles) {

            if (Vehicle->mPosX < 0)
                continue;

            if (!Vehicle->mVehicleEnabled)
                continue;

            // If not human
            if (Vehicle->mPersonType != eSprite_PersonType_Human)
                continue;

            Data8 = Vehicle->mPosX;
            if (Vehicle->mVehicleType == eVehicle_Turret_TerrainImpactMissile)
                goto loc_30BB9;
            if (Vehicle->mVehicleType == eVehicle_Turret_StandardMissile)
                goto loc_30BBE;

        loc_30BB9:;
            Data8 -= 8;
        loc_30BBE:;

            if (Data0 < Data8)
                continue;

            Data8 += mSprite_Width[Vehicle->mSpriteType];
            if (Data0 > Data8)
                continue;

            Data8 = Vehicle->mPosY;
            Data8 -= Vehicle->mHeight;
            Data8 -= mSprite_Height_Top[Vehicle->mSpriteType];
            Data8 -= 0x14;

            if (Data4 < Data8)
                continue;

            Data8 = Vehicle->mPosY;
            Data8 -= Vehicle->mHeight;
            if (Data4 > Data8)
                continue;

            mMouseSetToCursor = -1;

            // Is vehicle off ground
            if (Vehicle->mHeight) {

                // And is current
                if (Vehicle != mSquad_CurrentVehicle)
                    return;

                if (Vehicle->mSheetIndex == 0xA5)
                    return;

                // Show the helicopter land icon
                mMouseSpriteNew = eSprite_pStuff_Mouse_Helicopter;
                mMouseX_Offset = 0;
                mMouseY_Offset = 0;
                return;
            }

            // Is this the vehicle the current squad is in
            if (Vehicle == mSquad_CurrentVehicle)
                mMouseSpriteNew = eSprite_pStuff_Mouse_Arrow_DownRight;
            else
                mMouseSpriteNew = eSprite_pStuff_Mouse_Arrow_UpLeft;

            mMouseX_Offset = 0;
            mMouseY_Offset = 0;
            return;
        }
    }

    if (mMouseSetToCursor) {
        mMouseSetToCursor = 0;
        mMouseSpriteNew = eSprite_pStuff_Mouse_Cursor;
        mMouseX_Offset = 0;
        mMouseY_Offset = 0;
    }
}

// Direct-move: WASD / arrow keys (and therefore the gamepad D-pad) steer
// the selected squad with a rolling target ahead of the leader, on foot or
// in a vehicle, while the mouse keeps aiming and firing exactly as before.
// E interacts (enter/exit vehicle, join squad). Runs on the input
// interrupt, before Mouse_Inputs_Check, so movement continues while fire
// is held. Only active in the keyboard+mouse control scheme (options
// menu, Input page). Gated off for network and demo record/playback:
// neither format carries a move vector yet, so direct movement would
// desync them.

void cFodder::DirectMove_Handle() {
    const uint8 keysHeld = mDirectMoveKeysHeld[0] | mDirectMoveKeysHeld[1];
    const int8 dirX = static_cast<int8>(
        ((keysHeld & (eDirectKey_D | eDirectKey_Right)) ? 1 : 0) -
        ((keysHeld & (eDirectKey_A | eDirectKey_Left)) ? 1 : 0));
    const int8 dirY = static_cast<int8>(
        ((keysHeld & (eDirectKey_S | eDirectKey_Down)) ? 1 : 0) -
        ((keysHeld & (eDirectKey_W | eDirectKey_Up)) ? 1 : 0));

    if (!keysHeld)
        mDirectMoveSuppressed = false;

    const bool eligible =
        mStartParams->mControlScheme == eControlScheme_KeyboardMouse &&
        mPhase_In_Progress && !mPhase_Paused && !mPhase_ShowMapOverview &&
        !mSettingsOverlayActive &&
        mSquad_Selected >= 0 && mSquad_Selected < NETWORK_MAX_SQUADS &&
        mSquad_Leader != INVALID_SPRITE_PTR && mSquad_Leader != 0 &&
        !mStartParams->mNetworkEnabled &&
        !mParams->mDemoPlayback && !mParams->mDemoRecord;
    if (!eligible) {
        mDirectMoveActive = false;
        mDirectInteractQueued = false;
        return;
    }

    // Promote a new leader ourselves when the current one is dead or
    // dying. The engine normally does this in Sprite_Handle_Player_Rank,
    // but that handler bails out while mSquad_Walk_Target_Steps is
    // nonzero -- and the rolling direct target resets that counter to 8
    // every reissue, so it never reaches zero while a key is held. Left
    // alone, mSquad_Leader keeps pointing at the corpse until the sprite
    // slot is destroyed and reused for something else entirely, and the
    // squad and camera then chase whatever inherited the slot.
    // Conditions mirror Sprite_Handle_Player_Rank.
    if (!mSquad_CurrentVehicle &&
        (mSquad_Leader->mSpriteType != eSprite_Player ||
        mSquad_Leader->mIsSinking ||
        (mSquad_Leader->mAnimState &&
         mSquad_Leader->mAnimState < eSprite_Anim_Slide1))) {
        sSprite* leader = 0;
        Squad_UpdateLeader(leader);
        if (mSquad_Selected < 0 ||
            mSquad_Leader == INVALID_SPRITE_PTR || mSquad_Leader == 0) {
            mDirectMoveActive = false;
            mDirectInteractQueued = false;
            return;
        }
    }

    // mSquad_CurrentVehicle is only set once every living member is
    // aboard, so some-but-not-all in a vehicle means boarding is still in
    // progress. Classic input cannot drive or give orders in that window,
    // and direct movement does not either (E below can still cancel it).
    const bool inVehicle = mSquad_CurrentVehicle != 0;
    bool boarding = false;
    if (!inVehicle) {
        sSprite** squad = mSquads[mSquad_Selected];
        for (int16 i = 0; squad && i < 9 && squad[i] != INVALID_SPRITE_PTR &&
                        squad[i] != 0; ++i) {
            if (squad[i]->mInVehicle) {
                boarding = true;
                break;
            }
        }
    }

    // Focus was lost while moving: stop where we are rather than running
    // out the last rolling target.
    if (mDirectMoveStopQueued) {
        mDirectMoveStopQueued = false;
        if (mSquad_Selected == mDirectMoveSquad && !boarding) {
            if (mDirectMoveInVehicle)
                Vehicle_Direct_Target_Set(0, 0);
            else
                Squad_Direct_Target_Set(0, 0);
        }
        mDirectMoveActive = false;
        mDirectMoveDirX = 0;
        mDirectMoveDirY = 0;
        return;
    }

    // A left click only suppresses held move keys when it actually issues a
    // classic order. While firing, Mouse_Inputs_Check ignores the click
    // entirely, and in a vehicle holding left is classic steering that
    // should hand control straight back on release -- neither should cost
    // the player a key re-press. On foot, a real click order still wins
    // until the keys are released.
    if (mButtonPressLeft && !mButtonPressRight &&
        !mMouse_Button_LeftRight_Toggle2 && !boarding) {
        if (inVehicle) {
            mDirectMoveActive = false;
            return;
        }
        if (dirX || dirY)
            mDirectMoveSuppressed = true;
        mDirectMoveActive = false;
        return;
    }
    // E interact: the order it issues (walk to vehicle / join / exit) wins
    // over held move keys until they are all released, like a left click.
    if (mDirectInteractQueued) {
        mDirectInteractQueued = false;
        if (Squad_Direct_Interact() && (dirX || dirY))
            mDirectMoveSuppressed = true;
        mDirectMoveActive = false;
        return;
    }

    if (mDirectMoveSuppressed)
        return;

    if (boarding) {
        mDirectMoveActive = false;
        return;
    }

    if (!dirX && !dirY) {
        if (mDirectMoveActive) {
            // Released: stop. On foot the followers regroup on the leader;
            // in a vehicle the vehicle target becomes its own position.
            if (mSquad_Selected == mDirectMoveSquad) {
                if (mDirectMoveInVehicle)
                    Vehicle_Direct_Target_Set(0, 0);
                else
                    Squad_Direct_Target_Set(0, 0);
            }
            mDirectMoveActive = false;
            mDirectMoveDirX = 0;
            mDirectMoveDirY = 0;
        }
        return;
    }

    // Squad switch, leader death, or entering/leaving a vehicle while keys
    // are held all force an immediate reissue for the new leader.
    const bool contextChanged =
        !mDirectMoveActive || inVehicle != mDirectMoveInVehicle ||
        mSquad_Selected != mDirectMoveSquad ||
        mSquad_Leader != mDirectMoveLeader;
    const bool directionChanged =
        contextChanged || dirX != mDirectMoveDirX || dirY != mDirectMoveDirY;

    if (inVehicle) {
        // No breadcrumb trail to protect: refresh the rolling vehicle
        // target every interrupt so steering tracks the keys exactly.
        Vehicle_Direct_Target_Set(dirX, dirY);
    }
    else {
        if (mDirectMoveReissueTicks > 0)
            --mDirectMoveReissueTicks;
        // Reissue early if the leader is about to reach the rolling target,
        // so he never stalls waiting for the cadence. Reissuing every
        // interrupt would reset follower cooldowns/animation state in
        // Squad_Walk_Target_Set, hence the cadence (~4 engine ticks). In
        // water the leader is slow and target rebuilds reset swim state,
        // so only direction changes and near-target reissue there.
        const bool nearTarget =
            std::abs(mSquad_Leader->mPosX - mSquad_WalkTargetX) < 20 &&
            std::abs(mSquad_Leader->mPosY - mSquad_WalkTargetY) < 20;
        const bool cadenceDue =
            mDirectMoveReissueTicks == 0 && !mSquad_Leader->mInWater;
        if (directionChanged || cadenceDue || nearTarget) {
            Squad_Direct_Target_Set(dirX, dirY);
            mDirectMoveReissueTicks = 12;
        }
    }
    mDirectMoveActive = true;
    mDirectMoveInVehicle = inVehicle;
    mDirectMoveSquad = static_cast<int8>(mSquad_Selected);
    mDirectMoveLeader = mSquad_Leader;
    mDirectMoveDirX = dirX;
    mDirectMoveDirY = dirY;
}

void cFodder::Mouse_Inputs_Check() {
    int16 Data0 = 0;
    int16 Data4 = 0;

    if (mMouseDisabled)
        return;

    if (mPhase_In_Progress)
        Mouse_UpdateCursor();

    if (dword_3A030) {
        // TODO: Function pointer call, but appears not to be used
        //dword_3A030();
        return;
    }

    for (sGUI_Element* Loop_Element = mGUI_Elements;; ++Loop_Element) {

        if (Loop_Element->field_0 == 0)
            break;

        if ((*this.*Loop_Element->field_0)() < 0)
            return;

        Data0 = mGUI_Mouse_Modifier_X + Loop_Element->mX;

        int16 Data4 = mMouseX + 0x20;

        if (Data0 > Data4)
            continue;

        Data0 += Loop_Element->mWidth;
        if (Data0 < Data4)
            continue;

        Data0 = mGUI_Mouse_Modifier_Y;
        Data0 += Loop_Element->mY;
        if (Data0 > mMouseY)
            continue;

        Data0 += Loop_Element->mHeight;
        if (Data0 < mMouseY)
            continue;

        (*this.*Loop_Element->mMouseInsideFuncPtr)();
        return;
    }

    if (!mButtonPressRight)
        goto loc_30814;

    if (mSquad_Selected < 0)
        return;

    if (mMouseSpriteNew < 0) {
        mMouseSpriteNew = eSprite_pStuff_Mouse_Target;
        mMouseX_Offset = -8;
        mMouseY_Offset = -8;
    }
    Squad_Member_Target_Set();
    if (!mSquad_CurrentVehicle)
        return;

loc_30814:;

    if (mSquad_CurrentVehicle) {
        Vehicle_Input_Handle();
        return;
    }

    if (Mouse_Button_Left_Toggled() < 0)
        return;

    if (mMouse_Button_LeftRight_Toggle2)
        return;

    if (mMouseSpriteNew < 0) {
        mMouseSpriteNew = eSprite_pStuff_Mouse_Cursor;
        mMouseX_Offset = 0;
        mMouseY_Offset = 0;
    }

    if (mSquad_Selected < 0) {

        Squad_Member_Click_Check();
        return;
    }

    sSprite** Data24 = mSquads[mSquad_Selected];
    sSprite* Dataa24 = *Data24;

    if (Dataa24 == INVALID_SPRITE_PTR) {
        Squad_Member_Click_Check();
        return;
    }

    if (Dataa24->mInVehicle)
        return;

    if (word_3B2F1)
        word_3B2F1 = 0;
    else
        Squad_Assign_Target_From_Mouse();

    mSquad_Member_Clicked_TroopInSameSquad = 0;
    Squad_Member_Click_Check();

    // If we clicked on a member of the current squad, nothing to do
    if (mSquad_Member_Clicked_TroopInSameSquad)
        return;

    if (mSquad_Leader == INVALID_SPRITE_PTR || mSquad_Leader == 0)
        return;

    Data0 = mMouseX + (mCameraX >> 16);
    Data4 = mMouseY + (mCameraY >> 16);

    Data0 += -22;
    if (Data0 < 0)
        Data0 = 0;

    Data4 += -3;
    if (Data4 < 0)
        Data4 = 3;

    if (Data4 < 3)
        Data4 = 3;

    mCamera_PanTargetX = Data0;
    mCamera_PanTargetY = Data4;

    mMouse_Locked = false;

    for (auto& Troop : mGame_Data.mSoldiers_Allocated) {

        if (Troop.mSprite == INVALID_SPRITE_PTR || Troop.mSprite == 0)
            continue;

        // Not in the squad?
        if (mSquad_Selected != Troop.mSprite->field_32)
            continue;

        Troop.mSprite->field_44 = 0;
        Troop.mSprite->mPosXFrac = 0;
        Troop.mSprite->mPosYFrac = 0;
    }

    int16 Data10 = mSquad_Leader->mPosX;
    int16 Data8 = Data4;
    Data4 = Data0;

    Squad_Walk_Target_Set(Data4, Data8, mSquad_Leader->field_32, Data10);

    // Reset the join target
    for (auto& JoinTargetSquad : mSquad_Join_TargetSquad) {

        if (mSquad_Selected != JoinTargetSquad)
            continue;

        JoinTargetSquad = -1;
    }
}

int16 cFodder::Mouse_Button_Right_Toggled() {

    if (mMouse_Button_Right_Toggle < 0) {
        mMouse_Button_Right_Toggle = 1;
        return 1;
    }

    return -1;
}
