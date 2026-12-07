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
#include <utility>

namespace {
constexpr int ServiceRowSpacing = 0x40;

struct ServiceRollRow {
    int16 mRecruitID;
    int16 mRank;
    int16 mPromotedRank;
    size_t mRankEntry = 0;
    int mY = 0;
};
}

void cFodder::Service_Show() {
    if (mParams->mSkipService)
        return;

    word_82176 = 0;

    mWindow->SetScreenSize(mVersionCurrent->GetScreenSize());

    WindowTitleSet(false);

    const auto switchDisabled = std::exchange(mVersionPlatformSwitchDisabled, true);
    bool desktopArtLoaded = false;
    Music_Play(eMusicCue::Recruitment);
    Service_Roll_Loop(cGraphics::ServiceScreen::Casualties, desktopArtLoaded);

    if (!mVersionCurrent->isAmigaTheOne()) {
        if (!mExit)
            Service_Roll_Loop(cGraphics::ServiceScreen::Promotions, desktopArtLoaded);
        for (auto& troop : mGame_Data.mSoldiers_Allocated)
            troop.Promote();
    }

    mWindow->SetScreenSize(mVersionCurrent->GetScreenSize());
    Mouse_Setup();
    mGraphics->LoadUiSprites();
    mPhase_Aborted = false;
    mVersionPlatformSwitchDisabled = switchDisabled;
}

void cFodder::Service_Roll_Loop(cGraphics::ServiceScreen pScreen, bool& pDesktopArtLoaded) {
    const bool promotions = pScreen == cGraphics::ServiceScreen::Promotions;
    std::vector<ServiceRollRow> rows;
    if (promotions) {
        for (const auto& troop : mGame_Data.mSoldiers_Allocated) {
            if (troop.mSprite != INVALID_SPRITE_PTR)
                rows.push_back({troop.mRecruitID, troop.mRank, troop.GetPromotedRank()});
        }
    } else {
        for (size_t i = mGame_Data.mGamePhase_Data.mHeroesCount; i < mGame_Data.mHeroes.size(); ++i) {
            const auto& hero = mGame_Data.mHeroes[i];
            rows.push_back({hero.mRecruitID, hero.mRank, hero.mRank});
        }
    }
    mService_Draw_List.clear();
    if (rows.empty())
        return;

    const auto art = mGraphics->LoadConsoleServiceArt(pScreen);
    if (art && !art->mScreenSize.mWidth)
        return;
    if (!art && !pDesktopArtLoaded) {
        mGraphics->LoadServiceGraphics();
        pDesktopArtLoaded = true;
    }

    Mouse_Setup();
    bool finishing = false;
    mMouse_Exit_Loop = false;
    mActiveServiceScreen = pScreen;
    mSurface->clearBuffer();

    const int startY = art ? art->mScreenSize.getHeight() : 0xE8;
    if (!art)
        Service_Mission_Text_Prepare(startY);
    int y = startY;
    for (auto& row : rows) {
        y += ServiceRowSpacing;
        row.mY = y;
        if (!art)
            row.mRankEntry = Service_Draw_Troop_And_Rank(row.mRecruitID, row.mRank, y);
    }
    const int lastVisibleScroll = art ? rows.back().mY + 1 : mService_Draw_List.back().mY + 4;
    if (art) {
        mWindow->SetSceneSize(art->mScreenSize);
        mGraphics->DrawConsoleServiceHeader(*art);
    } else {
        mGraphics->DrawServiceHeader(pScreen);
        mGraphics->PaletteSet();
    }
    mSurface->Save();

    const auto mission = "Mission " + std::to_string(mGame_Data.mMission_Number);
    int scroll = 0;
    mInterruptCallback = [&]() {
        if (art) {
            mGraphics->DrawConsoleServiceRow(*art, mission, startY - scroll, -1);
            for (const auto& row : rows) {
                mGraphics->DrawConsoleServiceRow(*art, Recruit_Get(row.mRecruitID)->mName,
                    row.mY - scroll, row.mRank);
            }
        } else {
            Service_Draw_List(eGFX_SERVICE, scroll);
        }
        if (art || mInterruptTick % 2 == 0)
            ++scroll;

        if (!promotions)
            return;

        // Update the ranks for the next draw using each layout's badge position.
        const int promotionY = art ? startY / 2 : (getCameraHeight() - 8) / 2;
        for (auto& row : rows) {
            const int rankY = art ? row.mY : mService_Draw_List[row.mRankEntry].mY;
            if (rankY - scroll >= promotionY || row.mRank == row.mPromotedRank)
                continue;

            row.mRank = row.mPromotedRank;
            if (!art) {
                mService_Draw_List[row.mRankEntry].mFrame = row.mRank;
                mService_Draw_List[row.mRankEntry + 1].mFrame = row.mRank;
            }
        }
    };

    do {
        Video_Sleep();
        Video_Sleep();

        if (!finishing && (scroll > lastVisibleScroll || mMouse_Exit_Loop)) {
            mMouse_Exit_Loop = false;
            mSurface->paletteNew_SetToBlack();
            finishing = true;
        }

        if (mSurface->isPaletteAdjusting())
            mSurface->palette_FadeTowardNew();

    } while (!mExit && (mSurface->isPaletteAdjusting() || !finishing));

    mActiveServiceScreen.reset();
    mInterruptCallback = nullptr;
}

void cFodder::Service_Draw_String(const std::string& pText, const bool pLarge, const size_t pY) {

    const uint8* FontWidth = mFont_Briefing_Width;
    if (pLarge)
        FontWidth = mFont_ServiceName_Width;

    String_CalculateWidth(320, FontWidth, pText.c_str());
    Service_Draw_String(pText, FontWidth, pLarge ? 3 : 0, mGUI_Temp_X, (int16) pY);

}

size_t cFodder::Service_Draw_Troop_And_Rank(int16 pRecruitID, int16 pRank, int pY) {

    mService_Draw_List.emplace_back(PLATFORM_BASED(9, 0), PLATFORM_BASED(0, 1), 0x60, pY);
    const size_t rankEntry = mService_Draw_List.size();
    mService_Draw_List.emplace_back(2, pRank, 0x64, pY + 4);
    mService_Draw_List.emplace_back(2, pRank, 0xCC, pY + 4);

    //seg003:3237
    const char* si = Recruit_Get(pRecruitID)->mName;
    std::stringstream tmpString;

    for (int16 cx = 5; cx >= 0; --cx) {
        // Break on space
        if (*si == 0x20)
            break;

        tmpString << *si++;
    }

    Service_Draw_String(tmpString.str(), true, (size_t) pY + 6);
    return rankEntry;
}

void cFodder::Service_Draw_List(eGFX_Types pSheet, int pScroll) {

    for(auto& Draw : mService_Draw_List) {

        const int y = Draw.mY - pScroll;
        if (y < 8)
            continue;

        const auto* sprite = mGraphics->GetSpriteFrame(pSheet, Draw.mSpriteType, Draw.mFrame);
        mGraphics->DrawServiceEntry(sprite->MakeDraw(*mGraphics,
            static_cast<int16>(Draw.mX + 16), static_cast<int16>(y + 16)));
    }
}

void cFodder::Service_ScrollUp_DrawList() {
    for (auto& draw : mService_Draw_List)
        --draw.mY;
}

void cFodder::Service_Draw_String(const std::string& pText, const uint8* pData28, int16 pData0, int16 pData8, int16 pDataC) {

    const char* Data20 = pText.c_str();

    for (;;) {
        int16 Data4 = *Data20++;
        if (Data4 == 0)
            break;

        int16 Data10 = Data4;

        if (mString_GapCharID) {

            if (Data4 == 0x20)
                goto loc_18229;

            Data4 = mString_GapCharID;
            goto loc_18259;
        }
        //loc_18222
        if (Data4 == 0x20)
            goto loc_1826D;
    loc_18229:;
        if (Data4 > 0x39)
            goto loc_1823C;

        Data4 -= 0x30;
        Data4 += 0x1A;
        goto loc_18259;
    loc_1823C:;
        if (Data4 > 0x5A) {
            Data4 -= 0x61;
            Data4 += 0x39;
        }
        else {
            Data4 -= 0x41;
            Data4 += 0;
        }

    loc_18259:;
        mService_Draw_List.emplace_back(pData0, Data4, pData8, pDataC);

    loc_1826D:;

        Data10 = pData28[Data10];
        pData8 += Data10;
    }
}

void cFodder::Service_Mission_Text_Prepare(int pY) {
    std::stringstream Mission;
    Mission << "MISSION ";

    Mission << tool_StripLeadingZero(std::to_string(mGame_Data.mMission_Number));

    String_CalculateWidth(320, mFont_Service_Width, Mission.str().c_str());

    Service_Draw_String(Mission.str(), mFont_Service_Width, 4, mGUI_Temp_X, pY);
}
