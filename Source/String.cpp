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
#include "FontData_Special.hpp"

#include <algorithm>
#include <cctype>
#include <array>
#include <cstring>

void cFodder::String_Input_Print(int16 pPosY) {
    GUI_Input_CheckKey();

    GUI_Render_Text_Centred(mInput.c_str(), pPosY);

    if (mKeyCodeAscii == 0x0D && mInput.size())
        mGUI_SaveLoadAction = 2;

    if (mKeyCodeAscii == 8)
        goto loc_2E675;

    // Is Number
    if (mKeyCodeAscii >= 0x30 && mKeyCodeAscii <= 0x39)
        goto loc_2E636;

    if (mKeyCodeAscii < 0x41 || mKeyCodeAscii > 0x5A)
        goto loc_2E6A4;

loc_2E636:;
    if (mInput.size() >= 12)
        goto loc_2E6A4;

    mInput.push_back((char)mKeyCodeAscii);

    goto loc_2E6A4;

loc_2E675:;

    if (mInput.size()) {
        mInput.pop_back();
    }

loc_2E6A4:;
    String_Input_Check();
}

void cFodder::String_Input_Check() {

    if (mKeyCodeAscii != 0x0D) {
        byte_44AC0 &= 0x3F;
        if (byte_44AC0 < 0x20)
            goto loc_2E6EA;
    }
    return;

loc_2E6EA:;
}

void cFodder::String_Print_Small(std::string pText, const size_t pY) {
    std::transform(pText.begin(), pText.end(), pText.begin(), ::toupper);

    String_CalculateWidth(320, mFont_Briefing_Width, pText);
    String_Print(eGFX_BRIEFING, mFont_Briefing_Width, 0, mGUI_Temp_X, pY, pText);
}

void cFodder::String_Print_Small(std::string pText, const size_t pX, const size_t pY) {
    std::transform(pText.begin(), pText.end(), pText.begin(), ::toupper);

    String_CalculateWidth(320, mFont_Briefing_Width, pText);
    String_Print(eGFX_BRIEFING, mFont_Briefing_Width, 0, pX, pY, pText);
}

void cFodder::String_Print_Large(std::string pText, const bool pOverAndUnderLine, const size_t pY) {
    std::transform(pText.begin(), pText.end(), pText.begin(), ::toupper);

    String_CalculateWidth(320, mFont_Underlined_Width, pText);
    String_Print(eGFX_BRIEFING, mFont_Underlined_Width, pOverAndUnderLine == true ? 1 : 3, mGUI_Temp_X, pY, pText);
}

void cFodder::String_Print_Large(std::string pText, const bool pOverAndUnderLine, const size_t pX, const size_t pY) {
	std::transform(pText.begin(), pText.end(), pText.begin(), ::toupper);

	String_CalculateWidth(320, mFont_Underlined_Width, pText);
	String_Print(eGFX_BRIEFING, mFont_Underlined_Width, pOverAndUnderLine == true ? 1 : 3, pX, pY, pText);
}

namespace {
const ConsoleBriefingFont::Glyph& BriefingGlyph(const ConsoleBriefingFont& pFont, bool pLarge, uint8 pCharacter) {
    const auto& glyphs = pLarge ? pFont.mLarge : pFont.mSmall;
    const auto& glyph = glyphs[pCharacter < 128 ? std::toupper(pCharacter) : ' '];
    return glyph.mAdvance ? glyph : glyphs[' '];
}
}

int32 cFodder::String_MeasureWidth(const uint8* pWidths, const char* pString) {
    const bool large = pWidths == mFont_Underlined_Width;
    const auto* font = mGraphics && mSurface && (large || pWidths == mFont_Briefing_Width) &&
        mSurface->HasBriefingFontPalette() ? mGraphics->BriefingFont() : nullptr;
    int32 w = 0;
    for (const char* Text = pString; *Text; ++Text) {
        uint8 Char = (uint8)(*Text);
        if (Char == 0xFE || Char == 0xFD || Char == 0xFF)
            break;
        w += font ? BriefingGlyph(*font, large, Char).mAdvance : pWidths[Char];
    }
    return w;
}

int32 cFodder::String_MeasureWidth(const uint8* pWidths, const std::string& pString) {
    return String_MeasureWidth(pWidths, pString.c_str());
}

void cFodder::String_Print_DrawTinyGlyph(const sBriefingSpecialGlyph* pGlyph,
    size_t pPosX, size_t pPosY, cSurface* pTarget) {
    if (!pTarget)
        pTarget = mSurface;
    if (!pGlyph || !pTarget)
        return;

    // GUI sprite coordinates exclude the 16-pixel surface border.
    const int32 baseX = static_cast<int32>(pPosX) + 16;
    const int32 baseY = static_cast<int32>(pPosY) + 16;

    const size_t surfW = pTarget->GetWidth();
    const size_t surfH = pTarget->GetHeight();
    uint8* buf = pTarget->GetSurfaceBuffer();
    if (!buf)
        return;

    // Sample the actual briefing-font sprite for letter 'A' (slot 0 in
    // the briefing sheet — String_Print maps 'A' = 0x41 to NextChar 0).
    // Every shipped briefing letter in pstuff is encoded with exactly
    // two distinct nibble values: a STROKE nibble for the letter body
    // and a BEVEL nibble for the bottom/right shadow that sits beneath
    // it. We read those two nibbles straight off the sprite, so the
    // colours we paint are always pixel-identical to what the engine
    // paints for A-Z. Earlier attempts (sample-from-surface and
    // histogram-based picks) kept getting fooled by the candidate-list
    // box border (also in 0xF1..0xFF), the per-row palette swap, or by
    // a glyph having more shadow than stroke pixels.
    //
    // Sprite frames decode as packed nibbles: each byte holds two
    // pixels (high nibble first, low nibble second), zero is the
    // transparent colour. Stride is `mPalleteIndex` bytes per row
    // (240 / 0xF0 for pstuff). Once we have the two nibbles, the final
    // surface colours are nibble | mPalleteIndex (0xF0) — exactly what
    // DrawSprite produces.
    struct ColourPair { uint8 stroke; uint8 shadow; };
    static ColourPair sCachedCol{ 0, 0 };
    auto resolveBriefingColours = [&]() -> ColourPair {
        if (sCachedCol.stroke) return sCachedCol;
        const sSpriteSheet* a = mGraphics->GetSpriteFrame(eGFX_BRIEFING, 0, 0);
        if (!a || a->mColCount <= 0 || a->mRowCount <= 0)
            return ColourPair{ 0, 0 };
        const uint8* gp = a->GetDrawSource(*mGraphics).mData;
        if (!gp) return ColourPair{ 0, 0 };
        // Histogram nibbles 1..15 across the full sprite cell.
        uint16 hist[16] = { 0 };
        const int32 cols = (int32)a->mColCount;       // pixels wide
        const int32 rows = (int32)a->mRowCount;       // rows
        const int32 stride = a->mPalleteIndex;         // bytes per row
        for (int32 r = 0; r < rows; ++r) {
            const uint8* row = gp + (size_t)r * (size_t)stride;
            for (int32 c = 0; c < (cols >> 1); ++c) {
                uint8 b = row[c];
                uint8 hi = (uint8)(b >> 4);
                uint8 lo = (uint8)(b & 0x0F);
                if (hi) hist[hi]++;
                if (lo) hist[lo]++;
            }
        }
        // Top two populated bins by frequency.
        int n1 = 0, n2 = 0; uint16 c1 = 0, c2 = 0;
        for (int n = 1; n <= 15; ++n) {
            if (hist[n] > c1) { c2 = c1; n2 = n1; c1 = hist[n]; n1 = n; }
            else if (hist[n] > c2) { c2 = hist[n]; n2 = n; }
        }
        ColourPair r{ 0, 0 };
        if (n1) r.stroke = (uint8)(0xF0 | n1);
        if (n2) r.shadow = (uint8)(0xF0 | n2);
        // Cache only when we got both — otherwise retry next frame.
        if (r.stroke && r.shadow) sCachedCol = r;
        return r;
    };

    ColourPair col = resolveBriefingColours();
    if (!col.stroke) {
        // Fall back to two colours from the briefing palette.
        col.stroke = 0xFD;
        col.shadow = 0xF8;
    }
    if (!col.shadow) {
        uint8 nibble = (uint8)(col.stroke & 0x0F);
        uint8 dn = (nibble > 4) ? (uint8)(nibble - 4) : (uint8)1;
        col.shadow = (uint8)(0xF0 | dn);
    }

    auto setPixel = [&](int32 x, int32 y, uint8 c) {
        if (x < 0 || (size_t)x >= surfW) return;
        if (y < 0 || (size_t)y >= surfH) return;
        buf[(size_t)y * surfW + (size_t)x] = c;
    };

    // Two-pass paint with a thin bottom shadow.
    //
    // Pass 1 — shadow along the BOTTOM EDGE only (offset 0,+1), so the
    // shadow doesn't extend past the glyph's right side. A previous
    // attempt used a +1,+1 diagonal dilation which roughly doubled the
    // visible area of small punctuation (':' '+' '-') and drew them
    // chunkier than the surrounding A-Z. Bottom-only matches the way
    // the briefing-font sprites bevel their letterforms vertically
    // without changing the glyph's horizontal footprint.
    //
    // Pass 2 — stroke at 0,0, overwriting any shadow pixel where the
    // glyph itself paints (the row directly below a stroke pixel that
    // is also stroke).
    for (int pass = 0; pass < 2; ++pass) {
        const uint8 c = (pass == 0) ? col.shadow : col.stroke;
        const int32 oy = (pass == 0) ? 1 : 0;
        for (uint8 row = 0; row < pGlyph->mHeight; ++row) {
            const uint8 bits = pGlyph->mRows[row];
            if (bits == 0) continue;
            const int32 y = baseY + (int32)pGlyph->mYOffset + (int32)row + oy;
            for (uint8 col2 = 0; col2 < pGlyph->mWidth; ++col2) {
                if (col2 >= 8) break;
                if (!(bits & (uint8)(0x80u >> col2))) continue;
                setPixel(baseX + (int32)col2, y, c);
            }
        }
    }
}

namespace {

constexpr int SidebarLetterAdvance = 4;
constexpr int SidebarLetterHeight = 7;
constexpr int SidebarLetterWidth = 16;

uint8 SidebarMenuCharacter(char pCharacter) {
    const auto character = static_cast<uint8>(std::toupper(static_cast<unsigned char>(pCharacter)));
    return character == ' ' || (character >= 'A' && character <= 'Z') ? character : 0;
}

uint8 SidebarMenuColorBase(cFodder::eSidebarMenuColor pColor) {
    const auto index = static_cast<unsigned int>(pColor);
    return mSidebar_Font_ColorBases[index <= static_cast<unsigned int>(cFodder::eSidebarMenuColor::Inactive) ? index : 0];
}

}

int32 cFodder::Sidebar_Menu_MeasureWidth(const std::string& pText) {
    return static_cast<int32>(std::count_if(pText.begin(), pText.end(), SidebarMenuCharacter)) * SidebarLetterAdvance;
}

void cFodder::Sidebar_Menu_Print(const std::string& pText, size_t pX, size_t pY, eSidebarMenuColor pColor) {
    if (!mGraphics || !mSurface)
        return;

    uint8* surface = mSurface->GetSurfaceBuffer();
    if (!surface)
        return;

    const int width = static_cast<int>(mSurface->GetWidth());
    const int height = static_cast<int>(mSurface->GetHeight());
    const int startY = static_cast<int32>(pY) + 16;
    const uint8 colorBase = SidebarMenuColorBase(pColor);
    std::array<uint8, SIDEBAR_WIDTH * SidebarLetterHeight> glyph;
    int cursorX = static_cast<int32>(pX) + 16;

    for (char raw : pText) {
        const uint8 character = SidebarMenuCharacter(raw);
        if (!character)
            continue;

        if (character != ' ') {
            glyph.fill(0);
            mGraphics->DrawSidebarSpriteToBuffer(colorBase + character - 'A', glyph.data(), glyph.size());
            for (int row = 0; row < SidebarLetterHeight; ++row) {
                const int y = startY + row;
                if (y < 0 || y >= height)
                    continue;
                for (int column = 0; column < SidebarLetterWidth; ++column) {
                    const int x = cursorX + column;
                    const uint8 pixel = glyph[row * SIDEBAR_WIDTH + column];
                    if (pixel && x >= 0 && x < width)
                        surface[y * width + x] = pixel;
                }
            }
        }

        cursorX += SidebarLetterAdvance;
    }
}

void cFodder::String_Print_Small_Left(std::string pText, const size_t pX, const size_t pY) {
    std::transform(pText.begin(), pText.end(), pText.begin(), ::toupper);
    String_Print(eGFX_BRIEFING, mFont_Briefing_Width, 0, (int32)pX, (int32)pY, pText);
}

void cFodder::String_Print_Small_Right(std::string pText, const size_t pRightX, const size_t pY) {
    std::transform(pText.begin(), pText.end(), pText.begin(), ::toupper);

    const int32 w = String_MeasureWidth(mFont_Briefing_Width, pText);
    int32 x = (int32)pRightX - w;
    if (x < 0) x = 0;

    String_Print(eGFX_BRIEFING, mFont_Briefing_Width, 0, x, (int32)pY, pText);
}

void cFodder::String_Print_Small_CentreInBox(std::string pText, const size_t x1, const size_t x2, const size_t y) {
    std::transform(pText.begin(), pText.end(), pText.begin(), ::toupper);

    const int32 boxW = (int32)x2 - (int32)x1;
    if (boxW <= 0) return;

    const int32 textW = String_MeasureWidth(mFont_Briefing_Width, pText);
    int32 x = (int32)x1 + (boxW - textW) / 2;
    if (x < (int32)x1) x = (int32)x1;

    String_Print(eGFX_BRIEFING, mFont_Briefing_Width, 0, x, (int32)y, pText);
}

void cFodder::String_Print_Small_LeftInBox(std::string pText, const size_t x1, const size_t x2, const size_t y, const size_t padPx) {
    std::transform(pText.begin(), pText.end(), pText.begin(), ::toupper);

    int32 x = (int32)x1 + (int32)padPx;
    if (x < 0) x = 0;

    String_Print(eGFX_BRIEFING, mFont_Briefing_Width, 0, x, (int32)y, pText);
}

void cFodder::String_Print_Small_RightInBox(std::string pText, const size_t x1, const size_t x2, const size_t y, const size_t padPx) {
    std::transform(pText.begin(), pText.end(), pText.begin(), ::toupper);

    const int32 textW = String_MeasureWidth(mFont_Briefing_Width, pText);
    int32 x = (int32)x2 - (int32)padPx - textW;
    if (x < (int32)x1) x = (int32)x1;

    String_Print(eGFX_BRIEFING, mFont_Briefing_Width, 0, x, (int32)y, pText);
}

void cFodder::String_Print(eGFX_Types pSheet, const uint8* pWidths, int32 pFontSpriteID, size_t pX, size_t pY,
    const std::string& pText, cSurface* pTarget) {
    String_Print(pSheet, pWidths, pFontSpriteID, pX, pY, pText.c_str(), pTarget);
}

void cFodder::String_Print_Small_InBox(std::string pText, const size_t x1, const size_t x2, const size_t y) {
    std::transform(pText.begin(), pText.end(), pText.begin(), ::toupper);

    const int32 boxW = (int32)x2 - (int32)x1;
    if (boxW <= 0) return;

    const int32 textW = String_MeasureWidth(mFont_Briefing_Width, pText);
    int32 px = (int32)x1 + (boxW - textW) / 2;
    if (px < (int32)x1) px = (int32)x1;

    String_Print(eGFX_BRIEFING, mFont_Briefing_Width, 0, px, (int32)y, pText);
}

void cFodder::String_Print(eGFX_Types pSheet, const uint8* pWidths, int32 pFontSpriteID, size_t pX, size_t pY,
    const char* pText, cSurface* pTarget) {
    DrawText(pSheet, pWidths, pFontSpriteID, pX, pY, pText, pTarget);
}

void cFodder::String_PrintSidebar(const uint8* pWidths, int32 pFontSpriteID, size_t pX, size_t pY,
    const std::string& pText) {
    DrawText(eGFX_PSTUFF, pWidths, pFontSpriteID, pX, pY, pText.c_str(), nullptr);
}

void cFodder::DrawText(eGFX_Types pSheet, const uint8* pWidths, int32 pFontSpriteID, size_t pX, size_t pY,
    const char* pText, cSurface* pTarget) {
    const bool drawToSidebar = pSheet == eGFX_PSTUFF;
    const bool smallBriefingFont = pWidths == mFont_Briefing_Width;
    mGUI_Temp_Y = static_cast<int16>(pY);
    mGUI_Draw_LastHeight = 0;

    const bool largeBriefingFont = pWidths == mFont_Underlined_Width;
    if (pSheet == eGFX_BRIEFING && (smallBriefingFont || largeBriefingFont) &&
        (pTarget ? *pTarget : *mSurface).HasBriefingFontPalette()) {
        if (const auto* font = mGraphics->BriefingFont()) {
            const auto start = pX;
            for (; *pText; ++pText) {
                const auto ch = static_cast<uint8>(*pText);
                if (ch >= 0xFD)
                    break;
                const auto& glyph = BriefingGlyph(*font, largeBriefingFont, ch);
                const auto height = mGraphics->DrawBriefingGlyph(glyph, pX, pY, pTarget);
                mGUI_Draw_LastHeight = std::max<int16>(mGUI_Draw_LastHeight, height);
                pX += glyph.mAdvance;
            }
            if (largeBriefingFont && pFontSpriteID == 1 && pX > start) {
                ConsoleBriefingFont::Glyph line{{int(pX - start), 1,
                    std::vector<uint8>(pX - start, cSurface::BriefingFontLineColor)}, int(pX - start)};
                mGraphics->DrawBriefingGlyph(line, start, int(pY) - 2, pTarget);
                mGraphics->DrawBriefingGlyph(line, start, pY + std::max(16, mGUI_Draw_LastHeight + 1), pTarget);
            }
            return;
        }
    }

    for (; *pText; ++pText) {
        const auto character = static_cast<uint8>(*pText);
        if (character == 0xFD || character == 0xFE) {
            pX += pWidths[0];
            continue;
        }

        int frame = -1;
        if (character == ' ') {
            if (mString_GapCharID)
                frame = static_cast<uint8>(mString_GapCharID);
        } else if (character >= '0' && character <= '9') {
            frame = character - '0' + 0x1A;
        } else if (character >= 'A' && character <= 'Z') {
            frame = character - 'A';
        } else if (character > 'Z' && character < 0x80 &&
                   (!smallBriefingFont || (character >= 'a' && character <= 'z'))) {
            frame = static_cast<uint8>(character - 'a' + PLATFORM_BASED(0x39, 0x28));
        } else if (smallBriefingFont) {
            // The small briefing font ships a period. Other punctuation uses tiny glyphs.
            if (character == '.') {
                frame = 0x24;
            } else if (!drawToSidebar) {
                if (const auto* glyph = GetBriefingSpecialGlyph(character))
                    String_Print_DrawTinyGlyph(glyph, pX, pY, pTarget);
            }
        } else {
            const auto* entry = mGUI_Font_SpecialCharacters;
            while (*entry != 0xFF && *entry != character)
                ++entry;
            if (*entry == 0xFF)
                continue;
            frame = 0x24 + (entry - mGUI_Font_SpecialCharacters);
        }

        if (frame >= 0) {
            if (drawToSidebar)
                mGraphics->DrawSidebarSprite(pFontSpriteID + frame, pX, pY);
            else
                DrawGuiSprite(pSheet, pFontSpriteID, frame, pX, pY, pTarget);
        }
        pX += pWidths[character];
    }
}

void cFodder::String_CalculateWidth(int32 pPosX, const uint8* pWidths, const std::string& pString) {

    String_CalculateWidth(pPosX, pWidths, pString.c_str());
}

void cFodder::String_CalculateWidth(int32 pPosX, const uint8* pWidths, const char* pString) {
    int32 PositionX = String_MeasureWidth(pWidths, pString);
    pPosX -= PositionX;
    if (pPosX < 0) {
        pPosX = 0;
        PositionX = 318;
    }

    pPosX >>= 1;
    mGUI_Temp_X = pPosX;
    mGUI_Temp_Width = PositionX;
}
