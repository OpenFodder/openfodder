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
#include "Tools/RouteOracleReplay.hpp"
#include <thread>
#ifdef __EMSCRIPTEN__
#include <emscripten/eventloop.h>
#endif

#ifndef _OFED
#ifndef _OFBOT

#ifdef __EMSCRIPTEN__
int startGame(int argc, char *argv[]) {
#else
int start(int argc, char *argv[]) {
#endif
	g_Debugger = std::make_shared<cDebugger>();
	g_Window = std::make_shared<cWindow>();
	g_ResourceMan = std::make_shared<cResourceMan>();
#ifdef OPENFODDER_ENABLE_NETWORK
	g_Fodder = std::make_shared<cFodderMultiplayer>(g_Window);
#else
	g_Fodder = std::make_shared<cFodder>(g_Window);
#endif

	auto Params = std::make_shared<sFodderParameters>();

	if (!Params->Process(argc, argv))
		return 0;

	if (Params->mShowHelp)
		return 0;

	int result = 0;
	if (Params->mMapGeneratePng.size()) {
		g_Fodder->mParams = Params;
		result = g_Fodder->Map_RenderPng(
			Params->mMapGeneratePng,
			Params->mMapPngOutput,
			Params->mMapPngAddCoords,
			Params->mMapPngAddTileIds,
			Params->mMapPngScale) ? 0 : -1;
	}
	else if (Params->mMapRouteOracle.size()) {
		// MapGen v3 Phase 1 P1.5c: headless engine route/walkable oracle.
		// Mirrors the --map-generate-png dispatch — load nothing more than
		// the .map + tile collision tables and answer the query JSON.
		result = RouteOracleReplay::Run(
			Params->mMapRouteOracle,
			Params->mMapRouteOracleOutput) ? 0 : -1;
	}
	else {
		g_Fodder->Prepare(Params);
#ifndef EMSCRIPTEN
		std::thread myThread(&cFodder::Interrupt_Sim, g_Fodder);
#else
        // Asyncify pauses emscripten_set_main_loop during sleeps, so use an
        // independent timer for the native interrupt/redraw handshake.
        const int interruptTimer = emscripten_set_interval(
            [](void*) { g_Fodder->Interrupt_Sim_Tick(); }, 1.0, nullptr);
#endif

		if (g_Fodder->mStartParams->mUnitTesting) {
			cUnitTesting Testing;
			result = Testing.Start() ? 0 : -1;
		}
		else if (g_Fodder->mStartParams->mRandomSave) {
			sMapParams Params(g_Fodder->mRandom.get());
			result = g_Fodder->CreateRandom(Params) ? 0 : -1;
		}
		else	{
			g_Fodder->Start();
			g_Fodder->mGame_Data.mDemoRecorded.save();
		}

		{
			g_Fodder->StopInterrupts();
#ifndef EMSCRIPTEN
			myThread.join();
#else
            emscripten_clear_interval(interruptTimer);
#endif
		}
	}
	return result;
}

// Debug stuff
void quickServiceScreen() {
	g_Fodder->VersionSwitch(g_Fodder->mVersions->GetRetail(g_Fodder->mParams->mDefaultPlatform, g_Fodder->mParams->mDefaultGame));
	g_Fodder->mGame_Data.mCampaign.Clear();
	g_Fodder->mGame_Data.mCampaign.LoadCampaign(g_Fodder->mVersionCurrent->mName, g_Fodder->mVersionCurrent);

	g_Fodder->Game_Setup();
	g_Fodder->Map_Load();
	g_Fodder->Map_Load_Sprites();

	//g_Fodder->Phase_Prepare();
	g_Fodder->Phase_Soldiers_Count();
	g_Fodder->mGame_Data.Soldier_Sort();
	g_Fodder->Phase_Soldiers_Prepare(false);
	g_Fodder->Phase_Soldiers_AttachToSprites();
	g_Fodder->Service_Show();
}


#endif
#endif
