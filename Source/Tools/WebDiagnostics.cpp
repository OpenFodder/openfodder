// Engine state and playback controls for the optional browser integration checks.
#if defined(__EMSCRIPTEN__) && defined(OPENFODDER_WEB_DIAGNOSTICS)
#include "stdafx.hpp"
#include <cstdio>

extern "C" EMSCRIPTEN_KEEPALIVE const char* openfodder_web_state() {
    static char state[768];
    if (!g_Fodder || !g_Fodder->mParams) return "{}";
    const auto& game = *g_Fodder;
    const auto redraw = game.GetRedrawStatus();
    const auto mousePosition = game.mMouseMotion.GetPosition();
    std::snprintf(state, sizeof(state),
        "{\"interrupt\":%u,\"engine\":%u,\"videoDone\":%d,\"videoTicked\":%d,"
        "\"inProgress\":%d,\"paused\":%d,\"exit\":%d,\"campaigns\":%u,"
        "\"mouseX\":%d,\"mouseY\":%d,\"inputX\":%d,\"inputY\":%d,"
        "\"eventX\":%d,\"eventY\":%d,\"buttons\":%d,\"sleepDelta\":%u,"
        "\"mission\":%u,\"phase\":%u,\"paletteAdjusting\":%d,"
        "\"menuPage\":%d,\"menuIndex\":%d,\"menuAction\":%d,"
        "\"menuData\":\"%s\",\"tileset\":%d,\"tileSub\":%d}",
        unsigned(game.mInterruptTick), unsigned(game.mMission_EngineTicks),
        int(redraw.mPending), int(redraw.mCompleted), int(game.mPhase_In_Progress),
        int(game.mPhase_Paused), int(game.mExit), unsigned(game.mCampaignChoices.size()),
        int(game.mMouseX), int(game.mMouseY), int(game.mInputMouseX), int(game.mInputMouseY),
        mousePosition.mX, mousePosition.mY,
        int(game.mMouseButtonStatus), unsigned(game.mParams->mSleepDelta),
        unsigned(game.mGame_Data.mMission_Number), unsigned(game.mGame_Data.mMission_Phase),
        int(game.mSurface && game.mSurface->isPaletteAdjusting()),
        int(game.mMainMenuPage), int(game.mGUI_Select_File_CurrentIndex), int(game.mGUI_SaveLoadAction),
        game.mVersionCurrent ? game.mVersionCurrent->mDataPath.c_str() : "",
        game.mMapLoaded ? int(game.mMapLoaded->getTileType()) : -1,
        game.mMapLoaded ? int(game.mMapLoaded->getTileSub()) : -1);
    return state;
}

extern "C" EMSCRIPTEN_KEEPALIVE int openfodder_web_play_audio(int kind) {
    if (!g_Fodder || !g_Fodder->mVersionCurrent || !g_Fodder->mVersionCurrent->isPCFormat()
        || !dynamic_cast<cSound_PC*>(g_Fodder->mSound.get())) return 0;
    switch (kind) {
    case 0: g_Fodder->mSound->Stop(); break;
    case 1: g_Fodder->mSound->Music_Play(eMusicCue::Title); break; // CANNON2.DAT (MOD)
    case 2: g_Fodder->mSound->Sound_Play(0, 0x10, 128, 0); break; // ALL16.VOC
    default: return 0;
    }
    return 1;
}
#endif
