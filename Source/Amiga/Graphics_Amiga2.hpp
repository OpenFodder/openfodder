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

const extern sSpriteSheet* mSpriteSheetTypes_InGame_Amiga_CF2[];

class cGraphics_Amiga2 : public cGraphics_Amiga {
    SpriteTable GameplaySpriteTable() const override;
    void LoadGameplaySpriteSheets(cResources& pResources, const MapGraphicsAssets& pAssets) override;
    sImage LoadSceneImage(cResources& pResources, const std::string& pBasename) override;
    sImage LoadRawSpriteSheet(cResources& pResources, const std::string& pFilename, uint16 pHeight);

public:
    using cGraphics_Amiga::cGraphics_Amiga;

    void		LoadUiSprites() override;
    void        LoadAndDrawImage(const std::string &pFilename, unsigned int pColors, size_t pBackColor) override;
    void		LoadServiceGraphics() override;

    void        LoadBriefingGraphics(const eTileTypes pTileset) override;

    void                Recruit_Draw_Hill() override;

};
