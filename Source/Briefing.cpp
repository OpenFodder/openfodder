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

const int16 mBriefing_Helicopter_Offsets_Amiga[30] =
{
  0x0180, 0x0020, 0x0005, 
  0x01A0, 0x0020, 0x001E, 
  0x01C0, 0x0020, 0x0014, 
  0x01E0, 0x0010, 0x0014, 
  0x0000, 0x0008, 0x0014,
  0x0080, 0x0008, 0x003C, 
  0x0100, 0x0008, 0x0014, 
  0x01A0, 0x0004, 0x002E, 
  0x0170, 0x0032, 0x0046,
  -1, -1, -1
};

void cFodder::Briefing_Update_Helicopter()
{
    mBriefingHelicopter_ScreenX = (((int)mHelicopterPosX - 0x20) >> 16);
    mBriefingHelicopter_ScreenY = (((int)mHelicopterPosY) >> 16);

    mBriefingHelicopter_NextUpdateCountdown -= mBriefingHelicopter_TimeScale;

    if (mBriefingHelicopter_NextUpdateCountdown <= 0.0f) {

        mBriefingHelicopter_TargetDirection = mBriefing_Helicopter_Offsets_Amiga[mHelicopterOffsetIndex];
        mBriefingHelicopter_TargetSpeed = mBriefing_Helicopter_Offsets_Amiga[mHelicopterOffsetIndex + 1];
        mBriefingHelicopter_NextUpdateCountdown =
            (float)mBriefing_Helicopter_Offsets_Amiga[mHelicopterOffsetIndex + 2];

        if (mBriefingHelicopter_NextUpdateCountdown <= 0.0f)
            return;

        mHelicopterOffsetIndex += 3;
    }

    mBriefingHelicopter_DirectionIndex &= 0x1FE;
    uint16 bx = mBriefingHelicopter_DirectionIndex;

    float ax = (float)mDirectionVectorTable[(bx / 2) & 0xFF];
    ax /= 4.0f;

    mHelicopterPosX += (ax * mBriefingHelicopter_Speed * mBriefingHelicopter_TimeScale);

    bx += 0x80;
    bx &= 0x1FE;

    ax = (float)mDirectionVectorTable[(bx / 2) & 0xFF];
    ax /= 4.0f;

    mHelicopterPosY += (ax * mBriefingHelicopter_Speed * mBriefingHelicopter_TimeScale);

    bx = mBriefingHelicopter_TargetDirection - mBriefingHelicopter_DirectionIndex;
    bx >>= 5;
    --bx;
    bx ^= 0x0F;
    bx &= 0x0F;

    float al = (float)mDirectionStepTable[bx];
    al *= 4.0f;
    mBriefingHelicopter_DirectionIndex += static_cast<int16>(al * mBriefingHelicopter_TimeScale);
    mBriefingHelicopter_DirectionIndex &= 0x1FE;

    if (mBriefingHelicopter_TargetSpeed != mBriefingHelicopter_Speed) {
        if (mBriefingHelicopter_Speed > mBriefingHelicopter_TargetSpeed)
            mBriefingHelicopter_Speed -= (1.0f * mBriefingHelicopter_TimeScale);
        else
            mBriefingHelicopter_Speed += (1.0f * mBriefingHelicopter_TimeScale);
    }

    if (mVersionCurrent->isCannonFodder1() && mVersionCurrent->isPC())
        mBriefingHelicopter_FrameCounter += 1;

    if (mBriefingHelicopter_FrameCounter >= 4)
        mBriefingHelicopter_FrameCounter = 0;
}

bool cFodder::Briefing_Helicopter_Check()
{
    Music_Increase_Channel_Volume();
    const int targetSteps = static_cast<int>(16.0f / mBriefingHelicopter_TimeScale);
    mBriefingHelicopter_TransitionCounterSeconds += mBriefingHelicopter_TimeScale;

    if (!mMouse_Exit_Loop || !mPhase_Aborted) {

        if (mBriefingHelicopter_ScreenX > 0x30) {

            if (mBriefingHelicopter_TransitionCounterSeconds >= 2.0f) {
                mBriefingHelicopter_TransitionCounterSeconds = 0.0f;
                if (mBriefingHelicopter_Moving < targetSteps) {
                    mBriefingHelicopter_Moving++;
                    mPaletteLevel++;
                    return false;
                }
            }

            if (mBriefingHelicopter_Moving >= targetSteps) {
                Briefing_Update_Helicopter();
            }
            return false;
        }
    }

    bool finished = false;
    if (mBriefingHelicopter_TransitionCounterSeconds >= 2.0f) {
        mBriefingHelicopter_TransitionCounterSeconds = 0.0f;

        if (mBriefingHelicopter_Moving == 0 && mBriefingHelicopter_NotDone) {
            mBriefingHelicopter_NotDone = 0;
            finished = true;
        }
        else {
            if (mBriefingHelicopter_Moving > 0 || mPaletteLevel > 0) {
                mBriefingHelicopter_Moving--;
                mPaletteLevel--;
                mSurface->paletteNew_SetToBlack();
            }
        }
    }

    Briefing_Update_Helicopter();
    return finished;
}

std::string cFodder::Briefing_Get_Mission_Title() {
    std::stringstream Mission;

    if (mGame_Data.mMission_Number == 0) {
        Mission << "OPEN FODDER";
    }
    else {
        Mission << "MISSION ";
        Mission << tool_StripLeadingZero(std::to_string(mGame_Data.mMission_Number));
    }

    return Mission.str();
}

std::string cFodder::Briefing_Get_Phase_Name() {
    if (mGame_Data.mMission_Number == 0)
        return "";

    return mGame_Data.mMission_Current->GetName();
}

/**
 * Draw the Mission Name or the Map Name
 *  Drawing at 0xB5 will cause the Mission Name to be drawn.
 */
void cFodder::Briefing_Draw_Mission_Title(int16 pDrawAtY) {

    // Draw MISSION xx
    {
        std::stringstream Mission;
        Mission << "MISSION ";
        mString_GapCharID = 0x25;
        Mission << tool_StripLeadingZero(std::to_string(mGame_Data.mMission_Number));

        String_Print_Large(Mission.str(), true, 0);
    }

    // Draw Mission Name, or Map 
    {
        std::string Title;

        if (pDrawAtY == 0xB5) {
            Title = mGame_Data.mMission_Current->GetName();

            pDrawAtY += PLATFORM_BASED(0, 0x16);

        }
        else {
            Title = mGame_Data.mPhase_Current->GetName();
        }

        String_Print_Large(Title, true, pDrawAtY);
    }
}

void cFodder::Briefing_Draw_Phase() {
    const char* Str_Brief = "BRIEFING";
    const char* Str_Phase = "PHASE ";
    const char* Str_Of = " OF ";

    mString_GapCharID = 0x25;

    String_Print_Large(Str_Brief, true, 0x4E);

    Briefing_DrawBox(1, 0x49, 0x13E, 0x6B, 0xF3);
    Briefing_DrawBox(0, 0x48, 0x13E, 0x6B, 0xF2);

    mString_GapCharID = 0;

    std::stringstream Phase;

    Phase << Str_Phase << tool_StripLeadingZero(std::to_string(mGame_Data.mMission_Phase));
    Phase << Str_Of << tool_StripLeadingZero(std::to_string(mGame_Data.mMission_Current->NumberOfPhases()));

    String_Print_Small(Phase.str(), 0x1D);

    Phase_Goals_Set();

    int16 DataC = 0x84;
    bool* Goals = mGame_Data.mGamePhase_Data.mGoals_Remaining;

    for (const auto GoalName : mMissionGoal_Titles) {
        if (*Goals++) {

            String_Print_Small(GoalName, DataC - 0x12);
            DataC += 0x0C;
        }
    }
}

void cFodder::Briefing_Show_PreReady() {
    mBriefing_Ready = false;

    if (!mGraphics->GetBriefingObjectivesLayout().mScreenSize.mWidth) {
        if (mVersionCurrent->isDemo() && !mGame_Data.mCampaign.isCustom() && !mGame_Data.mCampaign.isRandom())
            return;
        if (!mVersionCurrent->hasBriefingScreen() && !mGame_Data.mCampaign.isRandom())
            VersionSwitch(mVersionDefault);
    }

    Briefing_FadeIn_Objectives(true);
}

void cFodder::Briefing_FadeIn_Objectives(bool pRefreshPalette) {
    const bool hasSceneLayout = mGraphics->GetBriefingObjectivesLayout().mScreenSize.mWidth != 0;
    if (!hasSceneLayout) {
        mWindow->SetScreenSize(mVersionCurrent->GetScreenSize());
        mSurface->clearBuffer();
        mGraphics->PaletteSet();
    }

    Briefing_Draw_Objectives(mBriefing_Ready);
    Image_FadeIn(pRefreshPalette && !hasSceneLayout);
}

void cFodder::Briefing_KeyPressed(uint8 pKeyCode) {
    if (!mSettingsOverlayActive && mVersionCurrent->isConsole() &&
        (pKeyCode == SDL_SCANCODE_RETURN || pKeyCode == SDL_SCANCODE_KP_ENTER || pKeyCode == SDL_SCANCODE_SPACE))
        mMouse_Exit_Loop = true;

    if (!mParams->mCheatsEnabled)
        return;
    if (pKeyCode == SDL_SCANCODE_F5)
        Game_Save_Autosave();
    else if (pKeyCode == SDL_SCANCODE_F9 && Game_Load_Latest())
        mMouse_Exit_Loop = true;
}

void cFodder::Briefing_Show_Ready() {

    if (mVersionCurrent->isDemo() && !mGame_Data.mCampaign.isCustom() && !mGame_Data.mCampaign.isRandom())
        return;

    mBriefing_Ready = true;
    Briefing_Draw_Objectives(mBriefing_Ready);

    mSurface->Save();
    if (!mVersionCurrent->isConsole())
        mMouse_Exit_Loop = false;

    int netAutoAdvanceTimer = 0;

    do {
        Music_Increase_Channel_Volume();

        if (mPhase_Aborted) {
            mBriefing_Aborted = -1;
            mMouseButtonStatus = -1;
            break;
        }

        Video_Sleep();

        // Network mode: auto-advance after ~3 seconds (150 ticks at 50 Hz).
        // Both machines run the same timer so they stay in sync.
        if (mStartParams->mNetworkEnabled && ++netAutoAdvanceTimer >= 150)
            mMouse_Exit_Loop = true;

    } while (!mMouse_Exit_Loop);

    mMouse_Exit_Loop = false;

    Image_FadeOut();
    Mouse_Setup();
}

void cFodder::Briefing_Set_Objectives_Scene_Size() {
    const auto size = mGraphics->GetBriefingObjectivesLayout().mScreenSize;
    if (size.mWidth) {
        mWindow->SetSceneSize({size.mWidth,
            std::min(size.mHeight, static_cast<unsigned>(mSurface->GetHeight() - 32))});
    }
}

void cFodder::Briefing_Draw_Objectives(bool pReady) {
    const auto layout = mGraphics->GetBriefingObjectivesLayout();
    if (!layout.mScreenSize.mWidth) {
        Briefing_Draw_Mission_Title(0x2C);
        Briefing_Draw_Phase();
        if (pReady)
            Briefing_Draw_With();
        return;
    }

    Briefing_Set_Objectives_Scene_Size();
    const auto screen = mWindow->GetScreenSize();
    mSurface->clearBuffer();
    mSurface->paletteNew_SetToBlack();
    if (!mGraphics->ApplyBriefingFontPalette(*mSurface, false))
        return;

    const int bottom = std::min(220, screen.getHeight() - 3);
    const int width = screen.getWidth();
    Briefing_DrawBox(layout.mLeftMargin, 90, width - layout.mLeftMargin - layout.mRightMargin,
        bottom - 90, cSurface::BriefingFontLineColor);

    const auto draw = [&](const std::string& text, int y, bool large = false, bool underline = false) {
        if (large) {
            const int x = (width - String_MeasureWidth(mFont_Underlined_Width, text)) / 2;
            String_Print_Large(text, underline, x, y);
        } else {
            String_Print_Small_CentreInBox(text, 0, width, y);
        }
    };
    draw(Briefing_Get_Mission_Title(), 3, true, true);
    draw("PHASE " + std::to_string(mGame_Data.mMission_Phase) + " OF " +
        std::to_string(mGame_Data.mMission_Current->NumberOfPhases()), layout.mPhaseY);
    draw(mGame_Data.mPhase_Current->GetName(), 57, true, true);
    draw("BRIEFING", 98, true);
    Phase_Goals_Set();
    int y = 132;
    for (size_t i = 0; i < mMissionGoal_Titles.size(); ++i) {
        if (mGame_Data.mGamePhase_Data.mGoals_Remaining[i]) {
            draw(mMissionGoal_Titles[i], y);
            y += 12;
        }
    }
    if (pReady) {
        const int soldiers = mGame_Data.mGamePhase_Data.mSoldiers_Available;
        draw("WITH " + std::to_string(soldiers) + (soldiers == 1 ? " SOLDIER YOU MUST" : " SOLDIERS YOU MUST"), 118);
        const int recruits = mGame_Data.mRecruits_Available_Count;
        draw(recruits ? std::to_string(recruits) + (recruits == 1 ? " RECRUIT REMAINING" : " RECRUITS REMAINING")
                      : "THIS IS YOUR LAST CHANCE", bottom - 34);
        draw("GO FOR IT", bottom - 17, true);
    }
}

void cFodder::Briefing_Draw_With() {
    std::stringstream With;

    With << "WITH ";
    With << tool_StripLeadingZero(std::to_string(mGame_Data.mGamePhase_Data.mSoldiers_Available));

    if (mGame_Data.mGamePhase_Data.mSoldiers_Available == 1) {
        With << " SOLDIER YOU MUST";
    }
    else {
        With << " SOLDIERS YOU MUST";
    }

    String_Print_Small(With.str(), 0x64);
    With.str("");

    if (!mGame_Data.mRecruits_Available_Count) {
        With << "THIS IS YOUR LAST CHANCE";
    }
    else {
        With << mGame_Data.mRecruits_Available_Count;
        if (mGame_Data.mRecruits_Available_Count == 1)
            With << " RECRUIT REMAINING";
        else
            With << " RECRUITS REMAINING";
    }

    String_Print_Small(With.str(), 0xA8);
    String_Print_Large("GO FOR IT", false, 0xB8);
}

void cFodder::Briefing_DrawBox(int16 pX, int16 pY, int16 pWidth, int16 pHeight, uint8 pColor) {
    pX += 0x10;
    pY += 0x10;

    // Top and Bottom
    Briefing_Draw_Horizontal_Line(pX, pX + pWidth, pY, pColor);

    Briefing_Draw_Horizontal_Line(pX, pX + pWidth, pY + pHeight, pColor);

    // Sides of box
    Briefing_Draw_Vertical_Line(pX, pY + pHeight, pY, pColor);

    Briefing_Draw_Vertical_Line(pX + pWidth, pY + pHeight, pY, pColor);
}

void cFodder::Briefing_Draw_Pixel(int16 pX, int16 pY, uint8 pColor) {
    uint8* di = mSurface->GetSurfaceBuffer();

    di += mSurface->GetWidth() * pY;
    di += pX;
    *di = pColor;
}

void cFodder::Briefing_Draw_Horizontal_Line(int16 pX, int16 pWidth, int16 pY, uint8 pColor) {

    do {
        Briefing_Draw_Pixel(pX, pY, pColor);
        ++pX;
    } while (pX <= pWidth);
}

void cFodder::Briefing_Draw_Vertical_Line(int16 pX, int16 pHeight, int16 pY, uint8 pColor) {

    do {
        Briefing_Draw_Pixel(pX, pY, pColor);
        ++pY;
    } while (pY <= pHeight);
}

int16 cFodder::Briefing_Show() {

	if (mParams->mSkipBriefing)
		return 1;

	if (mVersionCurrent->isDemo() && mVersionDefault->isDemo())
		return 1;

	const bool console = mVersionCurrent->isConsole();

	// Show the Briefing screen for Retail and Custom
	if (mVersionCurrent->hasBriefingScreen() || mCustom_Mode != eCustomMode_None || mGame_Data.mCampaign.isRandom()) {
        
        mBriefing_Screen_Active = true;
        mBriefing_Aborted = 0;
        if (console)
            mMouse_Exit_Loop = false;

        if (!mStartParams->mDisableSound && mVersionCurrent->isPC() && mVersionCurrent->isRetail() &&
            !mVersionCurrent->CanUseAmigaSound())
            mSound->Music_Play(eMusicCue::Briefing);

		Window_UpdateScreenSize();

		// Show the pre ready Briefing Screen
		Briefing_Show_PreReady();

		Map_Load();
		Map_Load_Sprites();

		// Prepare Squads
		Phase_Soldiers_Count();
		mGame_Data.Soldier_Sort();
		Phase_Soldiers_Prepare(false);
		Phase_Soldiers_AttachToSprites();

		mPhase_Aborted = false;

		// Needs to split into cycle function
		Briefing_Show_Ready();

        mBriefing_Screen_Active = false;
        if (console)
            Window_UpdateScreenSize();

		// Aborted?
		if (mBriefing_Aborted == -1) {

			if (mGame_Data.mCampaign.isRandom())
				return -1;// Return to version select

			GameData_Restore();

			mRecruit_Mission_Restarting = true;
			mGame_Data.mMission_Recruitment = -1;
			mPhase_Aborted = true;

			if (!mStartParams->mDisableSound)
				Music_Play(eMusicCue::Recruitment);

			return 0;
		}
	}

	return 1;
}

void cFodder::Briefing_Intro_Helicopter_Start() {
    if (mWindow->GetRefreshRate() > 0)
        mBriefingHelicopter_TimeScale = 60.0f / mWindow->GetRefreshRate();
    else
        mBriefingHelicopter_TimeScale = 1.0f;
    mBriefingHelicopter_TransitionCounterSeconds = 0.0;

    mHelicopterPosX = 0x01500000;
    mHelicopterPosY = 0x001E0000;

    mBriefingHelicopter_Speed = 0;
    mPaletteLevel = 0;
    mBriefingHelicopter_ScreenX = 0xD0;

    mBriefingHelicopter_Moving = 0;
    mHelicopterOffsetIndex = 0;

    mBriefingHelicopter_NextUpdateCountdown = 0;

    Briefing_Update_Helicopter();

    mBriefingHelicopter_FrameCounter = 0;
    mBriefingHelicopter_Moving = 1;
    mBriefingHelicopter_NotDone = -1;

    mBriefingHelicopter_DirectionIndex = 0x180;
    mBriefingHelicopter_TargetDirection = 0x180;
}

void cFodder::Briefing_Intro_Helicopter_Draw_OpenFodder() {
    // Draw OPEN FODDER
    {
        mString_GapCharID = 0x25;
        String_Print_Large("OPEN FODDER", true, 0x01);
    }

    // Draw Mission Name, or Map 
    {
        int16 DrawY = 0xB5;

        DrawY += PLATFORM_BASED(0, 0x16);
        //String_Print_Large("CAMPAIGNS", false, DrawY);
    }
}

void cFodder::Briefing_Intro_Helicopter_Draw_Mission_Name() {

    if (mGame_Data.mMission_Number == 0)
        Briefing_Intro_Helicopter_Draw_OpenFodder();
    else
        Briefing_Draw_Mission_Title(0xB5);
}

void cFodder::Briefing_Play_Mission_Intro() {
    Map_Load();
    Briefing_Intro_Helicopter_Play(false, mMapLoaded->getTileType());
}

void cFodder::Briefing_Intro_Helicopter_Play(const bool pShowHelicopter, eTileTypes pTileset) {

    // Single maps
    if (mCustom_Mode == eCustomMode_Map)
        return;

    if (pTileset >= eTileTypes_Hid)
        pTileset = eTileTypes_Jungle;
    if (!mGraphics->PrepareBriefingAnimation(pTileset, mParams->mSkipBriefing))
        return;
    mMouse_Exit_Loop = false;
    Music_Play(eMusicCue::Briefing);
    Briefing_Intro_Helicopter_Start();

    mSurface->Save();

    // Prior to mission 4, the UFO is not shown on the mission intro
    bool ShowHelicopter = true;
    if (mVersionCurrent->isCannonFodder2() && mGame_Data.mMission_Number < 4 && !pShowHelicopter)
        ShowHelicopter = false;

    mWindow->ToggleVSync(true);
    mVersionPlatformSwitchDisabled = true;
    mGraphics->PlayBriefingAnimation(ShowHelicopter, pTileset, Briefing_Get_Mission_Title(), Briefing_Get_Phase_Name());
    mVersionPlatformSwitchDisabled = false;
    mWindow->ToggleVSync(false);

    Window_UpdateScreenSize();
}
