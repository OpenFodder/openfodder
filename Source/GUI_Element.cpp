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
#include "MenuPresentation.hpp"

#include <cctype>

static const size_t SAVE_DIALOG_ROW_Y = 0x3E;
static const size_t SAVE_DIALOG_ROW_H = 0x15;
static const size_t SAVE_SCREEN_ROW_Y = 0x48;
static const size_t SAVE_SCREEN_ROW_H = 0x15;

static std::string GUI_SaveDialog_SafeText(const std::string& pText)
{
    std::string Result;
    bool LastWasSpace = false;

    for (char RawChar : pText)
    {
        unsigned char Char = (unsigned char)RawChar;
        Char = (unsigned char)std::toupper(Char);

        if ((Char >= 'A' && Char <= 'Z') || (Char >= '0' && Char <= '9'))
        {
            Result.push_back((char)Char);
            LastWasSpace = false;
            continue;
        }

        if (!Result.empty() && !LastWasSpace)
        {
            Result.push_back(' ');
            LastWasSpace = true;
        }
    }

    if (!Result.empty() && Result.back() == ' ')
        Result.pop_back();

    return Result;
}

static std::string GUI_SaveDialog_FitText(cFodder* pFodder, const std::string& pText, int pMaxPx)
{
    std::string SafeText = GUI_SaveDialog_SafeText(pText);
    if (!pFodder || pMaxPx <= 0)
        return "";

    std::string Result;
    int Width = 0;
    for (char RawChar : SafeText)
    {
        const unsigned char Char = (unsigned char)RawChar;
        const int CharWidth = (int)mFont_Briefing_Width[Char];
        if (Width + CharWidth > pMaxPx)
            break;

        Result.push_back((char)Char);
        Width += CharWidth;
    }

    while (!Result.empty() && Result.back() == ' ')
        Result.pop_back();

    return Result;
}

static std::string GUI_SaveDialog_FormatDate(uint64 pTimestamp)
{
    if (!pTimestamp)
        return "DATE UNKNOWN";

    const char* Months[] = {
        "JAN", "FEB", "MAR", "APR", "MAY", "JUN",
        "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"
    };

    std::time_t Time = (std::time_t)pTimestamp;
    std::tm LocalTime;
#ifdef WIN32
    if (localtime_s(&LocalTime, &Time) != 0)
        return "DATE UNKNOWN";
#else
    std::tm* LocalTimePtr = std::localtime(&Time);
    if (!LocalTimePtr)
        return "DATE UNKNOWN";
    LocalTime = *LocalTimePtr;
#endif

    std::ostringstream Result;
    const int MonthIndex = (LocalTime.tm_mon >= 0 && LocalTime.tm_mon < 12) ? LocalTime.tm_mon : 0;
    Result << LocalTime.tm_mday << " ";
    Result << Months[MonthIndex] << " ";
    Result << (LocalTime.tm_year + 1900) << " ";
    if (LocalTime.tm_hour < 10)
        Result << "0";
    Result << LocalTime.tm_hour;
    if (LocalTime.tm_min < 10)
        Result << "0";
    Result << LocalTime.tm_min;

    return Result.str();
}

static void GUI_SaveDialog_PrintLine(cFodder* pFodder, const std::string& pText, size_t pX1, size_t pX2, size_t pY)
{
    const int MaxPx = (int)pX2 - (int)pX1 - 2;
    pFodder->String_Print_Small_LeftInBox(GUI_SaveDialog_FitText(pFodder, pText, MaxPx), pX1, pX2, pY, 0);
}

static void GUI_SaveDialog_PrintCentre(cFodder* pFodder, const std::string& pText, size_t pX1, size_t pX2, size_t pY)
{
    const int MaxPx = (int)pX2 - (int)pX1 - 2;
    const std::string Text = GUI_SaveDialog_FitText(pFodder, pText, MaxPx);
    const int32 TextWidth = pFodder->String_MeasureWidth(mFont_Briefing_Width, Text);
    int32 X = (int32)pX1 + (((int32)pX2 - (int32)pX1) - TextWidth) / 2;
    if (X < (int32)pX1)
        X = (int32)pX1;

    pFodder->String_Print(mFont_Briefing_Width, 0, (size_t)X, pY, Text);
}

static void GUI_SaveDialog_DrawBoxText(cFodder* pFodder,
    const std::string& pText,
    size_t pX1,
    size_t pX2,
    size_t pY,
    size_t pColorShadow,
    size_t pColorPrimary,
    eTextAlign pAlign,
    size_t pPadPx)
{
    pFodder->mGUI_Temp_X = (int16)pX1;
    pFodder->mGUI_Temp_Y = (int16)pY;
    const int32 Width = (int32)pX2 - (int32)pX1;
    pFodder->mGUI_Temp_Width = (int16)((Width > 0) ? Width : 0);

    const int MaxPx = (int)pX2 - (int)pX1 - ((int)pPadPx * 2);
    const std::string Text = GUI_SaveDialog_FitText(pFodder, pText, MaxPx);
    const int32 TextWidth = pFodder->String_MeasureWidth(mFont_Briefing_Width, Text);

    int32 TextX = (int32)pX1 + (int32)pPadPx;
    if (pAlign == eTextAlign::Right)
        TextX = (int32)pX2 - (int32)pPadPx - TextWidth;
    else if (pAlign == eTextAlign::Centre)
        TextX = (int32)pX1 + (Width - TextWidth) / 2;

    if (TextX < (int32)pX1)
        TextX = (int32)pX1;

    pFodder->String_Print(mFont_Briefing_Width, 0, (size_t)TextX, pY, Text);

    if (!pFodder->mGUI_Draw_LastHeight)
        pFodder->mGUI_Draw_LastHeight = 6;

    pFodder->GUI_Box_Draw(pColorShadow, pColorPrimary);
}

static void GUI_SaveDialog_DrawDetails(cFodder* pFodder, const sSavedGame* pSave, size_t pX1, size_t pX2, size_t pY1, const std::string& pEmptyText = "NO SAVES")
{
    const size_t BoxH = 0x60;
    const size_t TextX1 = pX1 + 5;
    const size_t TextX2 = pX2 - 5;

    pFodder->Briefing_DrawBox((int16)pX1, (int16)pY1, (int16)(pX2 - pX1), (int16)BoxH, 0xF3);
    pFodder->Briefing_DrawBox((int16)(pX1 - 1), (int16)(pY1 - 1), (int16)(pX2 - pX1), (int16)BoxH, 0xF2);

    if (!pSave)
    {
        GUI_SaveDialog_PrintCentre(pFodder, pEmptyText, pX1, pX2, pY1 + 0x28);
        return;
    }

    std::ostringstream Mission;
    Mission << "MISSION " << pSave->mMissionNumber << " PHASE " << pSave->mMissionPhase;

    std::ostringstream Troops;
    Troops << "TROOPS " << pSave->mTroopsAvailable;

    const std::string MissionName = pSave->mMissionName.size() ? pSave->mMissionName : Mission.str();

    GUI_SaveDialog_PrintLine(pFodder, "SELECTED SAVE", TextX1, TextX2, pY1 + 0x06);
    GUI_SaveDialog_PrintLine(pFodder, pSave->mName, TextX1, TextX2, pY1 + 0x16);
    GUI_SaveDialog_PrintLine(pFodder, Mission.str(), TextX1, TextX2, pY1 + 0x28);
    GUI_SaveDialog_PrintLine(pFodder, MissionName, TextX1, TextX2, pY1 + 0x38);
    GUI_SaveDialog_PrintLine(pFodder, Troops.str(), TextX1, TextX2, pY1 + 0x4A);
    GUI_SaveDialog_PrintLine(pFodder, GUI_SaveDialog_FormatDate(pSave->mTimestamp), TextX1, TextX2, pY1 + 0x58);
}

static int16 GUI_SaveDialog_VisibleCount(cFodder* pFodder)
{
    int16 VisibleCount = pFodder->mGUI_Select_File_Count - pFodder->mGUI_Select_File_CurrentIndex;
    if (VisibleCount < 0)
        VisibleCount = 0;
    if (VisibleCount > pFodder->mGUI_Select_File_ShownItems)
        VisibleCount = pFodder->mGUI_Select_File_ShownItems;

    return VisibleCount;
}

static void GUI_SaveDialog_ClampSelectedIndex(cFodder* pFodder, bool pAllowNoSelection)
{
    const int16 VisibleCount = GUI_SaveDialog_VisibleCount(pFodder);
    if (VisibleCount <= 0)
    {
        pFodder->mGUI_Select_File_SelectedFileIndex = pAllowNoSelection ? -1 : 0;
        return;
    }

    if (pFodder->mGUI_Select_File_SelectedFileIndex < 0)
    {
        if (!pAllowNoSelection)
            pFodder->mGUI_Select_File_SelectedFileIndex = 0;
        return;
    }

    if (pFodder->mGUI_Select_File_SelectedFileIndex >= VisibleCount)
        pFodder->mGUI_Select_File_SelectedFileIndex = VisibleCount - 1;
}

static int GUI_SaveDialog_SelectedIndex(cFodder* pFodder, const std::vector<sSavedGame>& pSave)
{
    if (pFodder->mGUI_Select_File_SelectedFileIndex < 0)
        return -1;

    const int SelectedIndex = pFodder->mGUI_Select_File_CurrentIndex + pFodder->mGUI_Select_File_SelectedFileIndex;
    if (SelectedIndex < 0 || SelectedIndex >= (int)pSave.size())
        return -1;

    return SelectedIndex;
}

static const sSavedGame* GUI_SaveDialog_SelectedSave(cFodder* pFodder, const std::vector<sSavedGame>& pSave)
{
    const int SelectedIndex = GUI_SaveDialog_SelectedIndex(pFodder, pSave);
    return (SelectedIndex >= 0) ? &pSave[(size_t)SelectedIndex] : 0;
}

static void GUI_SaveDialog_DrawRows(cFodder* pFodder,
    const std::vector<sSavedGame>& pSave,
    size_t pX1,
    size_t pX2,
    size_t pRowY,
    size_t pRowH,
    void(cFodder::*pButtonFunc)())
{
    auto FileIT = pSave.begin() + pFodder->mGUI_Select_File_CurrentIndex;
    const int16 VisibleCount = GUI_SaveDialog_VisibleCount(pFodder);

    for (int16 DataC = 0; DataC < VisibleCount && FileIT != pSave.end(); ++DataC, ++FileIT)
    {
        const bool Selected = (DataC == pFodder->mGUI_Select_File_SelectedFileIndex);
        const size_t RowY = pRowY + (DataC * pRowH);
        const size_t Shadow = Selected ? 0xF2 : 0xB2;
        const size_t Primary = Selected ? 0xF3 : 0xB3;
        const std::string SaveName = GUI_SaveDialog_FitText(pFodder, FileIT->mName, (int)(pX2 - pX1 - 8));

        GUI_SaveDialog_DrawBoxText(pFodder, SaveName, pX1, pX2, RowY, Shadow, Primary, eTextAlign::Left, 4);
        pFodder->GUI_Button_Setup(pButtonFunc);
    }
}

static bool GUI_SaveDialog_SelectRow(cFodder* pFodder, size_t pRowY, size_t pRowH)
{
    int16 Data0 = pFodder->mMouseY;

    Data0 -= (int16)pRowY;
    if (Data0 < 0)
        return false;

    Data0 /= (int16)pRowH;

    const int16 VisibleCount = GUI_SaveDialog_VisibleCount(pFodder);
    if (Data0 >= VisibleCount)
        return false;

    pFodder->mGUI_Select_File_SelectedFileIndex = Data0;
    return true;
}

/* Amiga Format Menu Buttons */
const sGUI_Element mAfx_Buttons[] = {
    {&cFodder::GUI_Button_NoAction, 0x6B, 0x6B, 0x4A, 0x6B, &cFodder::GUI_Button_NoAction2},
    {&cFodder::GUI_Button_NoAction, 0x01, 0x9E, 0x1B, 0x63, &cFodder::GUI_Button_SelectMap0},
    {&cFodder::GUI_Button_NoAction, 0xA1, 0x9C, 0x1B, 0x63, &cFodder::GUI_Button_SelectMap1},
    {&cFodder::GUI_Button_NoAction, 0x02, 0x9D, 0x81, 0x63, &cFodder::GUI_Button_SelectMap0},
    {&cFodder::GUI_Button_NoAction, 0xA1, 0x9D, 0x81, 0x63, &cFodder::GUI_Button_SelectMap1},
    {0}};

/* Cannon Fodder Plus Menu Buttons */
const sGUI_Element mPlus_Buttons[] = {
    {&cFodder::GUI_Button_NoAction, 0x6B, 0x6B, 0x4A, 0x6B, &cFodder::GUI_Button_SelectQuiz},
    {&cFodder::GUI_Button_NoAction, 0x01, 0x9E, 0x1B, 0x63, &cFodder::GUI_Button_SelectMap0},
    {&cFodder::GUI_Button_NoAction, 0xA1, 0x9C, 0x1B, 0x63, &cFodder::GUI_Button_SelectMap1},
    {&cFodder::GUI_Button_NoAction, 0x02, 0x9D, 0x81, 0x63, &cFodder::GUI_Button_SelectMap2},
    {&cFodder::GUI_Button_NoAction, 0xA1, 0x9D, 0x81, 0x63, &cFodder::GUI_Button_SelectMap3},
};

/* Amiga Action Menu Buttons */
const sGUI_Element mAmigaAction_Buttons[] = {
    {&cFodder::GUI_Button_NoAction, 0x6B, 0x6B, 0x4A, 0x6B, &cFodder::GUI_Button_NoAction2},
    {&cFodder::GUI_Button_NoAction, 0x01, 0x9E, 0x1B, 0x63, &cFodder::GUI_Button_SelectMap0},
    {&cFodder::GUI_Button_NoAction, 0xA1, 0x9C, 0x1B, 0x63, &cFodder::GUI_Button_SelectMap1},
    {&cFodder::GUI_Button_NoAction, 0x02, 0x9D, 0x81, 0x63, &cFodder::GUI_Button_SelectMap2},
    {&cFodder::GUI_Button_NoAction, 0xA1, 0x9D, 0x81, 0x63, &cFodder::GUI_Button_SelectMap3},
};

/* Cannon Fodder Plus Quiz Buttons */
const sGUI_Element mPlusQuiz_Buttons[] = {
    {&cFodder::GUI_Button_NoAction, 0x0BD, 0x19, 0x5B, 0x48, &cFodder::GUI_Button_ExitMenu},
    {&cFodder::GUI_Button_NoAction, 0x0B2, 0x1C, 0xA2, 0x33, &cFodder::GUI_Button_ExitMenu},
    {&cFodder::GUI_Button_NoAction, 0x000, 0x31, 0x03, 0x1E, &cFodder::GUI_Button_Quiz_2},
    {&cFodder::GUI_Button_NoAction, 0x10C, 0x31, 0x03, 0x1E, &cFodder::GUI_Button_Quiz_3},
    {&cFodder::GUI_Button_NoAction, 0x000, 0x31, 0xD6, 0x1E, &cFodder::GUI_Button_Quiz_4},
    {&cFodder::GUI_Button_NoAction, 0x10C, 0x31, 0xD6, 0x1E, &cFodder::GUI_Button_Quiz_5},
    {&cFodder::GUI_Button_NoAction, 0x02A, 0x32, 0x10, 0xC9, &cFodder::GUI_Button_Quiz_6},
    {&cFodder::GUI_Button_NoAction, 0x05B, 0x27, 0x1F, 0xB4, &cFodder::GUI_Button_Quiz_7},
    {&cFodder::GUI_Button_NoAction, 0x081, 0x1E, 0x25, 0xA7, &cFodder::GUI_Button_Quiz_8},
    {&cFodder::GUI_Button_NoAction, 0x09E, 0x1F, 0x24, 0xB1, &cFodder::GUI_Button_Quiz_9},
    {&cFodder::GUI_Button_NoAction, 0x0BC, 0x2B, 0x21, 0xAA, &cFodder::GUI_Button_Quiz_10},
    {&cFodder::GUI_Button_NoAction, 0x0E6, 0x3B, 0x13, 0xCE, &cFodder::GUI_Button_Quiz_11},
};

// Sidebar (small) font colour-variant pstuff sprite-slot bases.
//
// pstuff.lbm carries 26 letter sprites per colour variant:
//   [0] Normal:    slots 0x29..0x42  (white-ish)
//   [1] Selected:  slots 0x4D..0x66  (gold/yellow — highlighted troop)
//   [2] Inactive:  slots 0x71..0x8A  (grey — non-current squad)
// Indexed via mSidebar_Font_ColorBase (set in GUI_Sidebar_TroopList_Name_Draw).
const int8 mSidebar_Font_ColorBases[] = {
    0x29, 0x4D, 0x71
};

const int16 mGUI_Squad_Icons[3] = {
    0,
    1,
    2};

const int16 mGUI_Squad_Split_Icons[] = {
    0, 3, 4, // Squad 0
    6, 1, 5, // Squad 1
    8, 7, 2  // Squad 2
};

const int16 mGUI_Squad_Active_Icons[] = {
    149, 150, 151,
    152, 153, 154,
    155, 156, 157,
    158, 158};

const int16 mGUI_Squad_Inactive_Icons[] = {
    159, 160, 161, 162, 163, 164, 165, 166, 167, 168,
    168};

// Left value is vehicle ID type
const sGUI_SquadVehicleIcon mGUI_Squad_Vehicle_Icons[] = {
    {eVehicle_Turret_TerrainImpactMissile, 2},
    {eVehicle_Turret_StandardMissile, 3},
    {eVehicle_Jeep, 4},
    {eVehicle_JeepRocket, 5},
    {eVehicle_Tank, 6},
    {eVehicle_Helicopter, 7},
    {eVehicle_Helicopter_Grenade, 8},
    {eVehicle_Helicopter_Missile, 9},
    {eVehicle_Helicopter_Homing, 10},
    {-1}};

void cFodder::GUI_Sidebar_Grenades_Draw()
{
    int16 Data0 = mGUI_Loop_Squad_Current;
    int16 Data8, DataC, Data4, Data10;

    if (!mSquad_Grenades[mGUI_Loop_Squad_Current])
        goto loc_2ED63;

    if (mSquad_CurrentWeapon[mGUI_Loop_Squad_Current] != eWeapon_Grenade)
        goto loc_2ED63;

    if (!mGUI_Loop_Is_CurrentSquad)
    {
    loc_2ED63:;
        Data0 = 0xC4;
    }
    else
    {
        Data0 = 0xC3;
    }

    // Draw Grenade Icon
    Data8 = 0;
    DataC = mGUI_Loop_Draw_Y;
    DataC += 0x0E;

    mGraphics->Sidebar_Copy_Sprite_To_ScreenBufPtr(Data0, Data8, DataC);

    Data0 = mSquad_Grenades[mGUI_Loop_Squad_Current];
    if (!Data0)
        return;

    Data4 = 0;
    Data8 = 0x0D;
    DataC = mGUI_Loop_Draw_Y;
    DataC += 0x19;
    Data10 = 0xAF;

    if (mSquad_CurrentWeapon[mGUI_Loop_Squad_Current] != eWeapon_Grenade)
        goto loc_2EDF7;

    if (mGUI_Loop_Is_CurrentSquad)
        goto loc_2EDFD;

loc_2EDF7:;
    Data10 = 0xB9;

loc_2EDFD:;
    GUI_Sidebar_Number_Draw(Data0, Data4, Data8, DataC, Data10);
}

void cFodder::GUI_Prepare_Button_Grenade()
{
    if (!mGUI_Loop_Is_CurrentSquad)
        return;

    sGUI_Element *NewElement = mGUI_NextFreeElement;
    NewElement->field_0 = &cFodder::GUI_Button_NoAction;
    NewElement->mX = 0;
    NewElement->mWidth = 0x0C;
    NewElement->mY = mGUI_Loop_Draw_Y + 0x0E;
    NewElement->mHeight = 0x14;
    NewElement->mMouseInsideFuncPtr = &cFodder::GUI_Handle_Button_Grenades;

    ++NewElement;
    GUI_ClearElement(NewElement);
}

void cFodder::GUI_Handle_Button_Grenades()
{

    if (Mouse_Button_Left_Toggled() < 0)
        return;

    if (!GUI_Sidebar_SelectedTroops_Count())
    {
        Squad_Select_Grenades();
        return;
    }

    ++mSquad_Grenade_SplitMode;
    if (mSquad_Grenade_SplitMode >= (eSquad_Weapon_Split_None + 1))
        mSquad_Grenade_SplitMode = eSquad_Weapon_Split_All;

    GUI_Sidebar_Grenades_Split_Draw();
}

void cFodder::GUI_Sidebar_TroopList_Draw()
{

    int16 Data0 = 0;
    int8 Data4 = mSquads_TroopCount[mGUI_Loop_Squad_Current];
    int16 DataC = mGUI_Loop_Draw_Y;

    int8 Data4_Saved = Data4;

    DataC += 0x22;
    Data4 -= 1;
    if (Data4 < 0)
        goto loc_2F1BC;

    for (; Data4 >= 0; --Data4)
    {

        if (!mGUI_Loop_Is_CurrentSquad)
            Data0 = 0xAB;
        else
            Data0 = 0xA9;

        mGraphics->Sidebar_Copy_Sprite_To_ScreenBufPtr(Data0, 0, DataC);
        DataC += 0x0C;
    }
loc_2F1BC:;

    mGUI_Squad_NextDraw_Y = DataC;
    Data4 = Data4_Saved;
    if (Data4 < 0)
        return;

    mSidebar_Draw_Y = mGUI_Loop_Draw_Y + 0x22;

    // Loop the squad
    for (auto &Troop : mGame_Data.mSoldiers_Allocated)
    {

        sSprite *Data34 = Troop.mSprite;

        if (Data34 == INVALID_SPRITE_PTR || Data34 == 0)
            continue;

        if (mGUI_Loop_Squad_Current != Data34->field_32)
            continue;

        // If sliding, or entering a vehicle, or invincible
        if (Data34->mAnimState >= eSprite_Anim_Slide1 || (Data34->field_75 & eSprite_Flag_Invincibility))
            goto loc_2F25C;

        // If hit/dying, no longer render the troop name
        if (Data34->mAnimState != eSprite_Anim_None)
            continue;

    loc_2F25C:;

        mGraphics->Sidebar_Copy_Sprite_To_ScreenBufPtr(Troop.mRank + 9, 0x00, mSidebar_Draw_Y);
        mGraphics->Sidebar_Copy_Sprite_To_ScreenBufPtr(Troop.mRank + 9, 0x23, mSidebar_Draw_Y);

        const sRecruit *Data28 = Recruit_Get(Troop.mRecruitID);
        if (!mGUI_Loop_Is_CurrentSquad)
            Data0 = 2;
        else
            Data0 = Troop.mSelected & 1;

        // loc_2F318
        GUI_Sidebar_TroopList_Name_Draw(Data0, 0x23, mSidebar_Draw_Y + 2, Data28->mName);
        mSidebar_Draw_Y += 0x0C;
    }
}

void cFodder::GUI_Sidebar_TroopList_Name_Draw(int16 pColorVariant, int16 /*pData8*/, int16 pY, const char *pName)
{
    // pColorVariant indexes mSidebar_Font_ColorBases — 0=Normal, 1=Selected,
    // 2=Inactive — and chooses the pstuff sprite-slot base for the letters.
    // mSidebar_Font_ColorBase is captured in the network snapshot, so
    // assigning it here keeps the rendered colour visible to the joiner.
    mSidebar_Font_ColorBase = mSidebar_Font_ColorBases[pColorVariant];

    // Count drawable characters: stop at NUL, and additionally stop at the
    // first space when truncation is set to the legacy 5-char troop-name
    // limit. Longer truncation budgets (used by mission overlays such as
    // "TIME TO DIE") run the loop full-length and only break on NUL.
    int16 charCount = 0;
    for (; charCount <= mSidebar_Name_TruncateAt; ++charCount) {
        if (mSidebar_Name_TruncateAt == 5 && pName[charCount] == 0x20)
            break;
        if (pName[charCount] == 0)
            break;
    }

    // Centre the run inside the sidebar's 0x30-pixel column. Each sidebar-
    // font letter is 4 px wide (`charCount << 2`), so the leading X offset
    // is half the leftover column width. mSidebar_Name_CenterX is held on
    // the class so the network snapshot replays the same offset on the
    // joiner; Recruits.cpp's name-list draw uses the same member.
    const int16 nameWidthPx = (int16)(charCount << 2);
    mSidebar_Name_CenterX = (uint16)((0x30 - nameWidthPx) >> 1);

    for (int16 i = 0; i <= mSidebar_Name_TruncateAt; ++i) {
        const char ch = pName[i];
        if (ch == 0 || ch == 0x20)
            continue;

        const int16 spriteSlot = (int16)((ch - 0x41) + mSidebar_Font_ColorBase);
        const int16 letterX    = (int16)((i << 2) + mSidebar_Name_CenterX);

        mGraphics->Sidebar_Copy_Sprite_To_ScreenBufPtr(spriteSlot, letterX, pY);
    }
}

void cFodder::GUI_Sidebar_SquadIcon_Update()
{

    GUI_Sidebar_SquadIcon_Set();
    GUI_Sidebar_SquadIcon_Current_Draw();
}

void cFodder::GUI_Sidebar_SquadIcon_Current_Draw()
{

    int16 Data0 = mGUI_Squad_Icon[mGUI_Loop_Squad_Current];

    const int16 *Data20 = mGUI_Squad_Active_Icons;

    if (!mGUI_Loop_Is_CurrentSquad)
        Data20 = mGUI_Squad_Inactive_Icons;

    Data0 = Data20[Data0];
    int16 Data8 = 0x0C;
    int16 DataC = mGUI_Loop_Draw_Y;
    DataC += 0x0E;

    mGraphics->Sidebar_Copy_Sprite_To_ScreenBufPtr(Data0, Data8, DataC);
}

int16 cFodder::GUI_Sidebar_SquadIcon_Set()
{
    int16 Data1C = 0;
    sSprite *Vehicle = 0;
    const sGUI_SquadVehicleIcon *SquadIcon = mGUI_Squad_Vehicle_Icons;

    // No Troops in Squad?
    if (!mSquads_TroopCount[mGUI_Loop_Squad_Current])
        return 0;

    // More than 1 troop in squad?
    if (mSquads_TroopCount[mGUI_Loop_Squad_Current] != 1)
        Data1C = 1;

    // Squad not in vehicle?
    if (!mSquad_CurrentVehicles[mGUI_Loop_Squad_Current])
        goto loc_2F593;

    Vehicle = mSquad_CurrentVehicles[mGUI_Loop_Squad_Current];

    for (;; ++SquadIcon)
    {
        if (SquadIcon->mVehicleType < 0)
            goto loc_2F593;

        if (Vehicle->mVehicleType == SquadIcon->mVehicleType)
            goto loc_2F586;
    }
loc_2F586:;
    Data1C = SquadIcon->mIconID;

loc_2F593:;

    // has status changed?
    if (Data1C == mGUI_Squad_Icon[mGUI_Loop_Squad_Current])
        return 0;

    mGUI_Squad_Icon[mGUI_Loop_Squad_Current] = Data1C;
    return -1;
}

void cFodder::GUI_Sidebar_Draw()
{
    Mission_Final_TimeToDie();
    GUI_Sidebar_SquadIcons_Draw();

    int16 Data0 = 2;
    int16 Data4 = 2;

    int8 *Data20 = &mGUI_RefreshSquadGrenades[2]; // byte_3AC35;
    int8 *Data24 = &mGUI_RefreshSquadRockets[2];  // byte_3AC3B;
    int16 *Data28 = mSquad_Grenades;
    int16 *Data2C = mSquad_Rockets;
    int16 *Data30 = mSquad_CurrentWeapon;

    for (Data0 = 2; Data0 >= 0; --Data0)
    {

        if (!*Data20)
            goto loc_2F67A;

        if (*(Data28 + Data4))
            goto loc_2F67A;

        if (*(Data30 + Data4) != 1)
            goto loc_2F67A;

        *(Data30 + Data4) = 3;
        *Data24 = -1;

    loc_2F67A:;
        if (!*Data24)
            goto loc_2F6B7;

        if (*(Data2C + Data4))
            goto loc_2F6B7;

        if (*(Data30 + Data4) != 3)
            goto loc_2F6B7;

        *(Data30 + Data4) = 1;
        *(Data20) = -1;

    loc_2F6B7:;
        --Data20;
        --Data24;
        Data4--;
    }

    Data20 = &mGUI_RefreshSquadGrenades[2];
    Data24 = &mGUI_RefreshSquadRockets[2];

    for (int16 Data0 = 2; Data0 >= 0; --Data0, --Data20, --Data24)
    {

        if (!*Data20)
            goto loc_2F707;

        *Data20 = 0;

        GUI_Sidebar_Grenades_Draw(Data0);

    loc_2F707:;

        if (!*Data24)
            continue;

        *Data24 = 0;

        GUI_Sidebar_Rockets_Draw(Data0);
    }
}

void cFodder::GUI_Sidebar_SquadIcons_Draw()
{

    mGUI_Loop_Squad_Current = 0;

    for (mGUI_Loop_Squad_Current = 0; mGUI_Loop_Squad_Current < 3; ++mGUI_Loop_Squad_Current)
    {

        mGUI_Loop_Draw_Y = word_3AC2D[mGUI_Loop_Squad_Current];

        if (!mSquads_TroopCount[mGUI_Loop_Squad_Current])
            continue;

        mGUI_Loop_Is_CurrentSquad = 0;

        if (mGUI_Loop_Squad_Current == mSquad_Selected)
            mGUI_Loop_Is_CurrentSquad = -1;

        if (GUI_Sidebar_SquadIcon_Set())
            GUI_Sidebar_SquadIcon_Current_Draw();
    }
}

void cFodder::GUI_Sidebar_Grenades_CurrentSquad_Draw()
{
    GUI_Sidebar_Grenades_Draw(mSquad_Selected);
}

void cFodder::GUI_Sidebar_Grenades_Split_Draw()
{
    GUI_Sidebar_Grenades_CurrentSquad_Draw();
    GUI_Sidebar_Squad_Split_Icon_Draw();
}

void cFodder::Mission_Final_TimeToDie()
{

    // Retail CF1 only
    if (!mVersionCurrent->isRetail() || !mVersionCurrent->isCannonFodder1())
        return;

    if (!(mGame_Data.mMission_Number == 24 && mGame_Data.mMission_Phase == 6))
        return;

    ++mMission_Final_TimeToDie_Ticker;
    if (mMission_Final_TimeToDie_Ticker < 40)
        return;

    mMission_Final_TimeToDie_Ticker = 0;

    --mMission_Final_TimeRemain;
    if (mMission_Final_TimeRemain < 0)
        mMission_Final_TimeRemain = 0;

    if (mParams->mDisableVideo)
        return;

    for (unsigned int Y = 0x1000; Y < 0x1500; ++Y)
    {

        mSidebar_Screen_Buffer[Y] = 0;
    }

    mSidebar_Name_TruncateAt = 11;

    GUI_Sidebar_TroopList_Name_Draw(0, 0, 0xB7, "TIME TO DIE ");

    GUI_Sidebar_Number_Draw(mMission_Final_TimeRemain, 0, 0x30, 0xC0, 0xAF);

    mSidebar_Name_TruncateAt = 0x05;
}

void cFodder::GUI_Sidebar_Grenades_Draw(int16 pData0)
{

    int16 Data4 = word_3AC2D[pData0];

    GUI_Loop_Draw_Prepare(pData0, Data4);
    GUI_Sidebar_Grenades_Draw();

    if (!mSquad_Grenades[mGUI_Loop_Squad_Current])
        return;

    if (!mGUI_Loop_Is_CurrentSquad)
        return;

    if (!GUI_Sidebar_SelectedTroops_Count())
        return;

    // Grenades not selected
    if (mSquad_Grenade_SplitMode == eSquad_Weapon_Split_None)
        return;

    int16 Data0 = 0xC7;
    Data0 += mSquad_Grenade_SplitMode;

    int16 Data8 = 0;
    int16 DataC = mGUI_Loop_Draw_Y;
    DataC += 0x0E;

    mGraphics->Sidebar_Copy_Sprite_To_ScreenBufPtr(Data0, Data8, DataC);
}

void cFodder::GUI_Sidebar_Rockets_CurrentSquad_Draw()
{

    GUI_Sidebar_Rockets_Draw(mSquad_Selected);
}

void cFodder::GUI_Sidebar_Rockets_Draw(int16 pData0)
{

    int16 Data4 = word_3AC2D[pData0];
    GUI_Loop_Draw_Prepare(pData0, Data4);
    GUI_Sidebar_Rockets_Draw();

    if (!mSquad_Rockets[mGUI_Loop_Squad_Current])
        return;

    if (!mGUI_Loop_Is_CurrentSquad)
        return;

    if (!GUI_Sidebar_SelectedTroops_Count())
        return;

    if (mSquad_Rocket_SplitMode == eSquad_Weapon_Split_None)
        return;

    pData0 = 0xC7;
    pData0 += mSquad_Rocket_SplitMode;

    int16 Data8 = 0x24;
    int16 DataC = mGUI_Loop_Draw_Y;
    DataC += 0x0E;

    mGraphics->Sidebar_Copy_Sprite_To_ScreenBufPtr(pData0, Data8, DataC);
}

int16 cFodder::GUI_Sidebar_SelectedTroops_Count()
{

    int16 Data10 = 0;
    for (auto &Troop : mGame_Data.mSoldiers_Allocated)
    {

        if (Troop.mSprite == INVALID_SPRITE_PTR || Troop.mSprite == 0)
            continue;

        if (mSquad_Selected != Troop.mSprite->field_32)
            continue;

        if (!(Troop.mSelected & 1))
            continue;

        Data10++;
    }

    int16 Data0 = mSquads_TroopCount[mSquad_Selected];
    if (Data10 == Data0)
        return 0;

    if (Data10)
        return Data10;

    Data0 = 0;
    return 0;
}

void cFodder::GUI_Sidebar_Setup()
{

    int16 Data0 = mGUI_Sidebar_Setup++;

    switch (Data0)
    {
    case 0: // loc_2FA05
        GUI_Sidebar_Render_BackBufferOnce();
        break;

    case 1: // loc_2FA1D
        GUI_Sidebar_MapButton_Prepare();
        break;

    case 2: // loc_2FA44
        GUI_Sidebar_Squad0_Prepare();
        break;

    case 3: // loc_2FA5B
        GUI_Sidebar_Squad1_Prepare();
        break;

    case 4: // loc_2FA75
        GUI_Sidebar_Squad2_Prepare();
        break;

    case 5: // loc_2FA8F
        GUI_Sidebar_Ready();
        break;

    case 6:
        mGUI_Sidebar_Setup = -1;
        return;

    default:
        std::cout << "GUI_Sidebar_Setup(): Missing Function " << Data0;
        break;
    }
}

void cFodder::GUI_Sidebar_Render_BackBufferOnce()
{
    mMouseDisabled = -1;

    if (word_3AC51)
        return;

    Sidebar_Render_To_BackBuffer();
    word_3AC51 = -1;
}

void cFodder::GUI_Sidebar_MapButton_Prepare()
{
    mGUI_NextFreeElement = mGUI_Elements;

    Sidebar_Clear_ScreenBufferPtr();

    GUI_Sidebar_MapButton_RenderWrapper();
}

void cFodder::GUI_Sidebar_Squad0_Prepare()
{
    mGUI_Squad_NextDraw_Y = 0;

    GUI_Sidebar_Prepare(0, 0);
}

void cFodder::GUI_Sidebar_Squad1_Prepare()
{
    int16 Data4 = mGUI_Squad_NextDraw_Y;
    if (Data4)
        Data4 += 5;

    GUI_Sidebar_Prepare(1, Data4);
}

void cFodder::GUI_Sidebar_Squad2_Prepare()
{
#ifdef OPENFODDER_ENABLE_NETWORK
    if (mStartParams && mStartParams->mNetworkEnabled)
    {
        const bool KeepPrivatePvPSquads =
            Network_IsPvPMode(mStartParams->mNetworkGameMode) &&
            !Network_IsAvatarMode(mStartParams->mNetworkGameMode);
        if (KeepPrivatePvPSquads)
            return;

        word_3AC2D[2] = 0;
        for (int Squad = NETWORK_MAX_PLAYERS; Squad < NETWORK_MAX_SQUADS; ++Squad) {
            mSquads_TroopCount[Squad] = 0;
            if (mSquads[Squad])
                mSquads[Squad][0] = INVALID_SPRITE_PTR;
        }
        return;
    }
#endif

    int16 Data4 = mGUI_Squad_NextDraw_Y;

    if (Data4)
        Data4 += 5;

    GUI_Sidebar_Prepare(2, Data4);
}

void cFodder::GUI_Sidebar_Ready()
{
    GUI_Sidebar_Add_Sidebar_Overlay();
    Sidebar_Render_To_ScreenBuffer();

    word_3AC51 = 0;
    mMouseDisabled = 0;
    mMouse_Button_LeftRight_Toggle = false;
}

void cFodder::GUI_Sidebar_Rockets_Draw()
{
    int16 Data0, Data8, DataC, Data4, Data14, Data10;

    if (!mSquad_Rockets[mGUI_Loop_Squad_Current])
        goto loc_2FAF6;

    if (mSquad_CurrentWeapon[mGUI_Loop_Squad_Current] != eWeapon_Rocket)
        goto loc_2FAF6;

    if (!mGUI_Loop_Is_CurrentSquad)
    {
    loc_2FAF6:;
        Data0 = 0xC6;
    }
    else
    {
        Data0 = 0xC5;
    }

    // loc_2FB04
    Data8 = 0x20;
    DataC = mGUI_Loop_Draw_Y;
    DataC += 0x0E;
    mGraphics->Sidebar_Copy_Sprite_To_ScreenBufPtr(Data0, Data8, DataC);

    Data0 = mSquad_Rockets[mGUI_Loop_Squad_Current];
    if (!Data0)
        return;

    Data4 = 0x24;
    Data8 = 0x0D;
    DataC = mGUI_Loop_Draw_Y;
    DataC += 0x19;
    Data14 = mGUI_Loop_Squad_Current;

    if (mSquad_CurrentWeapon[Data14] != eWeapon_Rocket)
        goto loc_2FB8A;

    Data10 = 0xAF;
    if (!mGUI_Loop_Is_CurrentSquad)
    {
    loc_2FB8A:;
        Data10 = 0xB9;
    }

    GUI_Sidebar_Number_Draw(Data0, Data4, Data8, DataC, Data10);
}

void cFodder::GUI_Prepare_Button_Rockets()
{

    if (!mGUI_Loop_Is_CurrentSquad)
        return;

    sGUI_Element *NewElement = mGUI_NextFreeElement;
    NewElement->field_0 = &cFodder::GUI_Button_NoAction;
    NewElement->mX = 0x24;
    NewElement->mWidth = 0x0C;
    NewElement->mY = mGUI_Loop_Draw_Y + 0x0E;
    NewElement->mHeight = 0x14;
    NewElement->mMouseInsideFuncPtr = &cFodder::GUI_Handle_Button_Rockets;
    ++NewElement;

    GUI_ClearElement(NewElement);
}

void cFodder::GUI_Handle_Button_Rockets()
{

    if (Mouse_Button_Left_Toggled() < 0)
        return;

    if (!GUI_Sidebar_SelectedTroops_Count())
    {
        Squad_Select_Rockets();
        return;
    }

    ++mSquad_Rocket_SplitMode;

    if (mSquad_Rocket_SplitMode >= (eSquad_Weapon_Split_None + 1))
        mSquad_Rocket_SplitMode = eSquad_Weapon_Split_All;

    GUI_Sidebar_Rockets_Refresh_CurrentSquad_Wrapper();
}

void cFodder::GUI_Prepare_Button_TroopName()
{

    if (mSquad_Selected != mGUI_Loop_Squad_Current)
        return;

    for (int16 Data4 = 2; Data4 >= 0; --Data4)
    {
        if (!mSquads_TroopCount[Data4])
            goto loc_2FCF4;
    }

    return;

loc_2FCF4:;
    mGUI_TroopName_DrawOffset = mGUI_Loop_Draw_Y;
    sGUI_Element *Element = mGUI_NextFreeElement;

    Element->field_0 = &cFodder::GUI_Button_NoAction;
    Element->mX = 0;
    Element->mWidth = 0x2F;
    Element->mY = mGUI_Loop_Draw_Y + 0x22;

    Element->mHeight = mSquads_TroopCount[mSquad_Selected] * 0x0C;
    Element->mMouseInsideFuncPtr = &cFodder::GUI_Handle_Button_TroopName;

    ++Element;
    GUI_ClearElement(Element);
}

void cFodder::GUI_Handle_Button_TroopName()
{

    if (Mouse_Button_Left_Toggled() < 0)
    {
        if (Mouse_Button_Right_Toggled() < 0)
            return;
    }

    if (mSquad_Selected < 0)
        return;

    int16 Data0 = mMouseY;
    Data0 -= mGUI_Mouse_Modifier_Y;
    Data0 -= mGUI_TroopName_DrawOffset;
    Data0 -= 0x22;
    Data0 /= 0x0C;

    if (Data0 >= mSquads_TroopCount[mSquad_Selected])
        return;

    word_3A3BF = Data0;

    sMission_Troop *Troop = mGame_Data.mSoldiers_Allocated;
    int16 Data8 = word_3A3BF;

    for (int16 Data1C = 7; Data1C >= 0; --Data1C, ++Troop)
    {

        sSprite *Data34 = Troop->mSprite;

        if (Data34 == INVALID_SPRITE_PTR || Data34 == 0)
            continue;

        if (mSquad_Selected != Data34->field_32)
            continue;

        --Data8;
        if (Data8 < 0)
            break;
    }

    Troop->mSelected ^= 1;

    const sRecruit *Data28 = Recruit_Get(Troop->mRecruitID);
    Data0 = Troop->mSelected & 1;
    Data8 = word_3A3BF;
    Data8 *= 0x0C;

    Data8 += mGUI_TroopName_DrawOffset;
    Data8 += 0x24;

    int16 DataC = Data8;

    GUI_Sidebar_TroopList_Name_Draw(Data0, Data8, DataC, Data28->mName);
    GUI_Sidebar_RocketSplit_Refresh();
    GUI_Sidebar_GrenadeSplit_Refresh();
}

int16 cFodder::GUI_Squad_Split_SelectedTroops()
{

    if (!GUI_Sidebar_SelectedTroops_Count())
        return 0;

    int16 Data0;
    for (Data0 = 0; Data0 < 3; ++Data0)
    {
        if (!mSquads_TroopCount[Data0])
            goto loc_2FF79;
    }
    return 0;

loc_2FF79:;
    int16 Data14 = Data0;

    mSquad_JoiningTo = mSquad_Selected;
    int16 Data10 = Data14;

    sMapTarget *Dataa34 = mSquad_WalkTargets[Data10];
    Dataa34->asInt = -1;

    for (auto &Troop : mGame_Data.mSoldiers_Allocated)
    {

        if (Troop.mSprite == INVALID_SPRITE_PTR || Troop.mSprite == 0)
            continue;

        if (mSquad_Selected != Troop.mSprite->field_32)
            continue;

        if (!(Troop.mSelected & 1))
            continue;

        Troop.mSprite->field_32 = Data14;
        Troop.mSprite->mNextWalkTargetIndex = 0;
        Troop.mSprite->mFinishedWalking = 0;
        Troop.mSprite->field_44 = 0;
        Troop.mSprite->mTargetY += 4;
    }

    mSquad_Selected = Data14;
    Mission_Troops_Clear_Selected();

    return -1;
}

void cFodder::GUI_Sidebar_MapButton_RenderWrapper()
{

    // Don't display the map button on the final map
    if (mVersionCurrent->isRetail() && mVersionCurrent->isCannonFodder1())
    {
        if ((mGame_Data.mMission_Number == 24 && mGame_Data.mMission_Phase == 6))
            return;
    }

    // No the map overview button in the Demo versions
    if (mVersionCurrent->isDemo() && !mVersionCurrent->isCustom())
        return;

    mGUI_Sidebar_MapButton_Prepared = 0;
    GUI_Sidebar_MapButton_Render();
}

void cFodder::GUI_Sidebar_Number_Draw(int16 pNumber, int16 pX, int16 pData8, int16 pY, int16 pData10)
{
    pData10 -= 0x1A;

    std::stringstream Tmp;
    Tmp << tool_StripLeadingZero(std::to_string(pNumber));

    String_CalculateWidth(pData8, mFont_Sidebar_Width, Tmp.str());
    mGUI_Print_String_To_Sidebar = -1;
    String_Print(mFont_Sidebar_Width, pData10, mGUI_Temp_X + pX, pY, Tmp.str());

    mGUI_Print_String_To_Sidebar = 0;
}

int16 cFodder::Mouse_Button_Left_Toggled()
{
    if (mMouse_Button_Left_Toggle >= 0)
        return -1;

    mMouse_Button_Left_Toggle = 1;
    return 1;
}

void cFodder::GUI_Sidebar_Squad_Split_Icon_Draw()
{
    int16 EmptySquadID;

    // Loop each squad
    for (EmptySquadID = 0; EmptySquadID < 3; ++EmptySquadID)
    {

        // Find an empty squad
        if (!mSquads_TroopCount[EmptySquadID])
        {

            if (mSquad_Selected < 0)
                return;

            // 3 Icons per Squad Slot
            int16 SquadIcon = (mSquad_Selected * 3);

            // Split into squad
            SquadIcon += EmptySquadID;

            int16 SplitIconID = mGUI_Squad_Split_Icons[SquadIcon];

            mGraphics->Sidebar_Copy_Sprite_To_ScreenBufPtr(SplitIconID, 0, mGUI_Loop_Draw_Y);
            return;
        }
    }
}

void cFodder::GUI_Draw_Frame_8(int32 pSpriteType, int32 pFrame, const size_t pPositionX, const size_t pPositionY)
{
    auto SheetData = Sprite_Get_Sheet(pSpriteType, pFrame);

    mVideo_Draw_PaletteIndex = SheetData->mPalleteIndex & 0xFF;
    mVideo_Draw_FrameDataPtr = SheetData->GetGraphicsPtr();

    mVideo_Draw_PosX = (int16)(pPositionX + 0x10);
    mVideo_Draw_PosY = (int16)(pPositionY + 0x10);
    mVideo_Draw_Columns = SheetData->mColCount;
    mVideo_Draw_Rows = SheetData->mRowCount;

    if (SheetData->mRowCount > mGUI_Draw_LastHeight)
        mGUI_Draw_LastHeight = SheetData->mRowCount;

    if (Sprite_OnScreen_Check())
        mGraphics->Video_Draw_8();
}

void cFodder::GUI_Draw_Frame_16(int16 pSpriteType, int16 pFrame, const size_t pPosX, const size_t pPosY)
{
    auto SheetData = Sprite_Get_Sheet(pSpriteType, pFrame);

    mVideo_Draw_PaletteIndex = SheetData->mPalleteIndex & 0xFF;
    mVideo_Draw_FrameDataPtr = SheetData->GetGraphicsPtr();

    mVideo_Draw_PosX = (int16)(pPosX + 0x10);
    mVideo_Draw_PosY = (int16)(pPosY + 0x10);
    mVideo_Draw_Columns = SheetData->mColCount;
    mVideo_Draw_Rows = SheetData->mRowCount;
    mVideo_Draw_ColumnsMax = 0x140;

    if (Sprite_OnScreen_Check())
        mGraphics->Video_Draw_16();
}

void cFodder::GUI_Render_Text_Centred(const char *pText, const size_t pPosY)
{

    String_CalculateWidth(320, mFont_Recruit_Width, pText);
    String_Print(mFont_Recruit_Width, 0x0D, mGUI_Temp_X, pPosY, pText);
}

void cFodder::GUI_Handle_Button_ShowOverview()
{

    if (mPhase_Finished)
        return;

    if (Mouse_Button_Left_Toggled() < 0)
        return;

    mPhase_ShowMapOverview = -1;
}

void cFodder::GUI_Sidebar_GrenadeSplit_Refresh()
{

    if (GUI_Sidebar_SelectedTroops_Count())
    {

        if (word_3AC4B < 0)
            return;

        word_3AC4B = -1;
        GUI_Sidebar_Grenades_Split_Draw();
        return;
    }

    if (!word_3AC4B)
        return;

    word_3AC4B = 0;
    mSquad_Grenade_SplitMode = 1;

    GUI_Sidebar_Grenades_CurrentSquad_Draw();
    Sidebar_Render_SquadIcon();
}

void cFodder::GUI_Sidebar_RocketSplit_Refresh()
{

    if (GUI_Sidebar_SelectedTroops_Count())
    {

        if (word_3AC4D < 0)
            return;

        word_3AC4D = -1;
        GUI_Sidebar_Rockets_Refresh_CurrentSquad_Wrapper();
        return;
    }

    if (word_3AC4D)
    {
        word_3AC4D = 0;
        mSquad_Rocket_SplitMode = eSquad_Weapon_Split_Half;

        GUI_Sidebar_Rockets_CurrentSquad_Draw();
    }
}

void cFodder::GUI_Sidebar_Rockets_Refresh_CurrentSquad_Wrapper()
{
    GUI_Sidebar_Rockets_CurrentSquad_Draw();
}

void cFodder::GUI_Sidebar_MapButton_Render()
{

    if (mGUI_Sidebar_MapButton_Prepared)
        return;

    sGUI_Element *Element = mGUI_NextFreeElement;
    Element->field_0 = &cFodder::GUI_Button_NoAction;
    Element->mX = 0;

    Element->mY = (getCameraHeight() - 0x0B); // PLATFORM_BASED(189, 214);
    Element->mWidth = 0x2F;
    Element->mHeight = 0x0B;
    Element->mMouseInsideFuncPtr = &cFodder::GUI_Handle_Button_ShowOverview;

    mGraphics->Sidebar_Copy_Sprite_To_ScreenBufPtr(0xD0, Element->mX, Element->mY);

    ++Element;

    GUI_ClearElement(Element);
    mGUI_Sidebar_MapButton_Prepared = -1;
}

void cFodder::GUI_Element_Reset()
{

    mGUI_NextFreeElement = mGUI_Elements;

    for (uint16 x = 0; x < 42; ++x)
    {
        mGUI_Elements[x].field_0 = 0;
        mGUI_Elements[x].mX = 0;
        mGUI_Elements[x].mWidth = 0;
        mGUI_Elements[x].mY = 0;
        mGUI_Elements[x].mHeight = 0;
        mGUI_Elements[x].mMouseInsideFuncPtr = 0;
        mGUI_Elements[x].mCtx = 0;
        mGUI_Elements[x].mAction = -1;
        mGUI_Elements[x].mArg = -1;
        mGUI_Elements[x].mOnClick = 0;
    }
}

void cFodder::GUI_Button_Draw_Small(const std::string pText, const size_t pY, const size_t pColorShadow, const size_t pColorPrimary)
{
    String_Print_Small(pText, pY);

    GUI_Box_Draw(pColorShadow, pColorPrimary);
}

void cFodder::GUI_Button_Draw_SmallAt(const std::string pText, const size_t pX, const size_t pY, const size_t pColorShadow, const size_t pColorPrimary)
{
    String_Print_Small(pText, pX, pY);

    mGUI_Temp_X = (int16)pX;
    mGUI_Temp_Y = (int16)pY;

    GUI_Box_Draw(pColorShadow, pColorPrimary);
}

void cFodder::GUI_Button_Draw(std::string pText, const size_t pY, const size_t pColorShadow, const size_t pColorPrimary)
{
    std::transform(pText.begin(), pText.end(), pText.begin(), ::toupper);

    GUI_Render_Text_Centred(pText.c_str(), pY);

    GUI_Box_Draw(pColorShadow, pColorPrimary);
}

void cFodder::GUI_Box_Draw(const size_t pColorShadow, const size_t pColorPrimary)
{

    int16 X = mGUI_Temp_X;
    int16 Y = mGUI_Temp_Y;
    int16 Width = mGUI_Temp_Width;
    int16 Height = mGUI_Draw_LastHeight;

    Briefing_DrawBox(X - 2, Y - 2, Width + 4, Height + 5, (uint8)pColorPrimary);
    Briefing_DrawBox(X - 3, Y - 3, Width + 4, Height + 5, (uint8)pColorShadow);
}

sGUI_Element *cFodder::GUI_Button_Setup(void (cFodder::*pFunction)())
{
    sGUI_Element *Element = mGUI_NextFreeElement;

    Element->field_0 = &cFodder::GUI_Button_NoAction;

    Element->mX = mGUI_Temp_X - 3;
    Element->mWidth = mGUI_Temp_Width + 4;
    Element->mY = mGUI_Temp_Y;
    Element->mHeight = mGUI_Draw_LastHeight + 5;
    Element->mMouseInsideFuncPtr = pFunction;
    Element->mAction = -1;
    Element->mArg = -1;

    auto nextEl = Element;
    ++nextEl;
    nextEl->field_0 = 0;
    mGUI_NextFreeElement = nextEl;
    return Element;
}

sGUI_Element *cFodder::GUI_Button_Setup_New(GuiFn pFn, void *pCtx, int16 pAction, int16 pArg)
{
    sGUI_Element *Element = GUI_Button_Setup(0);

    Element->mCtx = pCtx;
    Element->mOnClick = pFn;
    Element->mAction = pAction;
    Element->mArg = pArg;
    return Element;
}

namespace {
std::string SelectSingleMap(cFodder& game, const std::vector<std::string>& maps) {
    const auto previousCallback = game.mInterruptCallback;
    game.mInterruptCallback = []() {};
    game.mPhase_In_Progress = false;
    // Custom has no map graphics. Build the scene with its real retail data.
    const auto* retail = game.mVersions->GetRetail(game.mVersionCurrent->mPlatform, game.mVersionCurrent->mGame);
    if (!retail) { game.mInterruptCallback = previousCallback; return {}; }
    game.VersionSwitch(retail);
    game.Phase_EngineReset();
    game.mPhase_Aborted = false;
    game.MainMenu_CreateBackground();
    game.MainMenu_PrepareScenery();
    game.Camera_Reset();
    game.MapTiles_ResetScrollState();
    game.mMapTile_Ptr += 3 * sizeof(uint16);
    game.Mouse_Setup();
    game.mMouse_Button_Left_Toggle = 0;
    game.mKeyCode = game.mInput_LastKey = 0;
    struct Selection {
        int selected = 0;
        int page = 0;
        int count = 0;
        bool done = false;
        bool cancelled = false;
    } state;
    state.count = (int)maps.size();
    constexpr int pageSize = 5;
    const int extra = game.mVersionCurrent->isAmiga() ? 25 : 0;
    const auto pageBy = [&](int delta) {
        state.page = std::max(0, std::min(state.page + delta * pageSize,
                             state.count ? ((state.count - 1) / pageSize) * pageSize : 0));
        state.selected = state.page;
    };
#ifdef OPENFODDER_SETUP_DIAGNOSTICS
    std::string lastPreview;
#endif
    game.mInterruptCallback = [&]() {
        {
            MenuPresentation::Frame frame(game);
            MenuPresentation::Title(game, "SINGLE MAP", "CHOOSE A MISSION TO PLAY");
            if (maps.empty()) {
                game.String_Print_Small_CentreInBox("NO CUSTOM MAPS FOUND", 14, 306, 89 + extra / 2);
                game.String_Print_Small_CentreInBox("ADD .MAP FILES TO DATA/CUSTOM/MAPS", 14, 306, 110 + extra / 2);
            }
            for (int row = 0; row < pageSize && state.page + row < state.count; ++row) {
                const int index = state.page + row;
                const auto& file = maps[index];
                const auto label = file.substr(0, file.find_last_of('.'));
                MenuPresentation::Button(game, label, 22, 298, 62 + extra / 2 + row * 18,
                                         index == state.selected);
                game.GUI_Button_Setup_New([](void* ctx, int16, int16 index) {
                    static_cast<Selection*>(ctx)->selected = index;
                }, &state, 0, (int16)index);
            }
            if (state.count > pageSize) {
                for (int direction : {-1, 1}) {
                    const bool enabled = direction < 0 ? state.page > 0 : state.page + pageSize < state.count;
                    if (!enabled) continue;
                    MenuPresentation::Button(game, direction < 0 ? "PREVIOUS" : "NEXT",
                        direction < 0 ? 22 : 170, direction < 0 ? 150 : 298, 155 + extra / 2);
                    game.GUI_Button_Setup_New([](void* ctx, int16, int16 delta) {
                        auto& state = *static_cast<Selection*>(ctx);
                        state.page += delta * 5;
                        state.selected = state.page;
                    }, &state, 0, (int16)direction);
                }
            }
            MenuPresentation::Button(game, "BACK", 14, 145, 175 + extra);
            game.GUI_Button_Setup_New([](void* ctx, int16, int16) {
                auto& state = *static_cast<Selection*>(ctx);
                state.cancelled = state.done = true;
            }, &state);
            if (!maps.empty()) {
                MenuPresentation::Button(game, "START MISSION", 165, 306, 175 + extra);
                game.GUI_Button_Setup_New([](void* ctx, int16, int16) {
                    static_cast<Selection*>(ctx)->done = true;
                }, &state);
            }
        }
#ifdef OPENFODDER_SETUP_DIAGNOSTICS
        if (const char* output = std::getenv("OPENFODDER_MENU_FAMILY_PREVIEW")) {
            const std::string name = maps.empty() ? "single-empty" : state.page ? "single-next" : "single-map";
            if (lastPreview != name) {
                game.mSurface->palette_SetFromNew();
                game.mSurface->surfaceSetToPalette();
                game.mSurface->draw();
                game.mSurface->SavePng(std::string(output) + "/" + name + ".png");
                lastPreview = name;
            }
        }
#endif
        game.mGraphics->SetActiveSpriteSheet(eGFX_IN_GAME);
        game.Mouse_DrawCursor();
    };
    game.mGraphics->PaletteSet();
    game.mSurface->palette_FadeTowardNew();
    game.mInterruptCallback();
    while (!state.done && !game.mExit) {
        if (game.mSurface->isPaletteAdjusting()) game.mSurface->palette_FadeTowardNew();
        if (game.Mouse_Button_Left_Toggled() >= 0) game.GUI_Handle_Element_Mouse_Check(game.mGUI_Elements);
        if (game.mPhase_EscapeKeyAbort || game.mPhase_Aborted) {
            game.mPhase_EscapeKeyAbort = game.mPhase_Aborted = false;
            state.cancelled = state.done = true;
        }
        if (game.mMouse_EventLastWheel.mY) {
            pageBy(game.mMouse_EventLastWheel.mY > 0 ? -1 : 1);
            game.mMouse_EventLastWheel.mY = 0;
        }
        MenuPresentation::Animate(game);
        game.Video_Sleep();
    }
    game.mInterruptCallback = previousCallback;
    game.mMouse_Button_Left_Toggle = 0;
    game.mMouse_EventLastButtonsPressed = 0;
    game.mKeyCode = game.mKeyCodeAscii = game.mInput_LastKey = 0;
    game.mGUI_SaveLoadAction = state.cancelled || game.mExit ? 1 : 2;
    return state.cancelled || game.mExit || maps.empty() ? std::string() : maps[state.selected];
}
}

std::string cFodder::GUI_Select_File(const char *pTitle, const std::vector<sSavedGame> &pSave, const std::vector<std::string> &pMaps, bool pSaveDialog)
{
    if (!pSaveDialog && pSave.empty()) return SelectSingleMap(*this, pMaps);

    mPhase_Aborted = false;
    mGUI_SaveLoadAction = 0;

    mGraphics->SetActiveSpriteSheet(eGFX_RECRUIT);

    mGUI_Select_File_CurrentIndex = 0;
    mGUI_Select_File_SelectedFileIndex = 0;
    mGUI_Select_File_Count = (pSaveDialog || pSave.size() != 0) ? (int16)pSave.size() : (int16)pMaps.size();

    do
    {
        size_t YOffset = PLATFORM_BASED(0, 25);

        mSurface->clearBuffer();
        GUI_Element_Reset();
        GUI_Render_Text_Centred(pTitle, 0x0C);

        GUI_Button_Draw("UP", 0x24);
        GUI_Button_Setup(&cFodder::GUI_Button_Load_Up);

        GUI_Button_Draw("DOWN", 0x99 + YOffset);
        GUI_Button_Setup(&cFodder::GUI_Button_Load_Down);

        if (pSaveDialog)
        {
            mGraphics->SetActiveSpriteSheet(eGFX_BRIEFING);

            if (mGUI_Select_File_Count > 0)
            {
                GUI_SaveDialog_DrawBoxText(this, "LOAD", 0x26, 0x66, 0xB3 + YOffset, 0xBF, 0xBC, eTextAlign::Centre, 2);
                GUI_Button_Setup(&cFodder::GUI_Button_Load_Selected);

                GUI_SaveDialog_DrawBoxText(this, "DELETE", 0x78, 0xC0, 0xB3 + YOffset, 0xBF, 0xBC, eTextAlign::Centre, 2);
                GUI_Button_Setup(&cFodder::GUI_Button_Delete_Selected);
            }

            GUI_SaveDialog_DrawBoxText(this, "BACK", 0xD2, 0x112, 0xB3 + YOffset, 0xBF, 0xBC, eTextAlign::Centre, 2);
            GUI_Button_Setup(&cFodder::GUI_Button_Load_Exit);
        }
        else
        {
            GUI_Button_Draw("CONTINUE GAME", 0xB3 + YOffset);
            GUI_Button_Setup(&cFodder::GUI_Button_Load_Exit);
        }

        mSurface->Save();

        int16 DataC = 0;

        if (pSaveDialog)
        {
            const size_t ListX1 = 0x12;
            const size_t ListX2 = 0x94;
            const size_t DetailX1 = 0xA2;
            const size_t DetailX2 = 0x132;
            const size_t DetailY = 0x36;

            GUI_SaveDialog_ClampSelectedIndex(this, false);
            if (mGUI_Select_File_Count > 0)
            {
                GUI_SaveDialog_DrawRows(this, pSave, ListX1, ListX2, SAVE_DIALOG_ROW_Y, SAVE_DIALOG_ROW_H, &cFodder::GUI_Button_Save_Filename);
                GUI_SaveDialog_DrawDetails(this, GUI_SaveDialog_SelectedSave(this, pSave), DetailX1, DetailX2, DetailY);
            }
            else
            {
                GUI_SaveDialog_DrawDetails(this, 0, DetailX1, DetailX2, DetailY);
                GUI_SaveDialog_PrintCentre(this, "NO SAVES FOUND", ListX1, ListX2, 0x66);
            }

            mGraphics->SetActiveSpriteSheet(eGFX_RECRUIT);
        }
        // Draw the raw files list?
        else if (!pSave.size())
        {
            auto FileIT = pMaps.begin() + mGUI_Select_File_CurrentIndex;

            for (; DataC < mGUI_Select_File_ShownItems && FileIT != pMaps.end(); ++DataC)
            {
                size_t Pos = FileIT->find_first_of(".");

                GUI_Button_Draw(FileIT->substr(0, Pos), 0x3E + (DataC * 0x15), 0xB2, 0xB3);
                GUI_Button_Setup(&cFodder::GUI_Button_Filename);
                ++FileIT;
            }
        }
        else
        {
            // Or the save game list
            auto FileIT = pSave.begin() + mGUI_Select_File_CurrentIndex;

            for (; DataC < mGUI_Select_File_ShownItems && FileIT != pSave.end(); ++DataC)
            {

                GUI_Button_Draw(FileIT->mName, 0x3E + (DataC * 0x15), 0xB2, 0xB3);
                GUI_Button_Setup(&cFodder::GUI_Button_Filename);
                ++FileIT;
            }
        }

        GUI_Select_File_Loop(false);
        mSurface->Restore();

    } while (mGUI_SaveLoadAction == 3);

    if (mGUI_SaveLoadAction == 1)
        return "";

    if (pSaveDialog || pSave.size())
    {
        if (!pSave.size())
            return "";

        return pSave[mGUI_Select_File_CurrentIndex + mGUI_Select_File_SelectedFileIndex].mFileName;
    }

    return pMaps[mGUI_Select_File_CurrentIndex + mGUI_Select_File_SelectedFileIndex];
}

std::string cFodder::GUI_Save_File(const char* pTitle, const std::vector<sSavedGame>& pSave)
{
    mPhase_Aborted = false;
    mGUI_SaveLoadAction = 0;
    mGUI_Select_File_String_Input_Callback = 0;

    mGUI_Select_File_CurrentIndex = 0;
    mGUI_Select_File_SelectedFileIndex = -1;
    mGUI_Select_File_Count = (int16)pSave.size();

    const int16 OriginalShownItems = mGUI_Select_File_ShownItems;
    if (mGUI_Select_File_ShownItems > 4)
        mGUI_Select_File_ShownItems = 4;

    do
    {
        size_t YOffset = PLATFORM_BASED(0, 25);

        mSurface->clearBuffer();
        GUI_Element_Reset();

        mGraphics->SetActiveSpriteSheet(eGFX_RECRUIT);
        GUI_Render_Text_Centred(pTitle, 0x0C);

        mGraphics->SetActiveSpriteSheet(eGFX_BRIEFING);

        const size_t ListX1 = 0x12;
        const size_t ListX2 = 0x94;
        const size_t DetailX1 = 0xA2;
        const size_t DetailX2 = 0x132;

        GUI_SaveDialog_PrintLine(this, "EXISTING SAVES", ListX1, ListX2, 0x30);
        GUI_SaveDialog_PrintLine(this, "SAVE NAME", DetailX1 + 5, DetailX2 - 5, 0x28);
        GUI_SaveDialog_DrawBoxText(this, mInput, DetailX1, DetailX2, 0x38, 0xBF, 0xBC, eTextAlign::Left, 4);

        GUI_SaveDialog_ClampSelectedIndex(this, true);

        if (mInput.size())
        {
            GUI_SaveDialog_DrawBoxText(this, "SAVE", 0x26, 0x66, 0xB3 + YOffset, 0xBF, 0xBC, eTextAlign::Centre, 2);
            GUI_Button_Setup(&cFodder::GUI_Button_Save_Current);
        }

        const bool HasSelectedSave = mGUI_Select_File_Count > 0 && mGUI_Select_File_SelectedFileIndex >= 0;
        if (HasSelectedSave)
        {
            GUI_SaveDialog_DrawBoxText(this, "DELETE", 0x78, 0xC0, 0xB3 + YOffset, 0xBF, 0xBC, eTextAlign::Centre, 2);
            GUI_Button_Setup(&cFodder::GUI_Button_Delete_Selected);
        }

        GUI_SaveDialog_DrawBoxText(this, "BACK", 0xD2, 0x112, 0xB3 + YOffset, 0xBF, 0xBC, eTextAlign::Centre, 2);
        GUI_Button_Setup(&cFodder::GUI_Button_Load_Exit);

        if (mGUI_Select_File_Count > 0)
        {
            GUI_SaveDialog_DrawRows(this, pSave, ListX1, ListX2, SAVE_SCREEN_ROW_Y, SAVE_SCREEN_ROW_H, &cFodder::GUI_Button_Save_Dialog_Filename);
            GUI_SaveDialog_DrawDetails(this, GUI_SaveDialog_SelectedSave(this, pSave), DetailX1, DetailX2, 0x54, "SELECT A SAVE");

            if (mGUI_Select_File_Count > mGUI_Select_File_ShownItems)
            {
                GUI_SaveDialog_DrawBoxText(this, "UP", 0x12, 0x40, 0x9E, 0xBF, 0xBC, eTextAlign::Centre, 2);
                GUI_Button_Setup(&cFodder::GUI_Button_Load_Up);

                GUI_SaveDialog_DrawBoxText(this, "DOWN", 0x48, 0x80, 0x9E, 0xBF, 0xBC, eTextAlign::Centre, 2);
                GUI_Button_Setup(&cFodder::GUI_Button_Load_Down);
            }
        }
        else
        {
            GUI_SaveDialog_PrintCentre(this, "NO SAVES FOUND", ListX1, ListX2, 0x66);
            GUI_SaveDialog_DrawDetails(this, 0, DetailX1, DetailX2, 0x54);
        }

        mGraphics->SetActiveSpriteSheet(eGFX_RECRUIT);
        mSurface->Save();

        mGUI_Select_File_String_Input_Callback = &cFodder::GUI_Save_Name_Input_Print;
        GUI_Select_File_Loop(false);
        mGUI_Select_File_String_Input_Callback = 0;
        mSurface->Restore();

        if (mGUI_SaveLoadAction == GUI_SAVELOAD_SELECT_SAVE)
        {
            const sSavedGame* SelectedSave = GUI_SaveDialog_SelectedSave(this, pSave);
            if (SelectedSave)
                mInput = SelectedSave->mName;
            mGUI_SaveLoadAction = 3;
        }

    } while (mGUI_SaveLoadAction == 3);

    std::string SelectedFile;
    if (mGUI_SaveLoadAction != 1 && pSave.size())
    {
        const sSavedGame* SelectedSave = GUI_SaveDialog_SelectedSave(this, pSave);
        if (SelectedSave)
            SelectedFile = SelectedSave->mFileName;
    }

    mGUI_Select_File_ShownItems = OriginalShownItems;
    return (mGUI_SaveLoadAction == 1) ? "" : SelectedFile;
}

bool cFodder::GUI_Confirm_Dialog(const std::string& pTitle, const std::string& pSubject, const std::string& pConfirmText)
{
    mPhase_Aborted = false;
    mGUI_SaveLoadAction = 0;
    mGUI_Select_File_String_Input_Callback = 0;

    mSurface->clearBuffer();
    GUI_Element_Reset();

    mGraphics->SetActiveSpriteSheet(eGFX_BRIEFING);
    GUI_SaveDialog_PrintCentre(this, pTitle, 0x20, 0x120, 0x34);
    GUI_SaveDialog_PrintCentre(this, pSubject, 0x20, 0x120, 0x50);

    GUI_SaveDialog_DrawBoxText(this, pConfirmText, 0x38, 0xA0, 0x82, 0xBF, 0xBC, eTextAlign::Centre, 2);
    GUI_Button_Setup(&cFodder::GUI_Button_Confirm_Yes);

    GUI_SaveDialog_DrawBoxText(this, "CANCEL", 0xA8, 0x110, 0x82, 0xBF, 0xBC, eTextAlign::Centre, 2);
    GUI_Button_Setup(&cFodder::GUI_Button_Confirm_No);

    mGraphics->SetActiveSpriteSheet(eGFX_RECRUIT);
    GUI_Select_File_Loop(false);

    return mGUI_SaveLoadAction == 2;
}

void cFodder::GUI_Select_File_Loop(bool pShowCursor)
{
    int8 byte_44B49 = 0;
    if (mGUI_SaveLoadAction != 3)
    {

        mSurface->palette_FadeTowardNew();
        Mouse_Setup();
    }
    mGUI_SaveLoadAction = 0;

    mGraphics->PaletteSet();

    mSurface->Save();
    bool mShow = false;

    do
    {
        if (mSurface->isPaletteAdjusting())
            mSurface->palette_FadeTowardNew();

        ++byte_44B49;
        byte_44B49 &= 0x0F;
        if (!byte_44B49)
        {
            if (pShowCursor)
                mShow = !mShow;
            mMouse_Button_Left_Toggle = 0;
        }

        // Show the cursor?
        if (mShow)
            GUI_Draw_Frame_8(PLATFORM_BASED(0x0F, 0x18), 0x00, mGUI_Temp_X + mGUI_Temp_Width, 0x50);

        if (mPhase_Aborted)
            GUI_Button_Load_Exit();

        ++byte_44AC0;
        if (Mouse_Button_Left_Toggled() >= 0)
            GUI_Handle_Element_Mouse_Check(mGUI_Elements);

        GUI_Button_Load_MouseWheel();

        if (mGUI_Select_File_String_Input_Callback)
            (this->*mGUI_Select_File_String_Input_Callback)(0x50);

        Mouse_DrawCursor();

        Video_Sleep();

    } while (mGUI_SaveLoadAction <= 0);

    mPhase_Aborted = false;

    if (mGUI_SaveLoadAction == 3 || mGUI_SaveLoadAction == GUI_SAVELOAD_SELECT_SAVE)
        return;

    Image_FadeOut();
}

void cFodder::GUI_Handle_Element_Mouse_Check(sGUI_Element *pLoop_Element)
{

    for (; pLoop_Element->field_0; ++pLoop_Element)
    {

        int16 Data0 = pLoop_Element->mX;
        int16 Data4 = mMouseX;
        Data4 += 0x20;

        if (Data0 > Data4)
            continue;

        Data0 += pLoop_Element->mWidth;
        if (Data0 < Data4)
            continue;

        Data0 = pLoop_Element->mY;
        if (Data0 > mMouseY)
            continue;

        Data0 += pLoop_Element->mHeight;
        if (Data0 < mMouseY)
            continue;

        if (pLoop_Element->mMouseInsideFuncPtr)
            (*this.*pLoop_Element->mMouseInsideFuncPtr)();

        if (pLoop_Element->mOnClick && pLoop_Element->mCtx)
        {
#ifdef OPENFODDER_SETUP_DIAGNOSTICS
            if (std::getenv("OPENFODDER_OPTIONS_DATA_CHECK"))
                std::cerr << "GUI action=" << pLoop_Element->mAction << " arg=" << pLoop_Element->mArg
                          << " at=" << pLoop_Element->mX << "," << pLoop_Element->mY << "\n";
#endif
            pLoop_Element->mOnClick(pLoop_Element->mCtx, pLoop_Element->mAction, pLoop_Element->mArg);
        }
        return;
    }
}

void cFodder::GUI_Button_Load_Exit()
{
    mGUI_Select_File_String_Input_Callback = 0;
    mGUI_SaveLoadAction = 1;
}

void cFodder::GUI_Button_Load_Selected()
{
    if (mGUI_Select_File_Count > 0)
        mGUI_SaveLoadAction = 2;
}

void cFodder::GUI_Button_Delete_Selected()
{
    if (mGUI_Select_File_Count > 0 && mGUI_Select_File_SelectedFileIndex >= 0)
        mGUI_SaveLoadAction = GUI_SAVELOAD_DELETE;
}

void cFodder::GUI_Button_Save_Current()
{
    if (mInput.size())
        mGUI_SaveLoadAction = 2;
}

void cFodder::GUI_Button_Confirm_Yes()
{
    mGUI_SaveLoadAction = 2;
}

void cFodder::GUI_Button_Confirm_No()
{
    mGUI_SaveLoadAction = 1;
}

void cFodder::GUI_Button_Show_About()
{
    mGUI_Select_File_String_Input_Callback = 0;
    mGUI_SaveLoadAction = 4;
}

// Trampoline: GUI_Button_Setup wants a void(cFodder::*)() pointer, but the
// update logic is part of the About screen, so just forward.
void cFodder::GUI_Button_About_Update()
{
    cAbout::OnUpdateClicked();
}

void cFodder::GUI_Button_Show_Options()
{
    mGUI_Select_File_String_Input_Callback = 0;
    mGUI_SaveLoadAction = 5;
}

void cFodder::GUI_Button_Show_Multiplayer()
{
    mGUI_Select_File_String_Input_Callback = 0;
    mGUI_SaveLoadAction = 6;
}

void cFodder::GUI_Button_Show_Shortcuts()
{
    mGUI_Select_File_String_Input_Callback = 0;
    mGUI_SaveLoadAction = GUI_MENU_SHORTCUTS;
}

void cFodder::GUI_Input_CheckKey()
{
    mKeyCodeAscii = 0;

    if (mKeyCode != mInput_LastKey)
    {
        mInput_LastKey = mKeyCode;

        if (mKeyCode && !(mInput_LastKey & 0x80))
        {

            if (mKeyCode >= SDL_SCANCODE_A && mKeyCode <= SDL_SCANCODE_Z)
                mKeyCodeAscii = 'A' + (mKeyCode - 4);

            if (mKeyCode >= SDL_SCANCODE_1 && mKeyCode <= SDL_SCANCODE_9)
                mKeyCodeAscii = '1' + (mKeyCode - 30);

            if (mKeyCode == SDL_SCANCODE_0)
                mKeyCodeAscii = '0';

            if (mKeyCode == SDL_SCANCODE_RETURN)
                mKeyCodeAscii = 0x0D;

            if (mKeyCode == SDL_SCANCODE_BACKSPACE)
                mKeyCodeAscii = 8;

            return;
        }
    }
}

void cFodder::GUI_Save_Name_Input_Print(int16 pPosY)
{
    (void)pPosY;

    GUI_Input_CheckKey();

    if (mKeyCodeAscii == 0x0D)
    {
        if (mInput.size())
            mGUI_SaveLoadAction = 2;
        return;
    }

    if (mKeyCodeAscii == 8)
    {
        if (mInput.size())
        {
            mInput.pop_back();
            mGUI_Select_File_SelectedFileIndex = -1;
            mGUI_SaveLoadAction = 3;
        }
        return;
    }

    if ((mKeyCodeAscii >= 0x30 && mKeyCodeAscii <= 0x39)
        || (mKeyCodeAscii >= 0x41 && mKeyCodeAscii <= 0x5A))
    {
        if (mInput.size() < 12)
        {
            mInput.push_back((char)mKeyCodeAscii);
            mGUI_Select_File_SelectedFileIndex = -1;
            mGUI_SaveLoadAction = 3;
        }
    }

    String_Input_Check();
}

void cFodder::GUI_Button_Load_MouseWheel()
{
    if (mMouse_EventLastWheel.mY > 0)
    {
        GUI_Button_Load_Up();
    }
    else if (mMouse_EventLastWheel.mY < 0)
    {
        GUI_Button_Load_Down();
    }
}

void cFodder::GUI_Button_Load_Up()
{
    mGUI_Select_File_CurrentIndex -= (mGUI_Select_File_ShownItems - 1);
    if (mGUI_Select_File_CurrentIndex < 0)
        mGUI_Select_File_CurrentIndex = 0;

    mGUI_SaveLoadAction = 3;
}

void cFodder::GUI_Button_Load_Down()
{
    mGUI_Select_File_CurrentIndex += (mGUI_Select_File_ShownItems - 1);

    int16 Data0 = mGUI_Select_File_CurrentIndex;
    Data0 += mGUI_Select_File_ShownItems;

    if (Data0 >= mGUI_Select_File_Count)
    {
        Data0 = mGUI_Select_File_Count;
        Data0 -= mGUI_Select_File_ShownItems;
        if (Data0 < 0)
            Data0 = 0;

        mGUI_Select_File_CurrentIndex = Data0;
    }

    mGUI_SaveLoadAction = 3;
}

void cFodder::GUI_Button_Filename()
{
    int16 Data0 = mMouseY;

    Data0 -= 0x3E;
    Data0 /= 0x15;

    mGUI_Select_File_SelectedFileIndex = Data0;
    mGUI_SaveLoadAction = 2;
}

void cFodder::GUI_Button_Save_Filename()
{
    if (GUI_SaveDialog_SelectRow(this, SAVE_DIALOG_ROW_Y, SAVE_DIALOG_ROW_H))
        mGUI_SaveLoadAction = 3;
}

void cFodder::GUI_Button_Save_Dialog_Filename()
{
    if (GUI_SaveDialog_SelectRow(this, SAVE_SCREEN_ROW_Y, SAVE_SCREEN_ROW_H))
        mGUI_SaveLoadAction = GUI_SAVELOAD_SELECT_SAVE;
}

int16 cFodder::GUI_Button_NoAction()
{
    return 0;
}

void cFodder::GUI_Button_NoAction2()
{
    return;
}

void cFodder::GUI_Sidebar_Prepare_Squads()
{

    mMouseDisabled = -1;
    Sidebar_Render_To_BackBuffer();

    mGUI_NextFreeElement = mGUI_Elements;

    Sidebar_Clear_ScreenBufferPtr();
    int16 SquadCount = 3;
#ifdef OPENFODDER_ENABLE_NETWORK
    if (mStartParams && mStartParams->mNetworkEnabled)
        SquadCount = NETWORK_MAX_PLAYERS;
#endif

    mGUI_Squad_NextDraw_Y = 0;
    for (int16 Squad = 0; Squad < SquadCount; ++Squad)
    {
        int16 DrawY = (Squad == 0) ? 0 : mGUI_Squad_NextDraw_Y;
        if (DrawY)
            DrawY += 5;

        GUI_Sidebar_Prepare(Squad, DrawY);
    }

    GUI_Sidebar_Add_Sidebar_Overlay();

    mMouseDisabled = 0;

    Sidebar_Render_To_ScreenBuffer();
    mMouse_Button_LeftRight_Toggle = false;
}

void cFodder::GUI_Element_Mouse_Over(const sGUI_Element *pElement)
{
    for (;; ++pElement)
    {
        const sGUI_Element *Data20 = pElement;

        if (Data20->field_0 == 0)
            break;

        if ((*this.*Data20->field_0)() < 0)
            return;

        int16 Data0 = Data20->mX;

        int16 Data4 = mMouseX + 0x20;

        if (Data0 > Data4)
            continue;

        Data0 += Data20->mWidth;
        if (Data0 < Data4)
            continue;

        Data0 = mGUI_Mouse_Modifier_Y;
        Data0 += Data20->mY;
        if (Data0 > mMouseY)
            continue;

        Data0 += Data20->mHeight;
        if (Data0 < mMouseY)
            continue;

        (*this.*Data20->mMouseInsideFuncPtr)();
        return;
    }
}

void cFodder::GUI_Button_SelectMap0()
{
    mGame_Data.mMission_Number = 0;
    mGame_Data.Phase_Next();
    mDemo_ExitMenu = 1;
}

void cFodder::GUI_Button_SelectMap1()
{
    mGame_Data.mMission_Number = 1;
    mGame_Data.Phase_Next();
    mDemo_ExitMenu = 1;
}

void cFodder::GUI_Button_SelectQuiz()
{
    Demo_Quiz();
    mDemo_ExitMenu = -1;
}

void cFodder::GUI_Button_SelectMap2()
{
    mGame_Data.mMission_Number = 2;
    mGame_Data.Phase_Next();
    mDemo_ExitMenu = 1;
}

void cFodder::GUI_Button_SelectMap3()
{
    mGame_Data.mMission_Number = 3;
    mGame_Data.Phase_Next();
    mDemo_ExitMenu = 1;
}

void cFodder::GUI_Button_ExitMenu()
{
    mDemo_ExitMenu = 1;
}

void cFodder::GUI_Button_Quiz_2()
{

    Demo_Quiz_ShowScreen("2.lbm");
    mDemo_ExitMenu = -1;
}

void cFodder::GUI_Button_Quiz_3()
{

    Demo_Quiz_ShowScreen("3.lbm");
    mDemo_ExitMenu = -1;
}

void cFodder::GUI_Button_Quiz_4()
{

    Demo_Quiz_ShowScreen("4.lbm");
    mDemo_ExitMenu = -1;
}

void cFodder::GUI_Button_Quiz_5()
{

    Demo_Quiz_ShowScreen("5.lbm");
    mDemo_ExitMenu = -1;
}

void cFodder::GUI_Button_Quiz_6()
{

    Demo_Quiz_ShowScreen("6.lbm");
    mDemo_ExitMenu = -1;
}

void cFodder::GUI_Button_Quiz_7()
{

    Demo_Quiz_ShowScreen("7.lbm");
    mDemo_ExitMenu = -1;
}

void cFodder::GUI_Button_Quiz_8()
{

    Demo_Quiz_ShowScreen("8.lbm");
    mDemo_ExitMenu = -1;
}

void cFodder::GUI_Button_Quiz_9()
{
    Demo_Quiz_ShowScreen("9.lbm");
    mDemo_ExitMenu = -1;
}

void cFodder::GUI_Button_Quiz_10()
{
    Demo_Quiz_ShowScreen("10.lbm");
    mDemo_ExitMenu = -1;
}

void cFodder::GUI_Button_Quiz_11()
{
    Demo_Quiz_ShowScreen("11.lbm");
    mDemo_ExitMenu = -1;
}

void cFodder::GUI_Loop_Draw_Prepare(int16 &pData0, int16 &pData4)
{
    mGUI_Loop_Squad_Current = pData0;
    mGUI_Loop_Draw_Y = pData4;
    mGUI_Loop_Is_CurrentSquad = 0;

    if (pData0 == mSquad_Selected)
        mGUI_Loop_Is_CurrentSquad = -1;
}

void cFodder::GUI_Sidebar_Prepare(int16 pSquadNumber, int16 pData4)
{

    GUI_Loop_Draw_Prepare(pSquadNumber, pData4);

    word_3AC2D[pSquadNumber] = pData4;
    Squad_Rebuild();

    if (!mSquads_TroopCount[mGUI_Loop_Squad_Current])
        return;

    GUI_Sidebar_SplitButton_Draw();
    GUI_Prepare_Button_Squad();

    Mission_Set_Initial_Weapon();

    GUI_Sidebar_Grenades_Draw();
    GUI_Prepare_Button_Grenade();

    GUI_Sidebar_Rockets_Draw();
    GUI_Prepare_Button_Rockets();

    GUI_Sidebar_SquadIcon_Update();

    GUI_Sidebar_TroopList_Draw();
    GUI_Prepare_Button_TroopName();
}

void cFodder::GUI_Sidebar_Add_Sidebar_Overlay()
{

    GUI_SetElementsFrom(mGUI_NextFreeElement, mSidebar_OverlayButtons);
}

void cFodder::GUI_SetElementsFrom(sGUI_Element *pTo, sGUI_Element *pFrom)
{

    while (pFrom->field_0 != 0)
    {
        *pTo = *pFrom;

        ++pTo;
        ++pFrom;
    }

    GUI_ClearElement(pTo);
}

void cFodder::GUI_ClearElement(sGUI_Element *pData20)
{

    pData20->field_0 = 0;
    mGUI_NextFreeElement = pData20;
}

void cFodder::GUI_Sidebar_SplitButton_Draw()
{

    int16 Data0 = mGUI_Squad_Icons[mGUI_Loop_Squad_Current];
    int16 Data8 = 0;
    int16 DataC = mGUI_Loop_Draw_Y;

    mGraphics->Sidebar_Copy_Sprite_To_ScreenBufPtr(Data0, Data8, DataC);
}

void cFodder::GUI_Prepare_Button_Squad()
{
    sGUI_Element *Element = mGUI_NextFreeElement;

    Element->field_0 = &cFodder::GUI_Button_NoAction;
    Element->mX = 0;
    Element->mY = mGUI_Loop_Draw_Y;

    Element->mWidth = 0x2F;
    Element->mHeight = 0x0E;

    if (mGUI_Loop_Squad_Current != mSquad_Selected)
    {
        Element->mMouseInsideFuncPtr = mGUI_Handle_Button_SelectSquad_Array[mGUI_Loop_Squad_Current];
    }
    else
    {
        Element->mMouseInsideFuncPtr = &cFodder::GUI_Handle_Button_SplitSquad;
    }

    ++Element;
    GUI_ClearElement(Element);
}

void cFodder::GUI_Handle_Button_SelectSquad_0()
{
#ifdef OPENFODDER_ENABLE_NETWORK
    if (mStartParams->mNetworkEnabled)
        return;
#endif
    Squad_Select(0);
}

void cFodder::GUI_Handle_Button_SelectSquad_1()
{
#ifdef OPENFODDER_ENABLE_NETWORK
    if (mStartParams->mNetworkEnabled)
        return;
#endif
    Squad_Select(1);
}

void cFodder::GUI_Handle_Button_SelectSquad_2()
{
#ifdef OPENFODDER_ENABLE_NETWORK
    if (mStartParams->mNetworkEnabled)
        return;
#endif
    Squad_Select(2);
}

void cFodder::GUI_Handle_Button_SplitSquad()
{
#ifdef OPENFODDER_ENABLE_NETWORK
    if (mStartParams->mNetworkEnabled)
        return;
#endif

    if (Mouse_Button_Left_Toggled() < 0)
        return;

    if (!GUI_Squad_Split_SelectedTroops())
        return;

    Squad_Split_Assets();

    mSquad_Grenade_SplitMode = eSquad_Weapon_Split_Half;
    mSquad_Rocket_SplitMode = eSquad_Weapon_Split_Half;
    word_3AC4B = 0;
    word_3AC4D = 0;

    Squad_Walk_Target_Reset(mSquad_Selected);
    Squad_Rebuild();

    sSprite *Data20 = 0;
    Squad_UpdateLeader(Data20);

    mSquad_Select_Timer = 1;
    mGUI_Sidebar_Setup = 0;
}

void cFodder::Sidebar_Render_SquadIcon()
{
    if (mSquad_Selected < 0)
        return;

    mGraphics->Sidebar_Copy_Sprite_To_ScreenBufPtr(mSquad_Selected, 0, mGUI_Loop_Draw_Y);
}

void cFodder::Sidebar_Clear_ScreenBufferPtr()
{

    memset(mSidebar_Screen_BufferPtr, 0, mSidebar_Buffer_Size);
}

void cFodder::Sidebar_Render_To_BackBuffer()
{

    memcpy(mSidebar_Back_Buffer, mSidebar_Screen_Buffer, mSidebar_Buffer_Size);

    mSidebar_Screen_BufferPtr = mSidebar_Back_Buffer;
}

/**
 * Copy 'mSidebar_Back_Buffer' to the Screen Buffer, and set the Ptr to the Screen Buffer
 */
void cFodder::Sidebar_Render_To_ScreenBuffer()
{

    memcpy(mSidebar_Screen_Buffer, mSidebar_Back_Buffer, mSidebar_Buffer_Size);

    mSidebar_Screen_BufferPtr = mSidebar_Screen_Buffer;
}

void cFodder::GUI_Box_Draw_Range(const size_t x1, const size_t x2, const size_t y, const size_t pColorShadow, const size_t pColorPrimary)
{
    mGUI_Temp_X = (int16)x1;
    mGUI_Temp_Y = (int16)y;

    int32 w = (int32)x2 - (int32)x1;
    if (w < 0)
        w = 0;
    mGUI_Temp_Width = (int16)w;

    GUI_Box_Draw(pColorShadow, pColorPrimary);
}

void cFodder::GUI_Button_Draw_SmallBoxAt(
    const std::string &pText,
    const size_t x1, const size_t x2,
    const size_t y,
    const size_t pColorShadow,
    const size_t pColorPrimary,
    const eTextAlign align,
    const size_t padPx)
{
    // Set the box geometry up-front
    mGUI_Temp_X = (int16)x1;
    mGUI_Temp_Y = (int16)y;

    int32 w = (int32)x2 - (int32)x1;
    if (w < 0)
        w = 0;
    mGUI_Temp_Width = (int16)w;

    // Print first (String_Print updates mGUI_Draw_LastHeight)
    switch (align)
    {
    case eTextAlign::Left:
        String_Print_Small_LeftInBox(pText, x1, x2, y, padPx);
        break;
    case eTextAlign::Right:
        String_Print_Small_RightInBox(pText, x1, x2, y, padPx);
        break;
    case eTextAlign::Centre:
    default:
        String_Print_Small_CentreInBox(pText, x1, x2, y);
        break;
    }

    if (!mGUI_Draw_LastHeight)
        mGUI_Draw_LastHeight = 6;
    // Now draw box using the correct last height
    GUI_Box_Draw(pColorShadow, pColorPrimary);
}
