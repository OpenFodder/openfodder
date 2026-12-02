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

#include <cstdint>
#include <memory>

#include "Network/NetworkTypes.hpp"

struct duk_hthread;
class cRandomMap;
class cJitScripting;

class cScriptFileIO {
	std::fstream mStream;

public:
	cScriptFileIO(std::string pFilename, bool pRead = false);
	~cScriptFileIO();

	bool isOpen();
	void close();
	std::string readLine();
	void writeLine(std::string pStr);
};

class cScriptingEngine {
	duk_hthread *mContext;
    std::unique_ptr<cJitScripting> mJit;
    bool mScriptsLoaded = true;

protected:

	cCampaign* getCampaign();
	std::shared_ptr<cRandomMap> getMap();
	std::shared_ptr<cPhase> getPhase();
	std::shared_ptr<cMission> getMission();

	std::shared_ptr<cPhase> phaseCreate();
	std::shared_ptr<cMission> missionCreate();

	void guiPrintString(const std::string& pText, const size_t pX, const size_t pY, const bool pLarge, const bool pUnderline);

	void mapSave();


	bool scriptCall(const std::string& pFilename);
    std::string scriptRuntime() const;
    std::string scriptRuntimeLibrary() const;
	bool scriptRun(const std::string& pJS, const std::string& pFilename);
	bool scriptsLoadFolder(const std::string& pFolder);
	void spritesCreateObject();

	bool networkEnabled() const;
	int networkGameMode() const;
	uint32_t networkMapSeed() const;
	int networkPlayerCount() const;
	int networkTeamCount() const;
	int networkTeamSize() const;
	int networkKillLimit() const;
	int networkTimeLimitSeconds() const;
	bool networkFriendlyFire() const;
	int networkMapSize() const;
	int networkMapTerrain() const;
	int networkMapTerrainSub() const;
	int networkVehicleSet() const;
	int networkPickupDensity() const;
	int networkCoverDensity() const;
	bool randomMapOptionsEnabled() const;
	int mapTilesetGame(eTileTypes pTerrain, eTileSub pSub) const;
	std::string mapTilesetPack() const;
	uint32_t randomMapSeed() const;
	int randomMapSize() const;
	bool randomMapSizeExplicit() const;
	int randomMapTerrain() const;
	int randomMapTerrainSub() const;
	int randomMapVehicleSet() const;
	int randomMapPickupDensity() const;
	int randomMapCoverDensity() const;
	int randomMapProfile() const;
	std::string randomMapProfileName() const;

public:

	cScriptingEngine();
	~cScriptingEngine();

	void init();
	void debuggerEnable();
	duk_hthread *getContext() { return mContext; }

	bool Run(const std::string& pScript);
    bool IsLoaded() const { return mScriptsLoaded; }
    void Disable() { mScriptsLoaded = false; }
};
