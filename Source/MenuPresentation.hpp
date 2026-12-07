/* Open Fodder - SPDX-License-Identifier: GPL-3.0-or-later */
#pragma once

#include "Network/NetworkMenuText.hpp"

namespace MenuPresentation {
inline std::string FitText(const std::string& text, int width, cFodder* game = nullptr) {
    const auto advance = [game](unsigned char ch) {
        const char character[] = {char(ch), '\0'};
        return game ? game->String_MeasureWidth(mFont_Briefing_Width, character) : mFont_Briefing_Width[ch];
    };
    std::string result;
    int used = 0;
    const int ellipsisWidth = 3 * advance('.');
    for (const unsigned char raw : text) {
        const auto ch = raw >= 32 && raw < 127 ? (unsigned char)std::toupper(raw) : (unsigned char)'?';
        const int size = advance(ch);
        if (used + size > width) {
            while (!result.empty() && used + ellipsisWidth > width) {
                used -= advance(result.back());
                result.pop_back();
            }
            return result + "...";
        }
        result.push_back(char(ch));
        used += size;
    }
    return result;
}
// Compose outlined menu text over a freshly drawn scene. Keep the mask local
// so nested menus never inherit another page's lettering or hit targets.
class Frame {
    static cSurface& Prepare(cFodder& game) {
        if (game.mMapLoaded && game.mMap && !game.mMap->empty())
            game.DrawWorld();
        else
            game.mSurface->clearBuffer();
        game.GUI_Element_Reset();
        return *game.mSurface;
    }

    cSurface::OutlinedOverlay mOverlay;

public:
    explicit Frame(cFodder& game)
        : mOverlay(Prepare(game), cSurface::OutlinedOverlay::Backdrop::Normal,
            game.mGraphics->PrepareMenuPalette(*game.mSurface2)) {}
};

inline void Text(cFodder& game, const std::string& text, int left, int right, int y, bool large = false) {
    if (large) {
        const auto width = game.String_MeasureWidth(mFont_Underlined_Width, text);
        game.String_Print_Large(text, false, std::max(left, (left + right - width) / 2), y);
    } else {
        game.String_Print_Small_CentreInBox(FitText(text, right - left, &game), left, right, y);
    }
}

inline void LeftText(cFodder& game, const std::string& text, int x, int y) {
    game.String_Print_Small_Left(text, x, y);
}

inline void Animate(cFodder& game) {
    if (game.mPhase_InterruptTicks >= 3) {
        game.mPhase_InterruptTicks = 0;
        game.Mission_Sprites_Handle();
        game.Sound_Tick();
    }
}

inline void Title(cFodder& game, const char* title, const char* subtitle) {
    game.mString_GapCharID = 0;
    Text(game, title, 0, 320, 19, true);
    Text(game, subtitle, 14, 306, 44);
}

// Establish the same geometry for drawing and subsequent button registration.
inline void Button(cFodder& game, const std::string& text, int x1, int x2, int y,
                   bool selected = false, bool enabled = true) {
    const bool hover = enabled && game.mMouseX + 32 >= x1 && game.mMouseX + 32 <= x2 &&
        game.mMouseY >= y && game.mMouseY <= y + 15;
    Text(game, text, x1 + 6, x2 - 6, y + 5);
    if (hover || selected) game.Briefing_DrawBox(x1, y, x2 - x1, 16, 0xF3);
    game.mGUI_Temp_X = int16(x1);
    game.mGUI_Temp_Y = int16(y);
    game.mGUI_Temp_Width = int16(x2 - x1);
    game.mGUI_Draw_LastHeight = 10;
}
}
