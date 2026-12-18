#pragma once

struct PlatformChoice {
    const sGameVersion* version;
    std::string label;
};

class cOptionsMenu {
public:

    void Open(bool pInMission, std::vector<PlatformChoice> pChoices = {});

    // Draw (called from interrupt callback)
    void Draw();

    void OnKey(uint8 pKey);

    // GUI callback entrypoints (called by cFodder trampolines)
    void OnUp();
    void OnDown();
    void OnBack();
    void OnRowClick(int16 pAction, int16 pArg);

    const PlatformChoice* SelectedPlatform() const {
        return mSelectedPlatform >= 0 ? &mChoices[mSelectedPlatform] : nullptr;
    }
    bool IsPlatformPicker() const { return !mChoices.empty(); }

    bool IsDone() const { return mDone; }
    bool WasApplied() const { return mApplied; }
    bool ConsumeGameDataRequest() { const bool pending = mAddGameData; mAddGameData = false; return pending; }
    const sFodderParameters& SettingsSnapshot() const { return mSnapshot; }

private:
    enum class eOptType : uint8_t {
        Toggle,
        IntRange,
        EnumCycle,
    };

    enum class eOptSection : uint8_t {
        Video,
        Input,
        Skip,
        Engine,
    };

    struct sOptItem {
        eOptType type = eOptType::Toggle;
        eOptSection section = eOptSection::Video;
        const char* label = "";
        int id = 0;

        // IntRange
        int minv = 0;
        int maxv = 0;
        int step = 1;

    };

    enum eGUI_Action : int16 {
        GUIACT_NONE = 0,

        // Chrome
        GUIACT_OPT_UP,
        GUIACT_OPT_DOWN,
        GUIACT_OPT_BACK,

        // Rows
        GUIACT_OPT_ROW_PRIMARY,   // click row => toggle/inc
        GUIACT_OPT_LEFT,          // decrement (hover arrow)
        GUIACT_OPT_RIGHT,         // increment (hover arrow)
        GUIACT_OPT_TAB,           // arg = page index
        GUIACT_OPT_SAVE,
        GUIACT_OPT_CANCEL,

        GUIACT_OPT_ACTION,
        GUIACT_OPT_ADD_DATA,
        GUIACT_PLATFORM_PICK,
    };

    enum eOptId : int {
        OPT_WINDOW_MODE = 1,
        OPT_WINDOW_SCALE,
        OPT_INTEGER_SCALING,
        OPT_BILINEAR_FILTERING,
        
        OPT_CONTROLS,
        OPT_ALTERNATE_MOUSE,
        OPT_MOUSE_LOCKED,
        OPT_MOUSE_SPEED,

        OPT_DISABLE_SOUND,
        OPT_CHEATS,


        OPT_DEFAULTS,

        OPT_WINDOW_COLUMNS,
        OPT_WINDOW_ROWS,
        OPT_COPY_PROTECTION,
        OPT_DEFAULT_GAME,

        OPT_SKIP_INTRO,
        OPT_DISABLE_INTRO_VIDEO,
        OPT_SKIP_BRIEFING,
        OPT_SKIP_SERVICE,
        OPT_SKIP_RECRUIT,
    };


private:
    // Build menu items from current parameters.
    void BuildItems();
    void BuildPageItems();
    void ChangePage(int pageIndex);
    void RestoreSnapshot();
    void ApplyPreferences(const sFodderParameters& pBefore);

    // Value accessors (from sFodderParameters on cFodder)
    int  GetInt(const sOptItem& item) const;
    void SetInt(const sOptItem& item, int v);

    // Actions
    void ResetDefaults();

    // Formatting + interaction
    std::string FormatValue(const sOptItem& it) const;

    void Adjust(sOptItem& it, int dir);

    int RowH()  const { return 17; }
    
    bool AllowInput(int16 action, int16 arg);


private:
    bool mInMission = false;
    std::vector<PlatformChoice> mChoices;
    int16 mPlatformFocus = 0;
    int16 mSelectedPlatform = -1;
    const sGameVersion* mOriginalVersion = nullptr;
    const sGameVersion* mOriginalDefault = nullptr;
    sFodderParameters mRuntimeSnapshot;

    bool mDone = false;
    bool mApplied = false;
    bool mAddGameData = false;

    int16_t mCurrentIndex = 0;
    int16_t mShownItems = 8;
    int16_t mCount = 0;
    uint32_t mOpenedAt = 0;

    // Debounce / repeat limiting (milliseconds)
    uint32_t mLastInputMs = 0;
    int16_t  mLastInputAction = 0;
    int16_t  mLastInputArg = 0;

    std::vector<sOptItem> mItems;
    std::vector<int> mPageItems;
    int16_t mCurrentPage = 0;
    struct Page {
        eOptSection section;
        const char* label;
        const char* description;
    };
    std::vector<Page> mPages;
    sFodderParameters mSnapshot;

};
