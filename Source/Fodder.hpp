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

#include "Sprites.hpp"
#include "SidebarBuffer.hpp"
#include "FrameHandoff.hpp"
#include "MouseMotion.hpp"
#include <atomic>
#include <optional>
#include "GameData.hpp"
#include "Network/NetworkTypes.hpp"
#include "RandomMapOptionsMenu.hpp"
#ifdef OPENFODDER_ENABLE_NETWORK
#include "Network/GGPOSession.hpp"
#endif

#define INVALID_SPRITE_PTR (sSprite*) -1

inline constexpr int16 SIDEBAR_WIDTH = SidebarBuffer::Width;

enum eWeaponSelected {
    eWeapon_None = 0,
    eWeapon_Grenade = 1,
    eWeapon_Rocket = 3,
};

// Held-key bits for direct (WASD / arrows) squad movement. WASD and the
// arrow keys are separate bits so releasing one of two keys held for the
// same direction does not cancel the other. The gamepad D-pad arrives as
// arrow keys, so it direct-moves too.
enum eDirectMoveKey {
    eDirectKey_W     = 1 << 0,
    eDirectKey_A     = 1 << 1,
    eDirectKey_S     = 1 << 2,
    eDirectKey_D     = 1 << 3,
    eDirectKey_Up    = 1 << 4,
    eDirectKey_Left  = 1 << 5,
    eDirectKey_Down  = 1 << 6,
    eDirectKey_Right = 1 << 7,
};

enum eSquad_Weapon_SplitMode {
    eSquad_Weapon_Split_All = 0,
    eSquad_Weapon_Split_Half = 1,
    eSquad_Weapon_Split_None = 2
};


struct sMapPosition {
    int16   mX;
    int16   mY;

    sMapPosition(const int16& pX = 0, const int16& pY = 0) { mX = pX; mY = pY; }

    bool operator==(const sMapPosition& pPos) {
        return mX == pPos.mX && mY == pPos.mY;
    }
};

union sMapTarget {
    int32 asInt;

    struct {
        int16   mX;
        int16   mY;
    };
};

struct sSavedGame {
    std::string mFileName;
    std::string	mName;
    uint64      mTimestamp = 0;
    uint16      mMissionNumber = 0;
    uint16      mMissionPhase = 0;
    uint16      mTroopsAvailable = 0;
    std::string mMissionName;
};

static const int16 GUI_SAVELOAD_DELETE = 7;
static const int16 GUI_SAVELOAD_SELECT_SAVE = 8;
static const int16 GUI_MENU_SHORTCUTS = 10;

struct sService_Draw {
    int16 mSpriteType;
    int16 mFrame;
    int16 mX;
    int16 mY;

    sService_Draw(int16 pSpriteType, int16 pFrame, int16 pX, int16 pY) {
        mSpriteType = pSpriteType;
        mFrame = pFrame; 
        mX = pX; 
        mY = pY; 
    }
};

extern const sSpriteSheet_pstuff mSpriteSheet_PStuff[209];
extern const int16 mDirectionVectorTable[256];
extern const int8 mMap_Distance_Calculations[1025];
extern const int16 mMap_DirectionsBetweenPoints[];

class cFodder {
public:
    std::string             mInput;

    bool					mOpenFodder_Intro_Done;
    bool                    mSoundDisabled;

    std::optional<cGraphics::ServiceScreen> mActiveServiceScreen;
    bool                    mVersionPlatformSwitchDisabled;
    bool                    mMainMenuActive = false;
    bool                    mConsoleFrontendActive = false;
    bool                    mSettingsOverlayActive = false;
    bool                    mSettingsPausePhase = false;
    uint8                   mSettingsShortcut = 0;
    uint8                   mSettingsOverlayKey = 0;

    const sGameVersion*     mVersionDefault;		// Version to switch back to when looking for data
    const sGameVersion*     mVersionCurrent;		// Version currently being used
    bool                    mVersionReturnAfterPhase;   // Return to default data after phase

	std::shared_ptr<sFodderParameters> mStartParams;
	std::shared_ptr<sFodderParameters> mParams;

    std::unique_ptr<cGraphics>  mGraphics;
    std::shared_ptr<cSound>     mSound;
    std::shared_ptr<cResources> mResources;
    std::shared_ptr<cWindow>    mWindow;
    std::shared_ptr<cVersions>  mVersions;

    sGameData				mGame_Data;
    sGameData               mGame_Data_Backup;

#ifdef OPENFODDER_ENABLE_NETWORK
    // -----------------------------------------------------------------------
    // GGPO cooperative multiplayer state
    // -----------------------------------------------------------------------
    std::unique_ptr<cGGPOSession>  mNetSession;

    // Synchronized inputs for the current frame (all active peers).
    // [P1 input-bus widening 2026-06-08: bus widened from NETWORK_MAX_PLAYERS=2
    //  to kMaxRollbackPlayers=4 in lockstep with Network_ApplyInputs /
    //  Network_AdvanceFrame / GGPOSession::SynchronizeInput. Inactive tail
    //  slots stay {0} via the memset in Fodder.cpp's Network_Reset path.]
    sNetworkInput           mNetInputs[kMaxRollbackPlayers];

    // Which player slot is local (0 = P1, 1 = P2, ...).
    int                     mNetLocalPlayerIndex;

    // Frame counter used for GGPO bookkeeping.
    int                     mNetFrameCount;

    // Player-2 cursor position in screen/map coordinates (for rendering).
    // [P1: legacy 2P aliases retained for binary-identical N=2 behaviour and
    //  to avoid touching Fodder.cpp init. The per-peer arrays below are the
    //  N-player path; at N=2 they stay in lock-step with these scalars.]
    volatile int16          mNet_P2_CursorX;
    volatile int16          mNet_P2_CursorY;

    // Remote player's cursor sprite index (for drawing the correct cursor overlay).
    int16                   mNet_RemoteCursorSprite;

    // [P1: N-player generalisation — per-peer remote cursor arrays.
    //  Was: single mNet_P2_CursorX/Y (assumed exactly one remote peer).
    //  Indexed by peer slot; the local peer's slot is unused.]
    volatile int16          mNet_RemoteCursorX[kMaxRollbackPlayers];
    volatile int16          mNet_RemoteCursorY[kMaxRollbackPlayers];
    int16                   mNet_RemoteCursorSpriteArr[kMaxRollbackPlayers];

    // Camera anchor — which player drives the deterministic (rollback) camera.
    // Defaults to 0 (eNetPlayer_1), matching legacy 2P behaviour. Stored in
    // GGPO save state so it stays consistent across rollback. UI to retarget
    // is a P4 polish item; for P1 it stays fixed at 0.
    // [P1: N-player generalisation — replaces hardcoded eNetPlayer_1 anchors.]
    uint8_t                 mNetCameraAnchorPlayer;

    // Accumulated key-flag state from SDL events, consumed each GGPO frame.
    uint8_t                 mNetKeyFlagsLocal;

    // Local-only multiplayer map overlay. This is render/input UI state and
    // must not be included in GGPO snapshots.
    bool                    mNetMapOverlayActive;
    bool                    mNetSidebarLeftWasDown;
    int16                   mNet_LocalCamSquad;

    // Local SDL cursor in WORLD space — updated only from Mouse_Cursor_Handle
    // (real SDL input), never from GGPO sync.  Used by Network_GatherLocalInput
    // so the unfocused window doesn't feed back GGPO-derived positions.
    int16                   mNet_LocalCursorWorldX;
    int16                   mNet_LocalCursorWorldY;

    // World-space cursor for each player, derived from synchronized inputs
    // before Mission_Sprites_Handle() so sprite AI is camera-independent.
    // [P1: widened from NETWORK_MAX_PLAYERS=2 to kMaxRollbackPlayers=4.]
    int16                   mNetSquadCursorX[kMaxRollbackPlayers];
    int16                   mNetSquadCursorY[kMaxRollbackPlayers];

    // Per-player button/mouse toggle state — each player needs independent
    // tracking so held buttons don't re-trigger and state doesn't bleed.
    // [P1: widened to kMaxRollbackPlayers.]
    int16                   mNet_ButtonLeftToggle[kMaxRollbackPlayers];
    int16                   mNet_ButtonRightToggle[kMaxRollbackPlayers];
    bool                    mNet_ButtonLRToggle[kMaxRollbackPlayers];
    bool                    mNet_ButtonLRToggle2[kMaxRollbackPlayers];

    // Per-global-squad walk target memory — prevents Squad_Walk_Target_Set from
    // injecting one player's last click as a waypoint for the other squad.
    int16                   mNet_WalkTargetX[NETWORK_MAX_SQUADS];
    int16                   mNet_WalkTargetY[NETWORK_MAX_SQUADS];

    // Per-player camera pan target — prevents another player's click from moving
    // the deterministic camera (which must follow the camera anchor only).
    // [P1: widened to kMaxRollbackPlayers.]
    int16                   mNet_CameraPanTargetX[kMaxRollbackPlayers];
    int16                   mNet_CameraPanTargetY[kMaxRollbackPlayers];

    // Deterministic squad ownership.  Sprite::field_32 remains the squad id;
    // this table says which network player owns that squad.  Today it is
    // initialised to the existing fixed mapping, but it lets PvP split squads
    // grow without treating "squad id" as "player id".
    int8                    mNetSquadOwner[NETWORK_MAX_SQUADS];
    int8                    mNetSelectedSquad[kMaxRollbackPlayers];

    // Deterministic camera backup — saved after GGPO state-save so we can
    // override the camera for the local viewport and restore it before the
    // next simulation step.
    sNetCameraState         mNet_DetCam;

    // Local viewport camera — persists across frames so scrolling is smooth.
    // This is render-only; the simulation always restores mNet_DetCam before
    // advancing a deterministic GGPO frame.
    sNetCameraState         mNet_LocalCam;
    bool                    mNet_LocalCamInitialised;

    void                    Network_CameraSave(sNetCameraState& out);
    void                    Network_CameraRestore(const sNetCameraState& in);

    // Diagnostic sync log — opened by Fodder_Network.cpp, used by Sprite_Core.cpp
    FILE*                   mNetSyncLogFile = nullptr;
#endif // OPENFODDER_ENABLE_NETWORK

	cPseudorand				mRandom;
	uint32					mRandomCallCount;
    sSprite                 mSprite_Spare;
    std::vector<sSprite>    mSprites;


    void                    (cFodder::*mSprite_Function[118])(sSprite* pSprite);
	std::string				mSprite_Names[118];

    std::stringstream       mWindowTitle;


    std::unique_ptr<cSurface> mSurfaceMapOverview;
    cSurface*       mSurface;
    cSurface*       mSurface2;
    cSurface*       mSurfaceRecruit;
    cSurface*       mSurfaceFinal;
    int32           mSurfaceMapTop, mSurfaceMapLeft;

    std::mutex      mSurfaceMtx;
    std::mutex      mSpriteMtx;

    uint8           mKeyCode;

    // Direct-move (WASD / arrows) prototype state. mDirectMoveSuppressed is
    // set when a left click issues a classic move order while move keys are
    // held; direct movement resumes once all move keys are released.
    // Held masks per input source (0 keyboard, 1 gamepad): the D-pad
    // arrives as the same arrow scancodes the keyboard sends, so a shared
    // mask would let releasing either device stop the other.
    uint8           mDirectMoveKeysHeld[2] = {0, 0};
    bool            mDirectMoveActive = false;
    bool            mDirectMoveSuppressed = false;
    int8            mDirectMoveDirX = 0;
    int8            mDirectMoveDirY = 0;
    int16           mDirectMoveReissueTicks = 0;
    bool            mDirectMoveInVehicle = false;
    int8            mDirectMoveSquad = -1;
    sSprite*        mDirectMoveLeader = 0;
    bool            mDirectInteractQueued = false;
    bool            mDirectInteractHeld = false;
    bool            mDirectMoveStopQueued = false;

    tSharedBuffer   mMap;
	std::shared_ptr<cMapData> mMapLoaded;


    bool            mInput_Enabled;

    uint16          mPhase_InterruptTicks;

    int16           mInterruptTick;

    std::function<void()> mInterruptCallback;

    std::atomic<bool> mExit{false};

    int16           mButtonPressLeft, mButtonPressRight;

    bool            mVehicle_Input_Disabled;


    int16           mMouse_Button_Left_Toggle;
    int16           mMouse_Button_Right_Toggle;
    bool            mMouse_Button_LeftRight_Toggle;
    bool            mMouse_Button_LeftRight_Toggle2;

    int16           mMouse_Exit_Loop;
    MouseMotion     mMouseMotion;
    uint32          mMouse_EventLastButtonsPressed;
    uint32          mGamepadMouseButtons = 0;
    cPosition       mMouse_EventLastWheel;
    bool            mMouse_Locked;
    uint64          mMouse_LeftWindow;
    bool            mWindow_Focus;
    bool            mWindow_MouseInside;

    bool            mSquad_Member_Fire_CoolDown_Override;


    int32           dword_39F36;

    int16           mMapTile_DrawX;
    int16           mMapTile_DrawY;
    int16           mMapTile_MoveDirectionX;
    int16           mMapTile_MoveDirectionY;
    int16           mMapTile_MoveDirectionX_Previous;
    int16           mMapTile_MoveDirectionY_Previous;
    int32           mMapTile_SpeedX;
    int32           mMapTile_SpeedY;
    int16           mMapTile_SpeedX_Previous;
    int16           mMapTile_SpeedY_Previous;

    int32           mMapTile_TargetX;
    int32           mMapTile_TargetY;

    bool            mMapTile_Music_Play;
    
    int16           mMusicTrack_unk;
    int16           mMusic_CurrentTrack;
    int16           mMusic_TargetVolume;
    int16           mMusic_SlowVolumeDecrease;
    
    int16           word_82176;

    int16           mCamera_Panning_ToTarget;
    int32           mCamera_AccelerationX;
    int32           mCamera_AccelerationY;
    int16           mCamera_MoveDirectionX;
    int16           mCamera_MoveDirectionY;
    int16           mCamera_MovePauseX;
    int16           mCamera_MovePauseY;
    int16           mCamera_PanTargetX;
    int16           mCamera_PanTargetY;
    int16           mCamera_Scroll_Speed;
    bool            mCamera_Speed_Reset_X;
    bool            mCamera_Speed_Reset_Y;
    int32           mCamera_Speed_X;
    int32           mCamera_Speed_Y;
    int16           mCamera_StartPosition_X;
    int16           mCamera_StartPosition_Y;
    int16           mCamera_SquadLeaderX;
    int16           mCamera_SquadLeaderY;
    int32           mCamera_TileSpeed_Overflow;
    int16           mCamera_TileX;
    int16           mCamera_TileY;
    int32           mCamera_TileSpeedX;
    int32           mCamera_TileSpeedY;

    int16           mKeyCodeAscii;

    sSprite*        mSquad_Leader;
    int16           mSquad_Selected;
    int16           mSquad_JoiningTo;

    int16           mSprite_Frame_1;
    int16           mSprite_Frame_Modifier_Update_Countdown;
    int16           mSprite_Frame_2;
    int16           mSprite_Frame3_ChangeCount;
    int16           mSprite_Frame_3;

    bool            mTroop_Weapon_Grenade_Disabled;
    bool            mTroop_Weapon_Bullet_Disabled;
    bool            mTroop_Weapon_Rocket_Disabled;

    uint16          mSidebar_SmallMode;
    int32           dword_3A030;

    int8            mSquads_TroopCount[NETWORK_MAX_SQUADS];
    uint16          mSidebar_Name_CenterX;

    std::vector<sSprite*> mSprite_DrawList_First;
    std::vector<sSprite*> mSprite_DrawList_Second;
    std::vector<sSprite*> mSprite_DrawList_Third;
    std::vector<sSprite*> mSprite_DrawList_Final;

    std::vector<int16> mMap_PathToDest;

   
    int32           mStoredSpriteX;
    int32          mStoredSpriteY;
    int16           mTmp_FrameNumber;

    int16           mSidebar_Draw_Y;
    int16           word_3A3BF;

    int16           mDirectionMod;

    sMapPosition    mCheckPattern_Position;

    bool            mPhase_Aborted2;
    bool            mPhase_Aborted;
    bool            mPhase_EscapeKeyAbort;

    bool            mPhase_Complete;
    int16           mPhase_Completed_Timer;
    volatile bool   mPhase_In_Progress = false;
    bool            mPhase_Paused;
    bool            mPhase_TryAgain;
    bool            mPhase_TryingAgain;

	bool            mPhase_Finished;
	volatile int16  mPhase_ShowMapOverview;

    int16           mEnemy_BuildingCount;
    int16           mSquad_SwitchWeapon;
    int16           word_3A9B8;
    int16           mSquad_Walk_Target_Indexes[NETWORK_MAX_SQUADS];  // values here, seem to be a byte count originally.. now its an index
    int16           mSquad_Walk_Target_Steps[NETWORK_MAX_SQUADS];
    int16           mSprite_Bumped_Into_SquadMember;
    int16           mSprite_Player_CheckWeapon;

    int8            mSprite_Projectile_Counters[4];
    int8            mSprite_Missile_Projectile_Counters[4];

    int32           mCamera_Speed_Max;

    int16           mSprites_Found_Count;

    int16           mSquad_Grenades[NETWORK_MAX_SQUADS];
    int16           mSquad_Rockets[NETWORK_MAX_SQUADS];

    int16           mGUI_Squad_Icon[NETWORK_MAX_SQUADS];

	size_t           mTroops_Enemy_Count;
    int16           mHostage_Count;
    sSprite*        mHostage_Rescue_Tent;

    bool            mCamera_Start_Adjust;
    int16           word_3AA1D;             // 2 = Use mSprite_Frame_3
    int16           mCamera_Reached_Target;
    int16           mSidebar_Font_ColorBase;
    int16           mSprite_FaceWeaponTarget;
    int16           word_3AA45;
    int16           mSquad_Select_Timer;
    int16           mSprite_Find_Distance;

    int16           mSprite_Reached_Target;
    int16           mStoredSpriteFrame;
    int16           word_3ABB1;
    int16           mSquad_Member_Fire_CoolDown;
    size_t          mTroop_Rotate_Next;
    int16           mPhase_MapIs17x12;
    sWeaponData     mSprite_Weapon_Data;
    int16           mSprite_Bullet_Time_Modifier;
    int16           mSprite_Bullet_Fire_Speed_Modifier;
    int16           mSquad_Member_Clicked_TroopInSameSquad;
    sMission_Troop* mSquad_Member_Clicked_TroopPtr;

    int16           mString_GapCharID;      // Replace spaces in strings with this id

    int16           mGUI_Loop_Squad_Current;
    int16           mGUI_Loop_Draw_Y;
    int16           word_3AC2D[3];
    int16           mGUI_Squad_NextDraw_Y;
    int16           mGUI_Sidebar_Setup;
    int8            mGUI_RefreshSquadGrenades[NETWORK_MAX_SQUADS];
    int8            mGUI_RefreshSquadRockets[NETWORK_MAX_SQUADS];
    int16           mSquad_CurrentWeapon[NETWORK_MAX_SQUADS];

    int16           mGUI_Loop_Is_CurrentSquad;
    int16           word_3AC4B;
    int16           word_3AC4D;
    int16           word_3AC51;
    sGUI_Element    mGUI_Elements[42];
    sGUI_Element*   mGUI_NextFreeElement;
    int16           mGUI_TroopName_DrawOffset;

    int16           mMap_Destroy_Tile_LastTile;
    int16           mMap_Destroy_Tile_X;
    int16           mMap_Destroy_Tile_Y;
    int16           mMap_Destroy_Tiles_Countdown;
    std::vector<sMapPosition> mMap_Destroy_Tiles;

    int16           mSprite_SpareUsed;
    int16           mSprite_SpareUsed2;
    int16           mSquad_WalkTargetX;
    int16           mSquad_WalkTargetY;
    int16           mSprite_Bullet_Destroy;
    int16           mSprite_Helicopter_DestroyLight;
    int16           mSprite_DistanceTo_Squad0;
    int16           mSprite_Tank_SpriteX;
    int16           mSprite_Tank_SpriteY;
    int16           mSprite_Tank_Squad0_X;
    int16           mSprite_Tank_DistanceTo_Squad0;
    int16           mSprite_Missile_LaunchDistance_X;
    int16           mSprite_Missile_LaunchDistance_Y;
    int16           mSprite_Bullet_Deviate_Counter;
    int32           dword_3B1CB;
			
    int16           mMission_EngineTicks = 0;
    bool            mRecruit_Mission_Restarting;
    sSprite*        mMission_Troops_SpritePtrs[9];

    int16           mMission_Final_TimeToDie_Ticker;
    int16           mMission_Final_TimeRemain;
    int16           mMission_Final_TimeToAbort;
    int16           mMission_Save_Blocked[0x18];

    sSprite*        mSquad_CurrentVehicles[NETWORK_MAX_SQUADS];
    sSprite*        mSquad_CurrentVehicle;

    std::vector<sTileTrack> mMapTileTracks;

    bool           mSprite_HumanVehicles_Found;
    std::vector<sSprite*>        mSprites_HumanVehicles;
    int16           dword_3B24B;

    int16           word_3B25B;
    int16           word_3B25D;
    int16           mGUI_SaveLoadAction;
    int16           word_3B2CF;
    int16           word_3B2D1[6];
    int16           mSprite_Find_Types[5];
    int16           word_3B2ED;
    int16           mSpawnSpriteType;
    int16           word_3B2F1;
    int16           word_3B2F3;
    int16           mSprite_Field10_Saved;
    int16           word_3B2F7;

    int16           mGUI_Temp_X;
    int16           mGUI_Temp_Width;

    int16           mGUI_Temp_Y;
    int16           mGUI_Draw_LastHeight;

    void            (cFodder::*mGUI_Select_File_String_Input_Callback)(int16 pPosY);

    int16			mGUI_Select_File_ShownItems;
    int16           mGUI_Select_File_CurrentIndex;
    int16           mGUI_Select_File_Count;
    int16           mGUI_Select_File_SelectedFileIndex;

    int16           mIntro_PlayTextDuration;
    int16           mSoundEffectToPlay_Set;
    int16           mSoundEffectToPlay;

    int16           mSound_Priority[4];
    int16           mSound_Timer[6];

    int16           mSquad_EnteredVehicleTimer[NETWORK_MAX_SQUADS];
    sSprite*        mSprite_OpenCloseDoor_Ptr;
    int16           mSprite_Civilian_GotHome;
    bool            mSwitchesActivated;
    int16           mSprite_Civilian_Tmp_X;
    int16           mSprite_Civilian_Tmp_Y;
    int16           word_3B481;
    int16           word_3B483;
    int16           mHelicopterCallPadCount;
    int16           mHelicopterCallPadPressedCount;
    sSprite*        mSprite_TroopsAlive[16];
    int16           mHelicopterCall_X;
    int16           mHelicopterCall_Y;
    sSprite*        mTroop_InRange_Callpad;

    int16           mGUI_Sidebar_MapButton_Prepared;

    int16           mTurretFires_HomingMissile;
    int16           word_3B4ED[2];

    int16           mImage_Aborted;
    int16           mBriefing_Aborted;

    int32           mMapTile_Ptr;				// Tile in the top left corner of the screen (under the sidebar)
    int16           mMapTile_ColumnOffset;
    int16           mMapTile_RowOffset;
    int16           mMapTile_MovedHorizontal;
    int16           mMapTile_MovedVertical;

    SidebarBuffer   mSidebar;

    int16               mRecruit_Button_Load_Pressed;
    int16               mRecruit_Button_Save_Pressed;
    int16               mRecruit_Hill_Positions_Use[0x0F];

    std::vector<sRecruitRendered> mRecruit_Rendereds;
    std::vector<sRecruitRendered>::iterator mRecruit_RenderedNext;

    bool                mRecruit_Screen_Active;
    int16               mRecruit_Sidebar_Draw_Y_Start;
    int16               mRecruit_Truck_Animation_Play;
    int16               mRecruit_Truck_Troops_ToEnter_Count;
    int16               mRecruit_Truck_Frame;
    int16               mRecruit_Truck_FrameAnimBufferPtr;
    uint16              mRecruit_Truck_FramesPlay[100]; // This probably doesn't need to be this big
    int16               mRecruit_Truck_Reached;
    int16               mRecruit_Render_Name_SmallGap;

    volatile int16           mMouseX;
    volatile int16           mMouseY;
    int16           mMouseX_Offset;
    int16           mMouseY_Offset;

    int32           mCameraX;
    int32           mCameraY;

    volatile int16  mMouseCursor_Enabled;

    int16           mMouseSpriteNew;
    int16           mMouseSetToCursor;
    int16           mMouseDisabled;

    int16           mPaletteLevel;

    uint16          mSquad_Grenade_SplitMode;
    uint16          mSquad_Rocket_SplitMode;
    uint16          mSidebar_Name_TruncateAt;

    sSprite*        mSquad_0_Sprites[9];
    sSprite*        mSquad_1_Sprites[9];
    sSprite*        mSquad_2_Sprites[9];
    sSprite*        mSquad_3_Sprites[9];
    sSprite*        mSquad_4_Sprites[9];
    sSprite*        mSquad_5_Sprites[9];

    sSprite**       mSquads[NETWORK_MAX_SQUADS];
    int16           mSprite_Frame1_Modifier;
    int16           mSprite_Frame2_Modifier;
    int16           mSprite_Frame_3_Modifier;
    int16           mGUI_Mouse_Modifier_X;
    int16           mGUI_Mouse_Modifier_Y;

    uint16          word_3BED5[NETWORK_MAX_SQUADS];

    sMapTarget      mSquad_WalkTargets[10][30];
    int8            mSquad_Join_TargetSquad[NETWORK_MAX_SQUADS];
    sSprite*        mSquad_Join_TargetSprite[NETWORK_MAX_SQUADS];

    bool            mIntroDone;

    int16           mTile_Hit[512];
    int8	        mTile_BHit[512][8];
    int16           mTile_Destroy_Swap[MapTileRuleCount];

    int16           mMapTile_Column_CurrentScreen;
    int16           mMapTile_Row_CurrentScreen;

    sGUI_Element    mSidebar_OverlayButtons[2];

    int16           mDebug_PhaseSkip;
    int16           mKeyControlPressed;

    int16           mMouseSpriteCurrent;


    bool            mBriefing_Screen_Active;
    bool            mBriefing_Ready = false;
    int32           mBriefingHelicopter_ScreenX;
    int32           mBriefingHelicopter_ScreenY;
    int16           mBriefingHelicopter_DirectionIndex;
    float           mBriefingHelicopter_DirectionIndexF;
    float           mBriefingHelicopter_Speed;

    float           mHelicopterPosX;
    float           mHelicopterPosY;
    int16           mBriefingHelicopter_TargetDirection;
    float           mBriefingHelicopter_TargetSpeed;        // 50Hz Ticks
    float           mBriefingHelicopter_NextUpdateCountdown;
    int16           mHelicopterOffsetIndex;
    uint16          mBriefingHelicopter_FrameCounter;
    int16           mBriefingHelicopter_Moving;
    int16           mBriefingHelicopter_NotDone;

    double          mBriefingHelicopter_TransitionCounterSeconds = 0;
    float           mBriefingHelicopter_TimeScale = 1.0f;

    int16           mMouseButtonStatus;
    int16           mInputMouseX;
    int16           mInputMouseY;

    std::vector<sService_Draw> mService_Draw_List;

    int16           byte_44AC0;
    int16           mInput_LastKey;

    int16           mDemo_ExitMenu;
    int16           mCustom_ExitMenu;

    eCustomMode     mCustom_Mode;
    bool            mCustomRandomMap = false;
    const sGameVersion* RandomMapVersion() const;

    int64           mTicks;
    int64           mTicksDiff;
    std::vector<std::string>	mCampaignList;

    void(cFodder::*mGUI_Handle_Button_SelectSquad_Array[3])(void);

public:

    bool            Demo_Amiga_ShowMenu();

    void            Custom_ShowMapSelection();
    void            Campaign_Selection();

    void            MainMenu_PrepareScenery();

    void            MainMenu_Setup(const sGameVersion* pVersion = nullptr);

    enum class eMainMenuPage { Home, Campaigns, Help, Keys };
    eMainMenuPage   mMainMenuPage = eMainMenuPage::Home;
    enum class MapMode { None, Single, Random };
    struct CampaignChoice {
        std::string mName;
        const sGameVersion* mVersion = nullptr;
        MapMode mMapMode = MapMode::None;

        bool empty() const { return mName.empty() && mMapMode == MapMode::None; }
    };
    std::vector<CampaignChoice> mCampaignChoices;
    CampaignChoice mMainMenuSelection;
    CampaignChoice MainMenu_Run();
    void            MainMenu_Draw();
    void            MainMenu_CreateBackground();
    void            MainMenu_Button(const std::string& pText, int16 pX, int16 pY,
                                   int16 pWidth, int16 pAction, int16 pArg = -1);
    void            MainMenu_OnAction(int16 pAction, int16 pArg);
    void            MainMenu_Cycle();
    void            MainMenu_Loop();

    void            Image_FadeIn(bool pRefreshPalette = true);
    void            Image_FadeOut();

	bool			Engine_Loop();

    virtual int16   Mission_Loop();
	virtual int16	Phase_Cycle();
    virtual int16   Phase_Loop();
	void			Phase_Prepare();
    virtual void    Phase_Prepare_Network() {}  // overridden by cFodderMultiplayer
    void            Phase_Paused();

    void            Interrupt_Sim();
#ifdef EMSCRIPTEN
    void            Interrupt_Sim_Tick();
#endif
    void            StopInterrupts();
    FrameHandoff::Status GetRedrawStatus() const { return mFrameHandoff.GetStatus(); }

protected:
    FrameHandoff::RequestId RequestRedraw();
    bool WaitForRedraw(FrameHandoff::RequestId pRequest);

private:
    FrameHandoff mFrameHandoff;
    void Interrupt_Redraw();
    void RedrawFrame();

public:

    void            Phase_Loop_Interrupt();
    void            Camera_Handle();
    void            Camera_PanTarget_AdjustToward_SquadLeader();

    void            GameData_Reset();
    void            GameData_Backup();
    void            GameData_Restore();

    void            Phase_EngineReset();
    void            Phase_SquadPrepare();
    void            Squad_Set_Squad_Leader();

    void            Sprite_Clear_All();

    // Campaign
    bool            Campaign_Load(std::string pName);

    // Map Functions
    void            Map_Create(sMapParams pParams);
    void            Map_Load();
    bool            Map_RenderPng(const std::string& pMapPath, const std::string& pOutputPath, bool pAddCoords, bool pAddTileIds, size_t pScale);
    void            Map_Load_Sprites();
    void			Map_Count_Sprites();
    void            Map_Load_Resources(bool pKeepTileRules = false);
    void            Map_Collect_TileTracks();

    void            Music_Check_MapTile_TrackChange();
    void            Music_Fade_SwitchTrack();

    void			Map_Add_Structure(const sStructure& pStructure, int16 pTileX, int16 pTileY);

    int16			Tile_FindType(const eTerrainFeature pType);
    std::vector<int16> Tile_FindType(const eTerrainFeature pType, const eTerrainFeature pType2);

    void		    Music_Play(eMusicCue pCue, int16 pSong = -1, int16 pTileset = 0);
    void            Music_Play_Tileset(int16_t pSong = -1);
    void            Music_setup_track_unk(int16_t d0, int16_t d1);
    void            Music_Increase_Channel_Volume();
    bool            Music_Decrease_Channel_Volume();
    void            Music_SetFullVolume();

    // Mission Functions
    void            Phase_Soldiers_Count();
    void            Phase_Soldiers_Prepare(const bool pPrebriefing);
    void            Mission_Troop_Prepare_Next_Recruits();
    void            Phase_Soldiers_AttachToSprites();
    void            Mission_Troops_Clear_Selected();

    void            Camera_UpdateSpeedFromPanTarget();
    int16           Direction_Between_Points_LUT(int16& pX1, int16& pY1, int16 pX2, int16 pY2);

    void            Camera_Speed_Calculate();
    void            Camera_Prepare();
    void            Camera_SetTargetToStartPosition();
    void            Camera_Pan_To_Target();
    void            Camera_Pan_ComputeSpeed();
    void            Camera_Update_Mouse_Position_For_Pan();

    void            MapTile_UpdateFromCamera();
    void            Camera_Reset();
    void            Camera_TileSpeedX_Set();
    void            Camera_TileSpeedY_Set();
    void            Camera_Speed_MaxSet();
    void            Camera_Speed_Reset();
    void            Camera_Acceleration_Set();

    void            Sprite_Sort_DrawList();
    void            Sprite_Bullet_SetData();

    void            Mission_Final_Timer();

    void            Phase_Goals_Check();
    void            Phase_Goals_Set();
    void            Phase_Progress_Check();

    void            Phase_Map_Overview_Show();

    void            Mission_Set_Final_TimeRemaining();
    void            Mission_Sprites_Handle();

    void            Phase_GameOver();
    void            Draw_Phase_Paused();
    void            DrawDimmedMessageOverlay(const std::string& pText, int pTextAreaWidth);

    virtual void    Phase_Show_Complete();
    void            Phase_Show_TryAgain();
    void            Phase_TextSprite_Prepare(sSprite* pData2C);
    void            Phase_TextSprite_Create_Mission(sSprite* pData2C);
    void            Phase_TextSprite_Create_Phase(sSprite* pData2C);
    void            Phase_TextSprite_Create_Complete(sSprite* pData2C);
    void            Phase_TextSprite_Create_Try(sSprite* pData2C);
    void            Phase_TextSprite_Create_Again(sSprite* pData2C);
    void            Phase_TextSprite_Create_GameOver(sSprite* pData2C);

    void            Squad_Member_PhaseCount();
    void            Squad_Set_CurrentVehicle();
    void            Squad_EnteredVehicle_TimerTick();

    void            Map_Overview_Prepare();

    void            Sprite_Find_HumanVehicles();
    void            Sprite_Count_HelicopterCallPads();

    void            Sprite_HelicopterCallPad_Check();

    int16           Sprite_Create_RandomExplosion();

    void            DrawGuiSprite(eGFX_Types pSheet, int32 pSpriteType, int32 pFrame, size_t pPositionX, size_t pPositionY, cSurface* pTarget = nullptr);
    void            DrawGuiImageRegion(eGFX_Types pSheet, int16 pSpriteType, int16 pFrame, const size_t pPosX, const size_t pPosY);
    void            Sprite_Draw_Frame(sSprite* pDi, int16 pSpriteType, int16 pFrame, cSurface *pDestination = 0);

    void            DrawWorld();
    void            Sprites_Draw(cSurface* pSurface = 0);
    void            Sprite_Map_Sound_Play(int16& pData0);

    void            Sound_Tick();
    void            Sound_Play(sSprite* pSprite, int16 pSoundEffect, int16 pData8);

    // 14EAC
    void			Briefing_Intro_Helicopter_Draw_OpenFodder();
    void            Briefing_Intro_Helicopter_Start();
	void            Briefing_Intro_Helicopter_Draw_Mission_Name();

    bool            Briefing_Helicopter_Check();

    void            CopyProtection();
    void            CopyProtection_EncodeInput();

    /* Recruitment */
    int16           Recruit_Show();
    void            Recruit_Prepare(bool pPreserveProgress = false);
    enum class RecruitResult { Continue, Aborted, Options };
    RecruitResult   Recruit_Loop(bool pResume);
    void            Recruit_Draw_String(int32 pParam0, size_t pParam8, size_t pParamC, const std::string& pString);
    void            Recruit_Truck_Anim_Prepare();
    void            Recruit_Truck_Anim_CopyFrames(uint16** pDi, const int16* pSource);
    void            Recruit_Render_Sidebar();
    void            Recruit_Render_Squad_Names();
    void            Recruit_Render_Squad_RankKills();
    void            Recruit_Render_Number(int16 pNumber, int16 pData10);
    void            Recruit_Render_HeroList();
    void            Recruit_Render_Names_UnusedSlots();
    void            Recruit_Sidebar_Render_SquadName();
    void            Recruit_Update_Actors();
    void            Recruit_Truck_AdvanceQueue();
    void            Recruit_Update_Soldiers();
    void            Recruit_Draw_Soldiers();

    void            Recruit_Prepare_Anims();
    void            Recruit_Frame_Check();
    void            Recruit_Position_Troops();
    void            Recruit_Update_Truck();
    void            Recruit_Copy_Sprites();
    void            Recruit_Draw_Graves();
    void            Recruit_Draw_Grave(int16 pSpriteType, const size_t pPosX, const size_t pPosY);
    bool            Recruit_Check_Buttons_SaveLoad();
    void            GUI_Render_Text_Centred(const char* pText, const size_t pPosY);
    /* End Recruitment */

    /* Promotion / Heroes */
    void            Service_Show();
    void            Service_Roll_Loop(cGraphics::ServiceScreen pScreen, bool& pDesktopArtLoaded);
    size_t          Service_Draw_Troop_And_Rank(int16 pRecruitID, int16 pRank, int pY);
    void            Service_Draw_String(const std::string& pText, const bool pLarge, const size_t pY);
    void            Service_Draw_List(eGFX_Types pSheet, int pScroll = 0);
    void            Service_ScrollUp_DrawList();
    void            Service_Draw_String(const std::string& pText, const uint8* pData28, int16 pData0, int16 pData8, int16 pDataC);
    void            Service_Mission_Text_Prepare(int pY);

    /* End Promotion / Heroes */

    int16           Squad_Join(sSprite* pSprite);

	void            Briefing_Update_Helicopter();
    
    std::string     Briefing_Get_Mission_Title();
    std::string     Briefing_Get_Phase_Name();

	void            Briefing_Draw_Mission_Title(int16 pDrawAtY);

    void            Briefing_Draw_Phase();
    void            Briefing_Draw_With();
    void            Briefing_DrawBox(int16 pX, int16 pY, int16 pWidth, int16 pHeight, uint8 pColor);
    void            Briefing_Draw_Horizontal_Line(int16 pX, int16 pWidth, int16 pY, uint8 pColor);
    void            Briefing_Draw_Vertical_Line(int16 pX, int16 pHeight, int16 pY, uint8 pColor);

    void            Briefing_Draw_Pixel(int16 pX, int16 pY, uint8 pColor);

	int16			Briefing_Show();
	void            Briefing_Show_PreReady();
    void            Briefing_FadeIn_Objectives(bool pRefreshPalette);
    void            Briefing_KeyPressed(uint8 pKeyCode);
	void            Briefing_Show_Ready();

    void			Briefing_Intro_Helicopter_Play(const bool pShowHelicopter = false, eTileTypes pTileset = eTileTypes_Jungle);
    void            Briefing_Draw_Objectives(bool pReady);
    void            Briefing_Set_Objectives_Scene_Size();
    void            Briefing_Play_Mission_Intro();
    void            Intro_Print_String(const sIntroString* pString);

    void            Sprite_Frame_Modifier_Update();

    void            Sprite_Table_Setup();

    void            Sprite_Handle_Loop();
    void            Sprite_Handle_Null(sSprite* pSprite);

    void            Sprite_Handle_Player(sSprite* pSprite);               // 0
    void            Sprite_Handle_Grenade(sSprite* pSprite);              // 2
    void            Sprite_Projectile_Counters_Decrease(sSprite* pSprite);
    void            Sprite_Handle_ShadowSmall(sSprite* pSprite);          // 3
    void            Sprite_Handle_Enemy(sSprite* pSprite);                // 5
    void            Sprite_Handle_Bullet(sSprite* pSprite);               // 6
    void            Sprite_Handle_Helicopter(sSprite* pSprite);
    void            Sprite_Handle_Explosion(sSprite* pSprite);            // 12
    void            Sprite_Handle_Shrub(sSprite* pSprite);                // 13
    void            Sprite_Handle_Tree(sSprite* pSprite);                 // 14
    void            Sprite_Handle_BuildingRoof(sSprite* pSprite);         // 15
    void            Sprite_Handle_Snowman(sSprite* pSprite);              // 16
    void            Sprite_Handle_Shrub2(sSprite* pSprite);               // 17
    void            Sprite_Handle_Waterfall(sSprite* pSprite);            // 18
    void            Sprite_Handle_Bird_Left_Wraparound(sSprite* pSprite); // 19

    void            Sprite_Handle_BuildingDoor(sSprite* pSprite);                         // 20
    void            Sprite_Handle_Player_Rank(sSprite* pSprite);                          // 21
    void            Sprite_Handle_Player_Shadow(sSprite* pSprite);                        // 22
    void            Sprite_Handle_BloodTrail(sSprite* pSprite);                           // 23
    void            Sprite_Handle_GroundHole(sSprite* pSprite);                           // 24
    void            Sprite_Handle_BuildingDoor_Hut(sSprite* pSprite);                    // 25
    void            Sprite_Handle_Floating_Dead_Soldier(sSprite* pSprite);                // 27
    void            Sprite_Handle_Text_Complete(sSprite* pSprite);                        // 28
    void            Sprite_Handle_Text_Mission(sSprite* pSprite);                         // 29

    void            Sprite_Handle_Text_Phase(sSprite* pSprite);                           // 30
    void            Sprite_Handle_Vehicle(sSprite* pSprite);
    void            Sprite_Handle_Rocket(sSprite* pSprite);                               // 33
    void            Sprite_Handle_Text_GameOver(sSprite* pSprite);                        // 34
    void            Sprite_Handle_Shadow(sSprite* pSprite);                               // 35
    void            Sprite_Handle_Enemy_Rocket(sSprite* pSprite);                         // 36
    void            Sprite_Handle_GrenadeBox(sSprite* pSprite);                           // 37
    void            Sprite_Handle_RocketBox(sSprite* pSprite);                            // 38
    void            Sprite_Handle_Building_Explosion(sSprite* pSprite);                   // 39

    void            Sprite_Handle_Helicopter_Grenade_Enemy(sSprite* pSprite);             // 40
    void            Sprite_Handle_Flashing_Light(sSprite* pSprite);                       // 41
    void            Sprite_Handle_Helicopter_Unarmed_Enemy(sSprite* pSprite);             // 42
    void            Sprite_Handle_Helicopter_Missile_Enemy(sSprite* pSprite);             // 43
    void            Sprite_Handle_Helicopter_Homing_Enemy(sSprite* pSprite);              // 44
    void            Sprite_Handle_Missile(sSprite* pSprite);                              // 45
    void            Sprite_Handle_MissileHoming(sSprite* pSprite);                        // 46
    void            Sprite_Handle_Sparks(sSprite* pSprite);                               // 47
    void            Sprite_Handle_FireTrail(sSprite* pSprite);                            // 48
    void            Sprite_Handle_Helicopter_Grenade_Human(sSprite* pSprite);             // 49

    void            Sprite_Handle_Helicopter_Unarmed_Human(sSprite* pSprite);             // 50
    void            Sprite_Handle_Helicopter_Missile_Human(sSprite* pSprite);             // 51
    void            Sprite_Handle_Helicopter_Homing_Human(sSprite* pSprite);              // 52
    void            Sprite_Handle_Helicopter_PropCrash(sSprite* pSprite);                 // 53
    void            Sprite_Handle_Mine(sSprite* pSprite);                                 // 54
    void            Sprite_Handle_Mine_SlideTrigger(sSprite* pSprite);                   // 55
    void            Sprite_Handle_Spike(sSprite* pSprite);                                // 56
    void            Sprite_Handle_Smoke(sSprite* pSprite);                                // 57
    void            Sprite_Handle_Text_Try(sSprite* pSprite);                             // 58
    void            Sprite_Handle_Text_Again(sSprite* pSprite);                           // 59

    void            Sprite_Handle_BoilingPot(sSprite* pSprite);           // 60
    void            Sprite_Handle_Civilian(sSprite* pSprite);           // 61
    void            Sprite_Handle_Civilian_Fast(sSprite* pSprite);          // 62
    void            Sprite_Handle_VehicleNoGun_Human(sSprite* pSprite);   // 63
    void            Sprite_Handle_VehicleGun_Human(sSprite* pSprite);     // 64
    void            Sprite_Handle_Tank_Human(sSprite* pSprite);           // 65
    void            Sprite_Handle_Bird_Left_CameraRespawn(sSprite* pSprite); // 66
    void            Sprite_Handle_Bird_Right_CameraRespawn(sSprite* pSprite); // 67
    void            Sprite_Handle_Seal(sSprite* pSprite);                 // 68
    void            Sprite_Handle_Tank_Enemy(sSprite* pSprite);           // 69

    void            Sprite_Handle_Civilian_Spear(sSprite* pSprite);     // 70
    void            Sprite_Handle_Civilian_Spear_Projectile(sSprite* pSprite); // 71
    void            Sprite_Handle_Hostage(sSprite* pSprite);              // 72
    void            Sprite_Handle_Hostage_Rescue_Tent(sSprite* pSprite);  // 73
    void            Sprite_Handle_Door_Civilian(sSprite* pSprite);      // 74
    void            Sprite_Handle_Door_Civilian_Fast(sSprite* pSprite);  // 75
    void            Sprite_Handle_Door_Civilian_Spear(sSprite* pSprite);// 76
    void            Sprite_Handle_Cannon(sSprite* pSprite);               // 77
    void            Sprite_Handle_Turret_TerrainImpactMissile_Human(sSprite* pSprite); // 78
    void            Sprite_Handle_Turret_StandardMissile_Human(sSprite* pSprite);// 79

    void            Sprite_Handle_VehicleNoGun_Enemy(sSprite* pSprite);   // 80
    void            Sprite_Handle_VehicleGun_Enemy(sSprite* pSprite);     // 81
    void            Sprite_Handle_Vehicle_Unk_Enemy(sSprite* pSprite);    // 82
    void            Sprite_Handle_Civilian_Invisible(sSprite* pSprite); // 83
    void            Sprite_Handle_Turret_TerrainImpactMissile_Enemy(sSprite* pSprite); // 84
    void            Sprite_Handle_Turret_StandardMissile_Enemy(sSprite* pSprite);// 85
    void            Sprite_Handle_Vehicle_Sinking_1(sSprite* pSprite);    // 86
    void            Sprite_Handle_Vehicle_Sinking_2(sSprite* pSprite);    // 87
    void            Sprite_Handle_BunkerDoor_HeavyExplosionOnly(sSprite* pSprite);       // 88
    void            Sprite_Handle_Explosion2(sSprite* pSprite);           // 89

    void            Sprite_Handle_Door_Civilian_Rescue(sSprite* pSprite);         // 90
    void            Sprite_Handle_Seal_Mine(sSprite* pSprite);                    // 91
    void            Sprite_Handle_Spider_Mine(sSprite* pSprite);                      // 92
    void            Sprite_Handle_Bonus_RankToGeneral(sSprite* pSprite);              // 93
    void            Sprite_Handle_Bonus_Rockets(sSprite* pSprite);                    // 94
    void            Sprite_Handle_Bonus_Armour(sSprite* pSprite);                    // 95
    void            Sprite_Handle_Bonus_RankHomingInvin_SquadLeader(sSprite* pSprite);            // 96
    void            Sprite_Handle_MissileHoming_Human(sSprite* pSprite);               // 97
    void            Sprite_Handle_Bonus_RankHomingInvin_Squad(sSprite* pSprite);      // 98
    void            Sprite_Handle_Helicopter_CallPad(sSprite* pSprite);               // 99

    void            Sprite_Handle_BunkerDoor_ReinforcedHeavyExplosionOnly(sSprite* pSprite);                      // 100
    void            Sprite_Handle_Helicopter_Grenade_Human_Called(sSprite* pSprite); // 101
    void            Sprite_Handle_Helicopter_Unarmed_Human_Called(sSprite* pSprite);  // 102
    void            Sprite_Handle_Helicopter_Missile_Human_Called(sSprite* pSprite);  // 103
    void            Sprite_Handle_Helicopter_Homing_Human_Called(sSprite* pSprite);   // 104
    void            Sprite_Handle_Turret_HomingMissile_Enemy(sSprite* pSprite);       // 105
    void            Sprite_Handle_Enemy_Leader(sSprite* pSprite);                        // 106
    void            Sprite_Handle_Helicopter_Homing_Enemy_Called(sSprite* pSprite);         // 107
    void            Sprite_Handle_Computer_1(sSprite* pSprite);                       // 108
    void            Sprite_Handle_Computer_2(sSprite* pSprite);                       // 109
    void            Sprite_Handle_Computer_3(sSprite* pSprite);                       // 110

    // Cannon Fodder 2 Sprites
    void            Sprite_Handle_UFO_Callpad(sSprite* pSprite);                                      // 111
    void            Sprite_Handle_Turret_TerrainImpactMissile_Invulnerable(sSprite* pSprite);                                      // 112
    void            Sprite_Handle_Turret_StandardMissile_Invulnerable(sSprite* pSprite);                                      // 113
    void            Sprite_Handle_Looping_Vehicle_Left(sSprite* pSprite);                                      // 114
    void            Sprite_Handle_Looping_Vehicle_Right(sSprite* pSprite);                                      // 115
    void            Sprite_Handle_Looping_Vehicle_Up(sSprite* pSprite);                                      // 116
    void            Sprite_Handle_Looping_Vehicle_Down(sSprite* pSprite);                                      // 117

    void            Sprite_PositionNext_AdjustByHeight(sSprite* pSprite);
    int16           Sprite_Update_Die2_Explosion(sSprite* pSprite);

    void            Sprite_Native_Sound_Play(sSprite* pSprite, int16 pSoundID);
    int16           Sprite_Handle_Soldier_Animation(sSprite* pSprite);
    virtual int16   Sprite_Troop_Dies(sSprite* pSprite);
    int16           Sprite_Troop_EnterVehicle_Finish(sSprite* pSprite);
    void            Sprite_Troop_EnterVehicle_Position(sSprite* pSprite, sSprite* pData24);

    int16           Sprite_Handle_Player_MissionOver(sSprite* pSprite);
    void            Sprite_Handle_Troop_Weapon(sSprite* pSprite);
    void            Sprite_Handle_Troop_Direct_TowardWeaponTarget(sSprite* pSprite);
    void            Sprite_Handle_Troop_Direct_TowardMouse(sSprite* pSprite);

    void            Sprite_XY_Store(sSprite* pSprite);
    void            Sprite_XY_Restore(sSprite* pSprite);

    void            Sprite_Handle_Player_Adjust_Movement_Speed(sSprite* pSprite);
    void            Sprite_Draw_Row_Update(sSprite* pSprite);
    void            Sprite_Handle_Troop_Animation(sSprite* pSprite);
    void            Sprite_Handle_Troop_Speed(sSprite* pSprite);
    void            Sprite_Handle_Troop_Direct_TowardWeaponTarget_WithRestore(sSprite* pSprite);
    bool            Sprite_IsActiveSpritePointer(const sSprite* pSprite) const;
    bool            Sprite_IsVehicle(const sSprite* pSprite) const;
    const sSprite*  Sprite_GetVehicleController(const sSprite* pVehicle) const;
    virtual bool    Sprite_UseNetworkHostilityRules() const;
    void            Sprite_SetDamageOwner(sSprite* pDamageSource, sSprite* pOwner);
    const sSprite*  Sprite_GetDamageOwner(const sSprite* pSprite) const;
    virtual void    Sprite_RecordDamage(sSprite* pDamageSource, sSprite* pTarget);
    virtual bool    Sprite_CanDamageTarget(const sSprite* pDamageSource, const sSprite* pTarget) const;
    virtual bool    Sprite_CanTargetSprite(const sSprite* pActor, const sSprite* pTarget) const;
    virtual bool    Sprite_CanVehicleDamageTarget(const sSprite* pVehicle, const sSprite* pTarget) const;
    virtual bool    Sprite_ShouldDamagePlayerInRegion(const sSprite* pDamageSource, const sSprite* pTarget) const;
    virtual bool    Sprite_AreHostile(const sSprite* pLeft, const sSprite* pRight) const;
    virtual bool    Sprite_IsIndependentlyControlledSquadMember(const sSprite* pSprite) const;
    virtual void    Sprite_GetPlayerRankContext(sSprite* pSprite, int16& pSquad, sSprite*& pLeader);
    virtual void    Sprite_UpdatePlayerRankLeader(sSprite* pSprite, sSprite* pLeader);
    virtual void    Sprite_GetMouseDirectionTarget(sSprite* pSprite, int16& pTargetX, int16& pTargetY);
    virtual bool    Sprite_TryHandleSharedPickupBox(sSprite* pSprite, bool pRocketBox);
    virtual bool    Sprite_ShouldUseSelectedSquadWeapon(const sSprite* pSprite) const;
    virtual void    Sprite_ClearSelectedSquadWeaponUse(const sSprite* pSprite);
    void            Sprite_Create_Player_Shadow(sSprite* pSprite);
    int16           Sprite_Create_BloodTrail(sSprite* pSprite, sSprite*& pData2C, sSprite*& pData30);
    void            Sprite_Terrain_Check(sSprite* pSprite, int16& pData4);

    int16           Sprite_Handle_Troop_Get_Frame_For_Direction(sSprite* pSprite);
    void            Sprite_Reached_MapEdge(sSprite* pSprite);

    int16           Sprite_Destroy_Wrapper(sSprite* pSprite);
    int16           Sprite_Destroy(sSprite* pSprite);
    int16           Sprite_Create_Bullet(sSprite* pSprite);
    int16           Sprite_Create_Grenade(sSprite* pSprite);
    void            Sprite_Set_Direction_To_Next(sSprite* pSprite);
    int16           Sprite_Reached_Target(sSprite* pSprite);
    void            Sprite_Movement_Speed_Update(sSprite* pSprite);

    void            Sprite_Handle_Player_Close_To_SquadMember(sSprite* pSprite);
    int16           Sprite_Get_Free_Max42(int16& pData0, sSprite*& pData2C, sSprite*& pData30);
    int16           Sprite_Get_Free_Max29(int16& pData0, sSprite*& pData2C, sSprite*& pData30);

    void            Sprite_Handle_Exploidable(sSprite* pSprite);
    void            Sprite_Create_Shadow(sSprite* pSprite);
    void            Sprite_Handle_Grenade_Terrain_Check(sSprite* pSprite);
    int16           Sprite_Projectile_Collision_Check(sSprite* pSprite);
    void            Sprite_Create_Sparks(sSprite* pSprite, int16 pData18);
    void            Sprite_Create_FireTrail(sSprite* pSprite);
    void            Sprite_Turn_Into_Building_Explosion(sSprite* pSprite);
    int16           Sprite_Create_Building_Explosion_Wrapper(int16& pX, int16& pY);
    int16           Sprite_Create_Building_Explosion(sSprite* pData2C, int16& pX, int16& pY);
    int16           Sprite_Create_Enemy(sSprite* pSprite, sSprite*& pData2C);
    void            Sprite_Enemy_Aggression_Update(sSprite* pData2C);
    void            Sprite_Create_Rank();
    void            Sprite_Update_Follower_Target(sSprite* pSprite);

    void            Sprite_Reset_Move_Timer(sSprite* pSprite);
    int16           Sprite_Handle_BuildingDoor_Explode(sSprite* pSprite);
    int16           Sprite_Update_Die2_Explosion_IceAware(sSprite* pSprite);
    void            Sprite_Update_Direction_Anim(sSprite* pSprite);
    int16           Map_Get_Distance_Between_Sprite_And_Squadleader(sSprite* pSprite, int16& pData0);
    int16           Sprite_Create_Rocket(sSprite* pSprite);
    int16           Sprite_Homing_LockInRange(sSprite* pSprite, sSprite*& pFoundSprite);
    void            Sprite_Projectile_HitTarget(sSprite* pSprite);
    void            Sprite_Destroy_Wrapper_At_TopLeft(sSprite* pSprite);
    int16           Sprite_Destroy_Wrapper_2(sSprite* pSprite);
    void            Sprite_Handle_Player_InVehicle(sSprite* pSprite);
    void            Sprite_Handle_Player_Enter_Vehicle(sSprite* pSprite);
    void            Sprite_Apply_Gravity(sSprite* pSprite);
    void            Sprite_Vehicle_TurnTowardTarget(sSprite* pSprite, int16& Data0, int16& Data4);
    void            Sprite_Handle_Vehicle_Terrain_Check(sSprite* pSprite);
    void            Sprite_Under_Vehicle(sSprite* pSprite, int16 pData8, int16 pDataC, int16 pData10, int16 pData14, int16 pData18, int16 pData1C);
    int16           Sprite_Animation_SlideOrDie(sSprite* pSprite);
    int16           Map_Sprite_Check_Around_Position(sSprite* pSprite);
    void            Sprite_Handle_Vehicle_Human(sSprite* pSprite);
    int16           Sprite_Create_Smoke(sSprite* pSprite, sSprite*& pData2C);
    void            Sprite_Handle_Tank(sSprite* pSprite);
    void            Sprite_Vehicle_Turret_Update(sSprite* pSprite);
    void            Sprite_Handle_Tank_FireMissile(sSprite* pSprite);
    int16           Sprite_Create_Missile(sSprite* pSprite, sSprite*& pData2C);
    void            Sprite_Enemy_Set_Target(sSprite* pData2C);
    void            Sprite_Handle_Helicopter_Human(sSprite* pSprite);
    int16           Sprite_Handle_Helicopter_Terrain_Check(sSprite* pSprite);
    void            Sprite_Helicopter_Update_Direction(sSprite* pSprite, int16& pData0, int16& pData4);
    void            Sprites_HumanVehicles_Remove(sSprite* pSprite);
    void            Sprite_Handle_Turret(sSprite* pSprite);
    void            Sprite_Handle_Turret_Fire(sSprite* pSprite, sSprite* pData34);
    int16           Sprite_Find_By_Types(sSprite* pSprite, int16& pData0, int16& pData4, int16& pData8, int16& pDataC, int16& pData10, sSprite*& pData28);
    virtual int16   Sprite_Find_Hostile_By_Types(sSprite* pSprite, int16& pData0, int16& pData4, int16& pData8, int16& pDataC, int16& pData10, sSprite*& pData28);
    void            Sprite_Shadow_Update_From_Height(sSprite* pSprite);
    int16           Sprite_Handle_Vehicle_Sinking(sSprite* pSprite);
    void            Vehicle_Handle_Cannon_Fire(sSprite* pSprite);
    int16           Sprite_Create_Cannon(sSprite* pSprite);
    void            Sprite_Handle_Helicopter_Human_Deploy_Weapon(sSprite* pSprite);
    int16           Sprite_Create_Grenade2(sSprite* pSprite);
    int16           Sprite_Create_MissileHoming(sSprite* pSprite, sSprite*& pData2C, sSprite*& pData34);
    int16           Sprite_Handle_Helicopter_Enemy_Weapon(sSprite* pSprite, sSprite*& pData30);
    void            Sprite_Handle_Vehicle_Enemy(sSprite* pSprite);
    void            Sprite_Handle_Helicopter_Enemy(sSprite* pSprite);
    void            Sprite_Handle_Civilian_Unk(sSprite* pSprite);
    void            Sprite_Handle_Civilian_Movement(sSprite* pSprite);
    int16           Sprite_Handle_Civilian_Within_Range_OpenCloseDoor(sSprite* pSprite);
    void            Sprite_Handle_Civilian_Death(sSprite* pSprite);
    void            Sprite_Civilian_Update_Movement(sSprite* pSprite);
    void            Sprite_WalkAnim_Tick(sSprite* pSprite);
    void            Sprite_WalkFrame_From_Direction(sSprite* pSprite);
    int16           Sprite_Handle_Civilian_RandomMovement(sSprite* pSprite);
    int16           Sprite_Create_Civilian_Spear_Projectile(sSprite* pSprite);
    int16           Sprite_Update_Death_BloodOrSeal(sSprite* pSprite);
    void            Sprite_Hostage_Update_IdleFrame(sSprite* pSprite);
    void            Sprite_Handle_Hostage_Movement(sSprite* pSprite);
    void            Sprite_Handle_Hostage_FrameUpdate2(sSprite* pSprite);
    void            Sprite_Handle_Hostage_FrameUpdate(sSprite* pSprite);
    void            Sprite_Advance_SearchIndex(sSprite* pSprite);
    void            Sprite_CivilianDoor_SpawnUpdate(sSprite* pSprite);
    int16           Sprite_Create_Native(sSprite* pSprite, sSprite*& pData2C, sSprite*& pData30);
    int16           Sprite_Handle_Helicopter_Callpad_InRange(sSprite* pSprite, sSprite*& pData2C);
    void            Sprite_Handle_Helicopter_Human_CallCheck(sSprite* pSprite);
    void            Sprite_Handle_Computer(sSprite* pSprite, int16 pData1C);

    int16           Map_Get_Distance_BetweenSprites_Within_Window(const sSprite* pSprite, const sSprite* pSprite2);
    int16           Map_Get_Distance_BetweenPoints_Within_Window(int16& pX, int16 pY, int16& pX2, int16& pY2);
    int16           Direction_Between_Points(int16& pData0, int16& pData4, int16& pData8, int16& pDataC);

	int16			map_GetRandomX();
	int16			map_GetRandomY();

    int16           tool_RandomGet();
    uint16          tool_RandomGet(size_t pMin, size_t pMax);

    void            Sprite_Movement_Calculate(sSprite* pSprite);
    int16           Sprite_Direction_Between_Points(sSprite* pSprite, int16& pData0, int16& pData4);
    void            Sprite_Update_DirectionMod(sSprite* pSprite);
    void            Squad_Walk_Steps_Decrease();
    int16           Map_PathCheck_CalculateTo(int16& pX1, int16& pY1, int16& pX2, int16& pY2);
    void            Map_PathCheck_BuildPath(int16& pX1, int16&  pY1, int16& pX2, int16& pY2, int16& pData18, int16& pData1C);
    int16           Map_PathCheck_IsWalkable(int16& pData0);
    int16           Map_Get_Distance_BetweenPoints(int16& pPosX, int16& pPosY, int16& pPosX2, int16& pDistanceMax, int16& pPosY2);
	int32			Map_Get_Distance_BetweenPositions(cPosition pPos1, cPosition pPos2, int32 pDistanceMax);

    int16           Map_Terrain_Get_Type_And_Walkable(int16& pY, int16& pX);
    int16           Map_Terrain_Get_Type_And_Walkable(sSprite* pSprite, int16& pY, int16& pX);
    int16           Map_Terrain_Get(int16& pY, int16& pX, int16& pData10, int16& pData14);
    int16           Map_Terrain_Get(unsigned int pX, unsigned int pY);
    int16           Tile_GetTerrainFeature(const int16 pTileID, int16 pX, int16 pY);

    void            Squad_Walk_Target_SetAll(int16 pValue);
    void            Squad_Walk_Target_Set(int16 pTargetX, int16 pTargetY, int16 pSquadNumber, int16 pData10);
    void            Squad_Direct_Target_Set(int16 pDirX, int16 pDirY);
    bool            Squad_Direct_Interact();
    int16           Squad_Members_Find_In_Region(sSprite* pSprite, int16 pData8, int16 pDataC, int16 pData10, int16 pData14);


    void            Scale_Dimensions_Percent(int16 pColumns, int16 pRows, int16 *pData8, int16* pDataC);

    void            Sprite_SetDirectionMod(sSprite* pSprite);
    void            Sprite_Vehicle_Direction_Update(sSprite* pSprite, int16& pData1C);

    int16           Map_Terrain_GetMoveable_WithCache(const int8* pMovementData, int16& pX, int16& pY, int16& pData10, int16& pData14);
    int16           Map_Terrain_Get_Moveable(const int8* pMovementData, int16& pX, int16& pY);

    void            Map_Distance_Within_DoubleWindow(int16& pX, int16& pY, int16& pX2, int16& pY2);

    bool            MapTile_Update_Position();

    void            MapTile_Move_Right(int16 pPanTiles);
    void            MapTile_Move_Left(int16 pPanTiles);
    void            MapTile_Move_Down(int16 pPanTiles);
    void            MapTile_Move_Up(int16 pPanTiles);

    void            MapTile_Update_Y();
    void            MapTile_Update_X();

    int32           MapTile_Get(const size_t pTileX, const size_t pTileY);
    void            MapTile_Set(const size_t pTileX, const size_t pTileY, const size_t pTileID);
    sSprite*		Sprite_Add(const size_t pSpriteID, const int16 pTileX, const int16 pTileY);

    void            Squad_Rebuild();
    int16           Mission_Troop_GetDeviatePotential(sMission_Troop* pSquadMember);
    void            Squad_Member_CanFire();
    int16           Sprite_Find_In_Region(sSprite* pSprite, sSprite*& pData24, int16 pData8, int16 pDataC, int16 pData10, int16 pData14);
    void            Sprite_Handle_Player_DestroyAll();
    void            Sprite_Handle_Player_Destroy_Unk();
    void            Squad_Prepare_Explosives();
    void            Sprite_Aggression_Set();
    void            Sprite_Handle_Enemy_Aggression_Set(sSprite* pSprite);
    int16           Sprite_Next_WalkTarget_Set(sSprite* pSprite);
    int16           Squad_Join_Check(sSprite* pSprite);
    void            Squad_Walk_Target_Reset(int16 pData0);
    void            Sprite_Handle_Explosion_MapTiles(sSprite* pSprite);
    void            Map_Destroy_Tiles();

    bool					Game_Load_File(const std::string& pFile);
    bool                    Game_Load_Latest();
    bool					Game_Load();
    std::vector<sSavedGame>	Game_Load_Filter(const std::vector<std::string>& pFiles);

    bool					Game_Save();
    bool                    Game_Save_ToFile(const std::string& pFilename, const std::string& pSaveName);
    void                    Game_Save_Autosave();
	bool			GameOverCheck();

    void            GUI_Handle_Element_Mouse_Check(sGUI_Element* pData20);


    void            GUI_Element_Reset();

    sGUI_Element*   GUI_Button_Setup(void(cFodder::*pFunction)());
    sGUI_Element*   GUI_Button_Setup_New(GuiFn pFn, void* pCtx, int16 pAction = -1, int16 pArg = -1);

    void            GUI_Button_Draw(std::string pText, const size_t pY, const size_t pColorShadow = 0xBF, const size_t pColorPrimary = 0xBC);
    void            GUI_Button_Draw_Small(const std::string pText, const size_t pY, const size_t pColorShadow = 0xBF, const size_t pColorPrimary = 0xBC);
    void            GUI_Button_Draw_SmallAt(const std::string pText, const size_t pX, const size_t pY, const size_t pColorShadow = 0xBF, const size_t pColorPrimary = 0xBC);

    void            GUI_Box_Draw(const size_t pColorShadow, const size_t pColorPrimary);
    void            GUI_Select_File_Loop(bool pShowCursor);
    std::string     GUI_Select_File(const char* pTitle, const std::vector<sSavedGame>& pSave, const std::vector<std::string> &pMaps, bool pSaveDialog = false);
    std::string     GUI_Save_File(const char* pTitle, const std::vector<sSavedGame>& pSave);

    bool            Options_Menu_Run(bool pInMission = false);
    bool            SettingsShortcut_Run(bool pInMission);
    bool            UseMissionControlMapping() const;
    bool            SettingsOverlay_Run(cOptionsMenu& pMenu, bool pInMission);
    void            RefreshOptionsAssets(const sFodderParameters& pBefore, bool pInMission);
    void            ReloadPhaseGraphics();
    bool            Setup_Wizard_Run(bool pHaveAnyVersion);

    // Drag-and-drop sink: paths arriving via SDL_EVENT_DROP_FILE land here
    // and the active wizard / menu drains them on its own schedule.
    std::vector<std::string> mDroppedPaths;

    void            GUI_Input_CheckKey();
    void            GUI_Save_Name_Input_Print(int16 pPosY);
    void            GUI_Button_Load_MouseWheel();
    void            GUI_Button_Load_Up();
    void            GUI_Button_Load_Down();
    void            GUI_Button_Load_Exit();
    void            GUI_Button_Load_Selected();
    void            GUI_Button_Delete_Selected();
    void            GUI_Button_Save_Current();
    void            GUI_Button_Confirm_Yes();
    void            GUI_Button_Confirm_No();
    void            GUI_Button_Show_About();
    // Trampoline for the About screen's UPDATE button. GUI_Button_Setup needs
    // a void(cFodder::*)() member-function pointer, so the actual logic lives
    // in cAbout::OnUpdateClicked and this just forwards to it.
    void            GUI_Button_About_Update();
    void            GUI_Button_Show_Options();
    void            GUI_Button_Show_Multiplayer();
    void            GUI_Button_Show_Shortcuts();
    void            GUI_Button_Filename();
    void            GUI_Button_Save_Filename();
    void            GUI_Button_Save_Dialog_Filename();
    bool            GUI_Confirm_Dialog(const std::string& pTitle, const std::string& pSubject, const std::string& pConfirmText);

    int16           GUI_Button_NoAction();
    void            GUI_Button_NoAction2();
    void            GUI_Sidebar_Prepare_Squads();

    void            GUI_Button_SelectQuiz();
    void            GUI_Button_SelectMap0();
    void            GUI_Button_SelectMap1();
    void            GUI_Button_SelectMap2();
    void            GUI_Button_SelectMap3();
    void            GUI_Element_Mouse_Over(const sGUI_Element *pA0);
    void            Demo_Quiz();
    void            GUI_Button_ExitMenu();
    void            GUI_Button_Quiz_2();
    void            GUI_Button_Quiz_3();
    void            GUI_Button_Quiz_4();
    void            GUI_Button_Quiz_5();
    void            GUI_Button_Quiz_6();
    void            GUI_Button_Quiz_7();
    void            GUI_Button_Quiz_8();
    void            GUI_Button_Quiz_9();
    void            GUI_Button_Quiz_10();
    void            GUI_Button_Quiz_11();
    void            Demo_Quiz_ShowScreen(const char* pFilename);

    void            GUI_Loop_Draw_Prepare(int16& pData0, int16& pData4);
    void            GUI_Sidebar_Prepare(int16 pData0, int16 pData4);
    void            GUI_Sidebar_Add_Sidebar_Overlay();
    void            GUI_SetElementsFrom(sGUI_Element* pTo, sGUI_Element* pFrom);
    void            GUI_ClearElement(sGUI_Element *pData20);
    void            GUI_Sidebar_SplitButton_Draw();
    void            GUI_Prepare_Button_Squad();
    void            GUI_Handle_Button_SelectSquad_0();
    void            GUI_Handle_Button_SelectSquad_1();
    void            GUI_Handle_Button_SelectSquad_2();
    void            Squad_Select(int16 pData4, bool pCheckMouse = true);
    void            GUI_Handle_Button_SplitSquad();
    void            Mission_Set_Initial_Weapon();

    void            MapTiles_ResetScrollState();

    uint8           mRecruit_KeyPressed = 0;
    void            GUI_Sidebar_Grenades_Draw();

    void            GUI_Prepare_Button_Grenade();
    void            GUI_Handle_Button_Grenades();
    virtual void    GUI_Sidebar_TroopList_Draw();
    void            GUI_Sidebar_TroopList_Name_Draw(int16 pData0, int16 pData8, int16 pDataC, const char* pData28);
    void            GUI_Sidebar_SquadIcon_Update();
    void            GUI_Sidebar_SquadIcon_Current_Draw();
    int16           GUI_Sidebar_SquadIcon_Set();
    void            GUI_Sidebar_Draw();
    void            GUI_Sidebar_SquadIcons_Draw();
    void            GUI_Sidebar_Grenades_CurrentSquad_Draw();
    void            GUI_Sidebar_Grenades_Draw(int16 pData0);
    void            GUI_Sidebar_Rockets_CurrentSquad_Draw();
    void            GUI_Sidebar_Rockets_Draw(int16 pData0);
    int16           GUI_Sidebar_SelectedTroops_Count();
    void            GUI_Sidebar_Setup();
    void            GUI_Sidebar_Render_BackBufferOnce();
    void            GUI_Sidebar_MapButton_Prepare();
    void            GUI_Sidebar_Squad0_Prepare();
    void            GUI_Sidebar_Squad1_Prepare();
    void            GUI_Sidebar_Squad2_Prepare();

    void            GUI_Sidebar_Ready();
    void            GUI_Sidebar_Rockets_Draw();

    void            GUI_Prepare_Button_Rockets();
    void            GUI_Handle_Button_Rockets();

    void            GUI_Prepare_Button_TroopName();
    void            GUI_Handle_Button_TroopName();

    void            Squad_Select_Grenades();
    void            Squad_Select_Rockets();
    bool            Squad_HasSelectedSpecialWeapon(int16 pSquad) const;
    void            Squad_Select_CollectedWeaponIfNeeded(int16 pSquad, eWeaponSelected pWeapon);

    int16           GUI_Squad_Split_SelectedTroops();

    void            Squad_Split_Assets();

    void            GUI_Sidebar_MapButton_RenderWrapper();
    void            GUI_Sidebar_Number_Draw(int16 pNumber, int16 pX, int16 pData8, int16 pY, int16 pData10);
    void            GUI_Sidebar_MapButton_Render();
    void            GUI_Handle_Button_ShowOverview();
    void            GUI_Sidebar_GrenadeSplit_Refresh();
    void            GUI_Sidebar_RocketSplit_Refresh();
    void            GUI_Sidebar_Rockets_Refresh_CurrentSquad_Wrapper();
    void            Squad_Member_Click_Check();

    void            GUI_Sidebar_Grenades_Split_Draw();
    void            Sidebar_Render_SquadIcon();
    void            GUI_Sidebar_Squad_Split_Icon_Draw();
    void            Squad_Switch_Weapon();
    void            Mission_Final_TimeToDie();
    int16           Squad_UpdateLeader(sSprite*& pData20);

    void            Squad_Member_Target_Set();

    void            Squad_Switch_Timer();
    void            Squad_Switch_To(int16 pData0);
    void            Vehicle_Input_Handle();
    void            Squad_Assign_Target_From_Mouse();
    int16           Vehicle_Try_Exit_On_Mouse();
    int16           Vehicle_Exit_Current();
    void            Vehicle_Direct_Target_Set(int16 pDirX, int16 pDirY);
    sSprite*        Vehicle_GetSelectedSquadVehicle() const;
    void            Vehicle_Target_Set();

    void            String_CalculateWidth(int32 pPosX, const uint8* pWidths, const std::string& pString);
    void            String_CalculateWidth(int32 pPosX, const uint8* pWidths, const char* pString);
    int32           String_MeasureWidth(const uint8* pWidths, const char* pString);
    int32           String_MeasureWidth(const uint8* pWidths, const std::string& pString);

    void            String_Print_Small_Left(std::string pText, const size_t pX, const size_t pY);
    void            String_Print_Small_Right(std::string pText, const size_t pRightX, const size_t pY);
    void            String_Print_Small_CentreInBox(std::string pText, const size_t x1, const size_t x2, const size_t y);
    void            String_Print_Small_LeftInBox(std::string pText, const size_t x1, const size_t x2, const size_t y, const size_t padPx = 2);
    void            String_Print_Small_RightInBox(std::string pText, const size_t x1, const size_t x2, const size_t y, const size_t padPx = 2);
    void            String_Print_Small_InBox(std::string pText, const size_t x1, const size_t x2, const size_t y);

    void            GUI_Box_Draw_Range(const size_t x1, const size_t x2, const size_t y, const size_t pColorShadow, const size_t pColorPrimary);

    void            GUI_Button_Draw_SmallBoxAt( const std::string& pText, const size_t x1, const size_t x2, const size_t y,const size_t pColorShadow = 0xB2, const size_t pColorPrimary = 0xB3,const eTextAlign align = eTextAlign::Centre,const size_t padPx = 2
    );
    void            String_Print(eGFX_Types pSheet, const uint8* pWidths, int32 pFontSpriteID, size_t pX, size_t pY, const char* pText, cSurface* pTarget = nullptr);
    void            String_Print(eGFX_Types pSheet, const uint8* pWidths, int32 pFontSpriteID, size_t pX, size_t pY, const std::string& pText, cSurface* pTarget = nullptr);
    void            String_PrintSidebar(const uint8* pWidths, int32 pFontSpriteID, size_t pX, size_t pY, const std::string& pText);
    void            DrawText(eGFX_Types pSheet, const uint8* pWidths, int32 pFontSpriteID, size_t pX, size_t pY,
                        const char* pText, cSurface* pTarget);

    // Paint a hand-drawn 1-bit briefing-font glyph directly to mSurface.
    // Used by String_Print for ASCII codepoints that don't ship as sprite
    // frames in pstuff (':' '/' '\\' '(' ')' etc.). pPosX/pPosY are in the
    // same coordinate system as DrawGuiSprite (both add
    // 0x10 to compensate for the mSurface 16-pixel border).
    void            String_Print_DrawTinyGlyph(const struct sBriefingSpecialGlyph* pGlyph,
                                                 size_t pPosX, size_t pPosY, cSurface* pTarget = nullptr);

    // The menu uses the sidebar's A–Z font with its three colour variants.
    enum class eSidebarMenuColor { Normal = 0, Selected = 1, Inactive = 2 };

    void            Sidebar_Menu_Print(const std::string& pText,
                                        size_t pX, size_t pY,
                                        eSidebarMenuColor pColor = eSidebarMenuColor::Normal);
    int32           Sidebar_Menu_MeasureWidth(const std::string& pText);

    void            Intro_LegionMessage();
    int16           Intro_Play();

	void			Intro_Main();
    void            Intro_Retail();
    void            Intro_AmigaTheOne();
	void			Intro_OpenFodder();
    void            Intro_PlayVideo();


    void            WonGame();

    enum class FramePacing { Interrupt, Display };
    void            Video_Sleep(FramePacing pPacing = FramePacing::Interrupt);
    void            Video_Sleep(cSurface& pSurface, FrameView pView = FrameView::Viewport,
                                FramePacing pPacing = FramePacing::Interrupt);
    void            PresentFrame(cSurface& pSurface, FrameView pView = FrameView::Viewport);

    void            sleepLoop(int64 pMilliseconds);
    int16           ShowImage_ForDuration(const std::string& pFilename, uint16 pDuration, size_t pBackColor = 0, bool pCanAbort = true);
    void            ShowCampaignResults(bool pWon);

    void            Mouse_UpdateButtons();
    int16           Mouse_Button_Left_Toggled();
    int16           Mouse_Button_Right_Toggled();
    void            Mouse_Cursor_Handle();
    void            Mouse_UpdateCursor();
    void            Mouse_DrawCursor();
    virtual void    Mouse_ReadInputs();
    void            Mouse_Inputs_Check();
    void            DirectMove_Handle();
    void            Mouse_Setup();

    void            eventProcess(const cEvent& pEvent);
    void            eventsProcess();
    void            keyProcess(uint8 pKeyCode, bool pPressed, bool pFromGamepad);

    void            Game_Setup();

    template <typename tType> std::shared_ptr<tType> GetSound() {
        return std::dynamic_pointer_cast<tType>(mSound);
    }

public:

    cFodder(std::shared_ptr<cWindow> pWindow);
    virtual         ~cFodder();


    void            String_Input_Print(int16 pPosY);
    void            String_Input_Check();

    void            String_Print_Small(std::string pText, const size_t pY);
    void            String_Print_Small(std::string pText, const size_t pX, const size_t pY);
    void            String_Print_Large(std::string pText, const bool pOverAndUnderLine, const size_t pY);
	void            String_Print_Large(std::string pText, const bool pOverAndUnderLine, const size_t pX, const size_t pY);

	void			DataNotFound();
    virtual void    Prepare(std::shared_ptr<sFodderParameters> pParams);

    void            Playground();

    void            About();
    void            KeyboardShortcuts();
    bool            RandomMapOptions_Run(sRandomMapOptions& pOptions, cRandomMapOptionsMenu::eContext pContext);
    bool            RandomMapOptions_RunCampaign();
	bool			CreateRandom(sMapParams pParams);
	virtual void    Start();
    void            Exit(unsigned int pExitCode);

    void            WindowTitleSet(bool pInMission);
    void            WindowTitleBaseSetup();

    void			Menu_Button_Reset();
    void            Menu_Loop(const std::function<void()> pButtonHandler);
    bool            Menu_Draw(const std::function<void()> pButtonHandler);

    bool            Demo_Load();
    void            Window_UpdateScreenSize();

    void            VersionSwitch(const sGameVersion* pVersion, bool pReloadMapGraphics = true);
    void            Sound_InitForVersion();

	cDimension		getSurfaceSize() const;
	cDimension		getWindowSize() const;
	int16			getWindowWidth() const;

	int16			getWindowRows() const;
	int16			getWindowColumns() const;
	bool			isAmigaMapBounds() const;
	int16			getMapVisibleOriginX() const;
	int16			getMapVisibleOriginY() const;
	int16			getMapVisibleWidth() const;
	int16			getMapVisibleHeight() const;
	int32			getMapVisibleWidthPixels() const;
	int32			getMapVisibleHeightPixels() const;

	int16			getCameraWidth() const;
	int16			getCameraHeight() const;
};
