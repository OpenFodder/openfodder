#include "stdafx.hpp"
#include <utility>

#include <algorithm>
#include <string>
#include <vector>

static int clamp_int(int v, int lo, int hi) {
    if (v < lo) return lo;
    if (v > hi) return hi;
    return v;
}

static void ApplyWindowSizingLive(bool pResolutionChanged);

static std::string trunc_label_px(const std::string& s, int maxPx) {
    if (maxPx <= 0) return "";
    std::string upper = s;
    std::transform(upper.begin(), upper.end(), upper.begin(), ::toupper);
    if (g_Fodder->String_MeasureWidth(mFont_Briefing_Width, upper) <= maxPx)
        return upper;
    const int ellipsisW = g_Fodder->String_MeasureWidth(mFont_Briefing_Width, "...");
    if (ellipsisW >= maxPx)
        return "...";

    const int maxContent = maxPx - ellipsisW;
    while (!upper.empty() && g_Fodder->String_MeasureWidth(mFont_Briefing_Width, upper) > maxContent)
        upper.pop_back();
    return upper + "...";
}

static void SetupRowHitbox(const size_t x1, const size_t x2, const size_t y, const int rowH) {
    g_Fodder->mGUI_Temp_X = (int16)x1;
    g_Fodder->mGUI_Temp_Y = (int16)y;
    const int32 w = (int32)x2 - (int32)x1;
    g_Fodder->mGUI_Temp_Width = (int16)((w > 0) ? w : 0);
    g_Fodder->mGUI_Draw_LastHeight = (int16)((rowH > 5) ? (rowH - 5) : 0);
}
static inline uint32_t now_ms_u32() {
    using clock = std::chrono::steady_clock;
    const auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(
        clock::now().time_since_epoch()
    ).count();
    return (uint32_t)ms;
}

// Generic callback thunk for all options-menu GUI elements.
static void Gui_OptionsMenu_Click(void* ctx, int16 action, int16 arg) {
    cOptionsMenu* menu = static_cast<cOptionsMenu*>(ctx);
    if (!menu) return;
    menu->OnRowClick(action, arg);
}

void cOptionsMenu::Open(bool pInMission, std::vector<PlatformChoice> pChoices) {
    mInMission = pInMission;
    mOpenedAt = now_ms_u32();
    mChoices = std::move(pChoices);
    if (IsPlatformPicker()) {
        const auto* selectedVersion = g_Fodder->mVersionCurrent;
        const auto active = std::find_if(mChoices.begin(), mChoices.end(), [&](const PlatformChoice& choice) {
            return choice.version == selectedVersion;
        });
        if (active != mChoices.end())
            mPlatformFocus = static_cast<int16>(active - mChoices.begin());
        return;
    }

    mOriginalVersion = g_Fodder->mVersionCurrent;
    mOriginalDefault = g_Fodder->mVersionDefault;
    mRuntimeSnapshot = *g_Fodder->mParams;
    mDone = false;
    mApplied = false;
    mAddGameData = false;
    mCurrentIndex = 0;
    mCurrentPage = 0;

    // Reset input limiter state
    mLastInputMs = 0;
    mLastInputAction = 0;
    mLastInputArg = 0;

    mSnapshot = *g_Fodder->mStartParams;
    mSnapshot.mWindowMode = !g_Fodder->mWindow->isFullscreen();
    mSnapshot.mBilinearFilter = mRuntimeSnapshot.mBilinearFilter;
    mSnapshot.mMouseLocked = mRuntimeSnapshot.mMouseLocked;
    g_Fodder->mStartParams->mWindowMode = mSnapshot.mWindowMode;
    g_Fodder->mStartParams->mBilinearFilter = mSnapshot.mBilinearFilter;
    g_Fodder->mStartParams->mMouseLocked = mSnapshot.mMouseLocked;

    BuildItems();
    BuildPageItems();
}

bool cOptionsMenu::AllowInput(int16 action, int16 arg) {
    if (action != GUIACT_OPT_LEFT && action != GUIACT_OPT_RIGHT &&
        action != GUIACT_OPT_ROW_PRIMARY && action != GUIACT_OPT_ACTION)
        return true;

    const uint32_t now = now_ms_u32();
    const bool repeated = action == mLastInputAction && arg == mLastInputArg;
    if (mLastInputMs && now - mLastInputMs < (repeated ? 90u : 120u))
        return false;

    mLastInputMs = now;
    mLastInputAction = action;
    mLastInputArg = arg;
    return true;
}

void cOptionsMenu::BuildItems() {
    mItems.clear();
    mPages = {
        { eOptSection::Video, "VIDEO", "DISPLAY AND WINDOW SETTINGS" },
        { eOptSection::Input, "INPUT", "WASD/ARROWS MOVE - E INTERACT" },
        { eOptSection::Skip, "FLOW", "CHOOSE WHICH SCREENS TO SHOW" },
        { eOptSection::Engine, "SYSTEM", "GAME PREFERENCES AND SOUND" },
    };

    mItems.push_back({ eOptType::Toggle, eOptSection::Video, "Display mode", OPT_WINDOW_MODE });
    mItems.push_back({ eOptType::IntRange, eOptSection::Video, "Window scale", OPT_WINDOW_SCALE, 0, 6, 1 });
    mItems.push_back({ eOptType::Toggle, eOptSection::Video, "Integer scaling", OPT_INTEGER_SCALING });
    mItems.push_back({ eOptType::EnumCycle, eOptSection::Video, "Bilinear filtering", OPT_BILINEAR_FILTERING, 0, 2 });
    mItems.push_back({ eOptType::Toggle, eOptSection::Video, "Intro videos", OPT_DISABLE_INTRO_VIDEO });

    // EnumCycle range grows to include Controller when twin-stick lands.
    mItems.push_back({ eOptType::EnumCycle, eOptSection::Input, "Controls", OPT_CONTROLS, 0, 1 });
    mItems.push_back({ eOptType::Toggle, eOptSection::Input, "Alternate mouse", OPT_ALTERNATE_MOUSE });
    mItems.push_back({ eOptType::Toggle, eOptSection::Input, "Mouse locked", OPT_MOUSE_LOCKED });
    mItems.push_back({ eOptType::IntRange, eOptSection::Input, "Mouse speed", OPT_MOUSE_SPEED, 5, 100, 5 });

    mItems.push_back({ eOptType::Toggle, eOptSection::Skip, "Intro sequence", OPT_SKIP_INTRO });
    mItems.push_back({ eOptType::Toggle, eOptSection::Skip, "Mission briefing", OPT_SKIP_BRIEFING });
    mItems.push_back({ eOptType::Toggle, eOptSection::Skip, "Service screens", OPT_SKIP_SERVICE });
    mItems.push_back({ eOptType::Toggle, eOptSection::Skip, "Recruitment hill", OPT_SKIP_RECRUIT });

    if (!mInMission && !g_Fodder->mVersionCurrent->isConsole())
        mItems.push_back({ eOptType::EnumCycle, eOptSection::Engine, "Default game", OPT_DEFAULT_GAME, 0, 1 });
    mItems.push_back({ eOptType::Toggle, eOptSection::Engine, "Copy protection", OPT_COPY_PROTECTION });
    mItems.push_back({ eOptType::Toggle, eOptSection::Engine, "Sound", OPT_DISABLE_SOUND });
    mItems.push_back({ eOptType::Toggle, eOptSection::Engine, "Cheat keys", OPT_CHEATS });
    mCount = (int16_t)mItems.size();
}

void cOptionsMenu::BuildPageItems() {
    mPageItems.clear();

    const eOptSection pageSection = mPages[mCurrentPage].section;
    for (size_t i = 0; i < mItems.size(); ++i) {
        if (mItems[i].section == pageSection)
            mPageItems.push_back((int)i);
    }

    mCount = (int16_t)mPageItems.size();
    if (mCurrentIndex < 0) mCurrentIndex = 0;
    if (mCurrentIndex > mCount) mCurrentIndex = mCount;
}

void cOptionsMenu::ChangePage(int pageIndex) {
    const int pageCount = static_cast<int>(mPages.size());
    if (pageIndex < 0) pageIndex = 0;
    if (pageIndex >= pageCount) pageIndex = pageCount - 1;

    if (mCurrentPage == pageIndex)
        return;

    mCurrentPage = (int16_t)pageIndex;
    mCurrentIndex = 0;
    BuildPageItems();
}

void cOptionsMenu::RestoreSnapshot() {
    const auto before = *g_Fodder->mStartParams;
    *g_Fodder->mStartParams = mSnapshot;
    ApplyPreferences(before);

    const auto* editedVersion = g_Fodder->mVersionCurrent;
    if (g_Fodder->mMainMenuActive && editedVersion != mOriginalVersion)
        g_Fodder->MainMenu_Setup(mOriginalVersion);
    else
        g_Fodder->VersionSwitch(mOriginalVersion);
    g_Fodder->mVersionDefault = mOriginalDefault;
    *g_Fodder->mParams = mRuntimeSnapshot;

    if (editedVersion == mOriginalVersion)
        g_Fodder->RefreshOptionsAssets(before, mInMission);
}

void cOptionsMenu::ApplyPreferences(const sFodderParameters& before) {
    auto& game = *g_Fodder;
    const auto& settings = *game.mStartParams;
    auto& runtime = *game.mParams;

    for (auto field : {&sFodderParameters::mWindowMode, &sFodderParameters::mIntegerScaling,
                       &sFodderParameters::mMouseAlternative,
                       &sFodderParameters::mMouseLocked, &sFodderParameters::mDisableSound,
                       &sFodderParameters::mCopyProtection, &sFodderParameters::mCheatsEnabled,
                       &sFodderParameters::mSkipIntro, &sFodderParameters::mDisableIntroVideo,
                       &sFodderParameters::mSkipBriefing, &sFodderParameters::mSkipService,
                       &sFodderParameters::mSkipRecruit}) {
        if (before.*field != settings.*field)
            runtime.*field = settings.*field;
    }

    if (settings.mBilinearFilter != before.mBilinearFilter)
        runtime.mBilinearFilter = settings.mBilinearFilter;
    if (settings.mWindowMode != before.mWindowMode &&
        settings.mWindowMode == game.mWindow->isFullscreen())
        game.mWindow->ToggleFullscreen();
    const bool resolutionChanged = settings.mWindowColumns != before.mWindowColumns ||
                                   settings.mWindowRows != before.mWindowRows;
    if (resolutionChanged || settings.mWindowScale != before.mWindowScale)
        ApplyWindowSizingLive(resolutionChanged);
    if (settings.mMouseAlternative != before.mMouseAlternative || settings.mMouseLocked != before.mMouseLocked)
        game.mWindow->SetRelativeMouseMode(!settings.mMouseAlternative || settings.mMouseLocked);
    if (settings.mControlScheme != before.mControlScheme)
        runtime.mControlScheme = settings.mControlScheme;
    if (settings.mMouseSpeed != before.mMouseSpeed) {
        runtime.mMouseSpeed = settings.mMouseSpeed;
        game.mWindow->SetMouseSpeed(settings.mMouseSpeed);
    }
    if (settings.mDefaultPlatform != before.mDefaultPlatform)
        runtime.mDefaultPlatform = settings.mDefaultPlatform;
    if (settings.mDefaultGame != before.mDefaultGame)
        runtime.mDefaultGame = settings.mDefaultGame;
}

int cOptionsMenu::GetInt(const sOptItem& item) const {

    switch (item.id) {
    case OPT_WINDOW_MODE:
        if (g_Fodder->mWindow)
            return g_Fodder->mWindow->isFullscreen() ? 0 : 1;
        return g_Fodder->mStartParams->mWindowMode ? 1 : 0;
    case OPT_WINDOW_SCALE:
        if (g_Fodder->mWindow && !g_Fodder->mWindow->isFullscreen())
            return g_Fodder->mWindow->GetScaler();
        return (int)g_Fodder->mStartParams->mWindowScale;
    case OPT_INTEGER_SCALING:  return g_Fodder->mStartParams->mIntegerScaling ? 1 : 0;
    case OPT_BILINEAR_FILTERING: return static_cast<int>(g_Fodder->mStartParams->mBilinearFilter);

    case OPT_WINDOW_COLUMNS:   return (int)g_Fodder->mStartParams->mWindowColumns;
    case OPT_WINDOW_ROWS:      return (int)g_Fodder->mStartParams->mWindowRows;
    case OPT_COPY_PROTECTION:  return g_Fodder->mStartParams->mCopyProtection ? 1 : 0;

    case OPT_CONTROLS:         return g_Fodder->mStartParams->mControlScheme == eControlScheme_KeyboardMouse ? 1 : 0;
    case OPT_ALTERNATE_MOUSE:  return g_Fodder->mStartParams->mMouseAlternative ? 1 : 0;
    case OPT_MOUSE_LOCKED:     return g_Fodder->mStartParams->mMouseLocked ? 1 : 0;
    case OPT_MOUSE_SPEED:      return (int)(g_Fodder->mStartParams->mMouseSpeed * 10.0f + 0.5f);

    case OPT_DISABLE_SOUND:    return g_Fodder->mStartParams->mDisableSound ? 0 : 1;
    case OPT_CHEATS:           return g_Fodder->mStartParams->mCheatsEnabled ? 1 : 0;

    case OPT_SKIP_INTRO:       return g_Fodder->mStartParams->mSkipIntro ? 0 : 1;
    case OPT_DISABLE_INTRO_VIDEO: return g_Fodder->mStartParams->mDisableIntroVideo ? 0 : 1;
    case OPT_SKIP_BRIEFING:    return g_Fodder->mStartParams->mSkipBriefing ? 0 : 1;
    case OPT_SKIP_SERVICE:     return g_Fodder->mStartParams->mSkipService ? 0 : 1;
    case OPT_SKIP_RECRUIT:     return g_Fodder->mStartParams->mSkipRecruit ? 0 : 1;


    case OPT_DEFAULT_GAME:     return (g_Fodder->mStartParams->mDefaultGame == eGame::CF2) ? 1 : 0;

    default: return 0;
    }
}

static void ApplyWindowSizingLive(bool pResolutionChanged) {
    if (!g_Fodder || !g_Fodder->mWindow || !g_Fodder->mStartParams)
        return;

    const size_t scale = g_Fodder->mStartParams->mWindowScale;

    if (pResolutionChanged) {
        g_Fodder->Window_UpdateScreenSize();
        if (g_Fodder->mBriefing_Screen_Active)
            g_Fodder->Briefing_Set_Objectives_Scene_Size();
    }

    if (scale == 0) {
        g_Fodder->mWindow->CalculateWindowSize();
        return;
    }

    g_Fodder->mWindow->SetWindowSize((int)scale);
}

void cOptionsMenu::SetInt(const sOptItem& item, int v) {
    auto& game = *g_Fodder;
    auto& settings = *game.mStartParams;
    const auto before = settings;
    const int optId = item.id;
    switch (optId) {
    case OPT_WINDOW_MODE:         settings.mWindowMode = v != 0; break;
    case OPT_WINDOW_SCALE:        settings.mWindowScale = clamp_int(v, 0, 6); break;
    case OPT_WINDOW_COLUMNS:      settings.mWindowColumns = clamp_int(v, 0, 80); break;
    case OPT_WINDOW_ROWS:         settings.mWindowRows = clamp_int(v, 0, 60); break;
    case OPT_INTEGER_SCALING:     settings.mIntegerScaling = v != 0; break;
    case OPT_BILINEAR_FILTERING:  settings.mBilinearFilter = static_cast<BilinearFilter>(v); break;
    case OPT_COPY_PROTECTION:     settings.mCopyProtection = v != 0; break;
    case OPT_CONTROLS:            settings.mControlScheme = v == 1 ? eControlScheme_KeyboardMouse : eControlScheme_Classic; break;
    case OPT_ALTERNATE_MOUSE:     settings.mMouseAlternative = v != 0; break;
    case OPT_MOUSE_LOCKED:        settings.mMouseLocked = v != 0; break;
    case OPT_MOUSE_SPEED:         settings.mMouseSpeed = clamp_int(v, 5, 100) / 10.0f; break;
    case OPT_DISABLE_SOUND:       settings.mDisableSound = v == 0; break;
    case OPT_CHEATS:              settings.mCheatsEnabled = v != 0; break;
    case OPT_SKIP_INTRO:          settings.mSkipIntro = v == 0; break;
    case OPT_DISABLE_INTRO_VIDEO: settings.mDisableIntroVideo = v == 0; break;
    case OPT_SKIP_BRIEFING:       settings.mSkipBriefing = v == 0; break;
    case OPT_SKIP_SERVICE:        settings.mSkipService = v == 0; break;
    case OPT_SKIP_RECRUIT:        settings.mSkipRecruit = v == 0; break;
    case OPT_DEFAULT_GAME:       settings.mDefaultGame = v == 1 ? eGame::CF2 : eGame::CF1; break;
    default: return;
    }

    ApplyPreferences(before);
    if (optId == OPT_DEFAULT_GAME) {
        const auto* version = mInMission
            ? game.mVersions->GetForCampaign(game.mVersionCurrent->mName, settings.mDefaultPlatform)
            : game.mVersions->GetRetail(settings.mDefaultPlatform, settings.mDefaultGame);
        if (version && version->mPlatform == settings.mDefaultPlatform &&
            version->mGame == (mInMission ? game.mVersionCurrent->mGame : settings.mDefaultGame) &&
            (!game.mMainMenuActive || version->isCannonFodder1())) {
            if (game.mMainMenuActive && version != game.mVersionCurrent)
                game.MainMenu_Setup(version);
            else
                game.VersionSwitch(version);
            game.mVersionDefault = game.mVersionCurrent;
        }
    }
    game.RefreshOptionsAssets(before, mInMission);
}

std::string cOptionsMenu::FormatValue(const sOptItem& it) const {
    const int v = GetInt(it);

    if (it.id == OPT_WINDOW_MODE)
        return v ? "WINDOWED" : "FULLSCREEN";

    if (it.id == OPT_BILINEAR_FILTERING) {
        const auto mode = static_cast<BilinearFilter>(v);
        if (mode == BilinearFilter::Auto) return "AUTO";
        return mode == BilinearFilter::On ? "ON" : "OFF";
    }

    if (it.type == eOptType::Toggle)
        return v ? "ON" : "OFF";

    if (it.id == OPT_WINDOW_SCALE) {
        if (v == 0) return "AUTO";
        return std::to_string(v) + "X";
    }

    if (it.id == OPT_WINDOW_COLUMNS) {
        if (v == 0) return "AUTO";
        return std::to_string(v);
    }

    if (it.id == OPT_WINDOW_ROWS) {
        if (v == 0) return "AUTO";
        return std::to_string(v);
    }


    if (it.id == OPT_CONTROLS) {
        return (v == 1) ? "KEYBOARD+MOUSE" : "CLASSIC";
    }

    if (it.id == OPT_DEFAULT_GAME) {
        return (v == 1) ? "CF2" : "CF1";
    }

    if (it.id == OPT_MOUSE_SPEED) {
        return std::to_string(v / 10) + "." + std::to_string(v % 10) + "X";
    }

    return std::to_string(v);
}

void cOptionsMenu::Draw() {
    g_Fodder->GUI_Element_Reset();

    constexpr uint32_t fadeDuration = 160;
    const auto elapsed = std::min(now_ms_u32() - mOpenedAt, fadeDuration);
    const auto brightness = static_cast<uint16>(256 - 128 * elapsed / fadeDuration);
    const auto* palette = g_Fodder->mGraphics->PrepareMenuPalette(*g_Fodder->mSurface2, true);
    cSurface::OutlinedOverlay overlay(*g_Fodder->mSurface, cSurface::OutlinedOverlay::Backdrop::Dimmed,
        palette, brightness);

    const auto screen = g_Fodder->mWindow->GetScreenSize();
    const bool recruit = g_Fodder->mRecruit_Screen_Active;
    const int sidebar = (mInMission || recruit) ? SIDEBAR_WIDTH : 0;
    const int width = std::min(320, screen.getWidth() - sidebar);
    const int panelLeft = sidebar + (screen.getWidth() - sidebar - width) / 2;
    const int center = panelLeft + width / 2;
    const bool compact = width < 255;
    const int top = recruit ? 28 : 10;
    const int rowBaseY = top + 57;
    const int rowH = RowH();
    const int footerY = screen.getHeight() - 26;
#ifndef __EMSCRIPTEN__
    const bool showData = !mInMission;
#else
    constexpr bool showData = false;
#endif
    const int rowsEnd = footerY - (showData ? 18 : 0);
    mShownItems = std::max(1, (rowsEnd - rowBaseY) / rowH);
    mCurrentIndex = std::min<int>(mCurrentIndex, std::max(0, mCount - mShownItems));

    const bool platformPicker = IsPlatformPicker();
    const auto drawLabel = [&](const std::string& text, int x1, int x2, int y,
                                eTextAlign align = eTextAlign::Centre) {
        if (align == eTextAlign::Left) {
            g_Fodder->String_Print_Small_Left(trunc_label_px(text, x2 - x1), x1, y);
        } else {
            g_Fodder->String_Print_Small_CentreInBox(text, x1, x2, y);
        }
    };
    auto button = [&](const std::string& text, int x1, int x2, int y,
                      int16 action, int16 arg, bool selected = false, bool compactLabel = false) {
        const bool hover = g_Fodder->mMouseX + 0x20 >= x1 &&
            g_Fodder->mMouseX + 0x20 <= x2 &&
            g_Fodder->mMouseY >= y && g_Fodder->mMouseY <= y + 15;
        if (compactLabel) {
            const int textWidth = g_Fodder->Sidebar_Menu_MeasureWidth(text);
            g_Fodder->Sidebar_Menu_Print(text, x1 + (x2 - x1 - textWidth) / 2, y + 5);
        } else {
            drawLabel(text, x1, x2, y + 5);
        }
        if (hover || (platformPicker && selected))
            g_Fodder->Briefing_DrawBox(x1, y, x2 - x1, 16, 0xF3);
        if (selected && !platformPicker)
            g_Fodder->Briefing_Draw_Horizontal_Line(x1 + 0x14, x2 + 0x0C, y + 0x20, 0xF3);
        SetupRowHitbox(x1, x2, y, 16);
        g_Fodder->GUI_Button_Setup_New(Gui_OptionsMenu_Click, this, action, arg);
    };

    g_Fodder->mString_GapCharID = 0;
    const auto title = [&](const std::string& text) {
        const int textWidth = g_Fodder->String_MeasureWidth(mFont_Underlined_Width, text);
        g_Fodder->String_Print_Large(text, false, center - textWidth / 2, top);
    };
    if (platformPicker) {
        title("PLATFORM");
        for (int16 i = 0; i < static_cast<int16>(mChoices.size()); ++i) {
            const auto& choice = mChoices[i];
            const auto label = choice.version == g_Fodder->mVersionCurrent ? choice.label + "  CURRENT" : choice.label;
            button(label, panelLeft + 12, panelLeft + width - 12, top + 28 + i * rowH,
                GUIACT_PLATFORM_PICK, i, i == mPlatformFocus);
        }
        button("BACK", center - 45, center + 45, footerY, GUIACT_OPT_BACK, 0);
        g_Fodder->Mouse_DrawCursor();
        return;
    }

    title("OPTIONS");
    if (mCount > mShownItems) {
        if (mCurrentIndex > 0)
            button("^", panelLeft + 6, panelLeft + 24, top, GUIACT_OPT_UP, 0);
        if (mCurrentIndex + mShownItems < mCount)
            button("V", panelLeft + width - 24, panelLeft + width - 6, top, GUIACT_OPT_DOWN, 0);
    }
    const int pageCount = static_cast<int>(mPages.size());
    const int tabWidth = (width - 12) / pageCount;
    for (int16 i = 0; i < pageCount; ++i) {
        const auto& page = mPages[i];
        const int x = panelLeft + 6 + i * tabWidth;
        button(page.label, x, x + tabWidth - 2, top + 22, GUIACT_OPT_TAB, i, i == mCurrentPage,
            compact || tabWidth < 48);
    }

    const std::string description = mPages[mCurrentPage].description;
    const int descriptionWidth = g_Fodder->Sidebar_Menu_MeasureWidth(description);
    g_Fodder->Sidebar_Menu_Print(description, center - descriptionWidth / 2, top + 44,
                                cFodder::eSidebarMenuColor::Inactive);

    for (int16 vis = 0; vis < mShownItems; ++vis) {
        const int pageIndex = mCurrentIndex + vis;
        if (pageIndex >= mCount) break;
        const int idx = mPageItems[pageIndex];
        const sOptItem& item = mItems[idx];
        const int y = rowBaseY + vis * rowH;
        const bool hasArrows = item.type == eOptType::IntRange || item.type == eOptType::EnumCycle;
        const int labelX = panelLeft + 10;
        const int valueRight = panelLeft + width - 10;
        const int valueLeft = valueRight - 82;
        if (compact)
            g_Fodder->Sidebar_Menu_Print(item.label, labelX, y + 5);
        else
            drawLabel(item.label, labelX, valueLeft - 5, y + 5, eTextAlign::Left);

        if (hasArrows) {
            // Use explicit direction glyphs rather than letter-like controls.
            button("<", valueLeft, valueLeft + 16, y, GUIACT_OPT_LEFT, (int16)idx);
            drawLabel(FormatValue(item), valueLeft + 17, valueRight - 17, y + 5);
            button(">", valueRight - 16, valueRight, y, GUIACT_OPT_RIGHT, (int16)idx);
        }
        else {
            button(FormatValue(item), valueLeft, valueRight, y, GUIACT_OPT_ROW_PRIMARY, (int16)idx);
        }

        // Register after the arrow controls so their narrower targets win.
        SetupRowHitbox(labelX, valueRight, y, rowH);
        g_Fodder->GUI_Button_Setup_New(Gui_OptionsMenu_Click, this, GUIACT_OPT_ROW_PRIMARY, (int16)idx);
    }

    if (showData)
        button("ADD GAME DATA", center - 65, center + 65, footerY - 18, GUIACT_OPT_ADD_DATA, 0);
    const int footerWidth = (width - 12) / 3;
    const int footerLeft = panelLeft + 6;
    button("DEFAULTS", footerLeft, footerLeft + footerWidth - 2, footerY, GUIACT_OPT_ACTION, OPT_DEFAULTS, false, compact);
    button("SAVE", footerLeft + footerWidth, footerLeft + 2 * footerWidth - 2, footerY, GUIACT_OPT_SAVE, 0, false, compact);
    button("CANCEL", footerLeft + 2 * footerWidth, footerLeft + 3 * footerWidth - 2, footerY, GUIACT_OPT_CANCEL, 0, false, compact);
    g_Fodder->Mouse_DrawCursor();
}

void cOptionsMenu::OnKey(uint8 key) {
    if (key == SDL_SCANCODE_ESCAPE ||
        key == (IsPlatformPicker() ? SDL_SCANCODE_F1 : SDL_SCANCODE_F3)) {
        OnBack();
        return;
    }

    if (!IsPlatformPicker()) {
        if (key == SDL_SCANCODE_UP)
            OnUp();
        else if (key == SDL_SCANCODE_DOWN)
            OnDown();
        return;
    }

    const int count = static_cast<int>(mChoices.size());
    if (key == SDL_SCANCODE_UP)
        mPlatformFocus = (mPlatformFocus + count - 1) % count;
    else if (key == SDL_SCANCODE_DOWN)
        mPlatformFocus = (mPlatformFocus + 1) % count;
    else if (key == SDL_SCANCODE_RETURN || key == SDL_SCANCODE_KP_ENTER)
        OnRowClick(GUIACT_PLATFORM_PICK, mPlatformFocus);
}

void cOptionsMenu::OnUp() {
    if (mCurrentIndex > 0) --mCurrentIndex;
}

void cOptionsMenu::OnDown() {
    if (mCurrentIndex + mShownItems < mCount) ++mCurrentIndex;
}

void cOptionsMenu::OnBack() {
    if (!IsPlatformPicker())
        RestoreSnapshot();
    mDone = true;
}

void cOptionsMenu::Adjust(sOptItem& it, int dir) {
    if (it.type == eOptType::Toggle) {
        SetInt(it, GetInt(it) ? 0 : 1);
        return;
    }

    if (it.type == eOptType::IntRange) {
        int v = GetInt(it);
        v += dir * it.step;
        v = clamp_int(v, it.minv, it.maxv);
        SetInt(it, v);
        return;
    }

    if (it.type == eOptType::EnumCycle) {
        int v = GetInt(it);
        v += dir;
        if (v < it.minv) v = it.maxv;
        if (v > it.maxv) v = it.minv;
        SetInt(it, v);
        return;
    }
}

void cOptionsMenu::ResetDefaults() {
    const sFodderParameters defaults;
    const auto before = *g_Fodder->mStartParams;
    auto& settings = *g_Fodder->mStartParams;
    for (auto field : {&sFodderParameters::mWindowMode, &sFodderParameters::mIntegerScaling,
                       &sFodderParameters::mMouseAlternative,
                       &sFodderParameters::mMouseLocked, &sFodderParameters::mDisableSound,
                       &sFodderParameters::mCopyProtection, &sFodderParameters::mCheatsEnabled,
                       &sFodderParameters::mSkipIntro, &sFodderParameters::mDisableIntroVideo,
                       &sFodderParameters::mSkipBriefing, &sFodderParameters::mSkipService,
                       &sFodderParameters::mSkipRecruit})
        settings.*field = defaults.*field;
    settings.mBilinearFilter = defaults.mBilinearFilter;
    settings.mControlScheme = defaults.mControlScheme;
    settings.mWindowScale = defaults.mWindowScale;
    settings.mMouseSpeed = defaults.mMouseSpeed;
    ApplyPreferences(before);
    g_Fodder->RefreshOptionsAssets(before, mInMission);
}

void cOptionsMenu::OnRowClick(int16 action, int16 arg) {
    // IMPORTANT: cooldown / debounce (prevents 60Hz flicker changes)
    if (!AllowInput(action, arg))
        return;

    if (action == GUIACT_OPT_UP) { OnUp(); return; }
    if (action == GUIACT_OPT_DOWN) { OnDown(); return; }
    if (action == GUIACT_OPT_BACK) { OnBack(); return; }
    if (action == GUIACT_OPT_TAB) { ChangePage(arg); return; }
    if (action == GUIACT_OPT_SAVE) { mDone = mApplied = g_Fodder->mStartParams->SaveIni(); return; }
    if (action == GUIACT_OPT_CANCEL) { OnBack(); return; }
    if (action == GUIACT_PLATFORM_PICK) {
        mSelectedPlatform = arg;
        mDone = true;
        return;
    }
    if (action == GUIACT_OPT_ADD_DATA) {
        // The outer loop owns the modal transition and retains these options.
        mAddGameData = true;
        return;
    }

    if (action == GUIACT_OPT_ACTION) {
        const int actionId = (int)arg;
        if (actionId == OPT_DEFAULTS) { ResetDefaults(); return; }
        return;
    }

    const int idx = (int)arg;
    if (idx < 0 || idx >= (int)mItems.size()) return;

    sOptItem& it = mItems[(size_t)idx];

    if (action == GUIACT_OPT_LEFT) { Adjust(it, -1); return; }
    if (action == GUIACT_OPT_RIGHT) { Adjust(it, +1); return; }

    if (it.type == eOptType::Toggle) {
        Adjust(it, +1);
    }
}

bool cFodder::SettingsShortcut_Run(bool pInMission) {
    if (mExit || mVersionPlatformSwitchDisabled || mSettingsOverlayActive || !mVersionCurrent)
        return false;
    const uint8 key = std::exchange(mSettingsShortcut, 0);
    if (!key)
        return false;

    const auto* previousVersion = mVersionCurrent;
    if (key == SDL_SCANCODE_F3) {
        Options_Menu_Run(pInMission);
    }
    else {
        if (!mMainMenuActive && previousVersion->isDemo())
            return false;

        std::vector<PlatformChoice> choices;
        const auto game = mVersionCurrent->mGame;
        for (const auto& info : GamePlatforms) {
            const auto platform = info.mPlatform;
            const auto* version = mVersions->GetRetail(platform, game);
            if (!version && mMainMenuActive && game == eGame::CF2)
                version = mVersions->GetRetail(platform, eGame::CF1);
            if (!version)
                continue;
            if (version != previousVersion && pInMission && mMapLoaded &&
                !version->hasTileset(mMapLoaded->getTileType(), mMapLoaded->getTileSub()))
                continue;
            choices.push_back({version, info.mDisplayName});
        }
        if (choices.empty())
            return false;

        cOptionsMenu picker;
        picker.Open(pInMission, std::move(choices));
        SettingsOverlay_Run(picker, pInMission);
        const auto* selected = picker.SelectedPlatform();
        if (!selected || mExit)
            return true;

        const auto* version = selected->version;
        mStartParams->mDefaultPlatform = mParams->mDefaultPlatform = version->mPlatform;
        mStartParams->mDefaultGame = mParams->mDefaultGame = version->mGame;
        if (version != previousVersion) {
            if (mMainMenuActive)
                MainMenu_Setup(version);
            else {
                const int track = mMusic_CurrentTrack;
                VersionSwitch(version);
                if (pInMission) {
                    const bool pendingMusicChange = mMapTile_Music_Play;
                    Music_Play_Tileset(track > 0 ? track : -1);
                    mMapTile_Music_Play = pendingMusicChange;
                    mSound->Music_SetVolume(-1, 0x10);
                }
            }
        }

        mVersionDefault = mVersionCurrent;
        WindowTitleBaseSetup();
    }

    return true;
}

bool cFodder::Options_Menu_Run(bool pInMission) {
    cOptionsMenu menu;
    menu.Open(pInMission);
    return SettingsOverlay_Run(menu, pInMission);
}

bool cFodder::SettingsOverlay_Run(cOptionsMenu& menu, bool pInMission) {
    const auto resetInput = [this]() {
        mMouse_Button_Left_Toggle = 0;
        mMouse_EventLastButtonsPressed = 0;
        mMouse_EventLastWheel.mY = 0;
        mMouseButtonStatus = 0;
        mKeyCode = 0;
        mKeyCodeAscii = 0;
        mInput_LastKey = 0;
        mSettingsOverlayKey = 0;
    };

    const auto prevInterruptCallback = mInterruptCallback;
    const bool drawWorld = pInMission || mMainMenuActive;
    const auto mouseExit = mMouse_Exit_Loop;
    decltype(mGUI_Elements) previousElements;
    auto* const previousNextElement = mGUI_NextFreeElement;
    std::copy(std::begin(mGUI_Elements), std::end(mGUI_Elements), std::begin(previousElements));

    mSettingsOverlayActive = true;
    mSettingsPausePhase = !mMainMenuActive;
    resetInput();

    const auto draw = [this, &menu, drawWorld, pInMission, &prevInterruptCallback]() {
        if (drawWorld) {
            DrawWorld();
            if (pInMission)
                mGraphics->CopySidebarToSurface(0, mSurface);
        } else if (mRecruit_Screen_Active && prevInterruptCallback) {
            // Restore the hillside first, then redraw the recruits and roster.
            mSurface->Restore();
            prevInterruptCallback();
        }
        menu.Draw();
    };
    mInterruptCallback = draw;

    draw();
    while (!menu.IsDone() && !mExit) {
        if (mMainMenuActive && mPhase_InterruptTicks >= 3) {
            mPhase_InterruptTicks = 0;
            Mission_Sprites_Handle();
            Sound_Tick();
        }

        if (drawWorld && mSurface->isPaletteAdjusting())
            mSurface->palette_FadeTowardNew();

        if (mMouse_EventLastWheel.mY > 0)
            menu.OnUp();
        else if (mMouse_EventLastWheel.mY < 0)
            menu.OnDown();
        mMouse_EventLastWheel.mY = 0;

        menu.OnKey(std::exchange(mSettingsOverlayKey, 0));
        if (!menu.IsDone() && Mouse_Button_Left_Toggled() >= 0)
            GUI_Handle_Element_Mouse_Check(mGUI_Elements);

#ifndef __EMSCRIPTEN__
        if (!menu.IsDone() && menu.ConsumeGameDataRequest() && !mExit) {
            const sFodderParameters draft = *mStartParams;
            const sFodderParameters runtimeDraft = *mParams;
            const sGameVersion* optionsVersion = mVersionCurrent;

            // The wizard persists its data paths independently of this draft.
            *mStartParams = menu.SettingsSnapshot();
            mInterruptCallback = []() {};
            GUI_Element_Reset();
            resetInput();
            mPhase_In_Progress = false;
            mSettingsOverlayActive = false;
            const bool switchDisabled = std::exchange(mVersionPlatformSwitchDisabled, true);
            Setup_Wizard_Run(true);
            mVersionPlatformSwitchDisabled = switchDisabled;
            mSettingsOverlayActive = true;

            *mStartParams = draft;
            mPhase_In_Progress = false;
            if (!mExit) {
                VersionSwitch(optionsVersion);
                *mParams = runtimeDraft;
                MainMenu_Setup();
                mInterruptCallback = draw;
                draw();
            }
            resetInput();
        }
#endif

        if (!menu.IsDone())
            Video_Sleep();
    }

    mInterruptCallback = prevInterruptCallback;
    mSettingsOverlayActive = false;
    mSettingsPausePhase = false;
    GUI_Element_Reset();
    resetInput();
    mMouse_Exit_Loop = mouseExit;
    mSurface->Restore();
    if (!drawWorld) {
        std::copy(std::begin(previousElements), std::end(previousElements), std::begin(mGUI_Elements));
        mGUI_NextFreeElement = previousNextElement;
    }
    if (!mExit) {
        if (pInMission) {
            mGUI_Sidebar_Setup = 0;
            while (mGUI_Sidebar_Setup >= 0)
                GUI_Sidebar_Setup();
            DrawWorld();
            mGraphics->CopySidebarToSurface(0, mSurface);
            Mouse_DrawCursor();
        }
        else if (mInterruptCallback) {
            mInterruptCallback();
        }
    }
    return menu.WasApplied();
}
