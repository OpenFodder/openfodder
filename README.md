# Open Fodder
[![windows-build](https://github.com/OpenFodder/openfodder/actions/workflows/windows-build.yml/badge.svg)](https://github.com/OpenFodder/openfodder/actions/workflows/windows-build.yml)
[![linux-build](https://github.com/OpenFodder/openfodder/actions/workflows/linux-build.yml/badge.svg)](https://github.com/OpenFodder/openfodder/actions/workflows/linux-build.yml)


Come for a chat over at our [Discord](https://discord.gg/4mX2wFM)  

![image](https://user-images.githubusercontent.com/1327406/49718991-f1bd6e00-fcaf-11e8-88e3-68136828c2d1.png)

#### About

Cannon Fodder is an action-strategy shoot 'em up game developed by Sensible Software and published by Virgin Interactive.

The game is military-themed and based on shooting action but with a strategy game-style 
control system. The player directs troops through numerous missions, battling enemy infantry, vehicles and installations.

Open Fodder is an open source version of the Cannon Fodder engine, for modern operating systems.
  
* Website: [https://openfodder.com](https://openfodder.com/)
* Discord: [https://discord.gg/4mX2wFM](https://discord.gg/4mX2wFM)
* Facebook:[https://www.facebook.com/openfodder/](https://www.facebook.com/openfodder/)
* Twitter: [https://twitter.com/segrax](https://twitter.com/segrax)


#### Play now

You can play the demos in your browser [here](https://s3.amazonaws.com/openfodder/OpenFodder.html).  

 
#### Map Editor

See [OpenFodder Editor](https://github.com/OpenFodder/editor) for the campaign and map editor.


#### Scripting

Open Fodder includes a JavaScript interpreter for the purposes of creating randomized maps, 
a number of scripts are provided which implement various functionality, such as placing of random hostages, rescue tents,
and a helicopter if required to rescue to hostages.

Customisations and additions can be made to any of the scripts.

#### Media

[Open Fodder 1.5 Video](https://youtu.be/f16FarouchY)  
[Open Fodder 1.4 Video](https://youtu.be/jb4TmM9zcr4)  
[Open Fodder 1.3 Video - Amiga Format Special](https://www.youtube.com/watch?v=aSGOTSw-LlI)  
[Open Fodder 0.8 Video](https://www.youtube.com/watch?v=7AjELdOzoaw)  

[Open Fodder Smoke Testing](https://youtu.be/z-Lct_oxu0k)

#### Installation

Open Fodder ships as a portable archive. Download the latest release for your
platform from the [Releases page](https://github.com/OpenFodder/openfodder/releases),
unzip it anywhere, and run `openfodder` (or `openfodder.exe` on Windows).

If no game data is found on first launch, OpenFodder will offer to download
the demo data and scripts from GitHub for you. The About screen also has an
UPDATE button that checks for newer compatible releases.

* Linux distros / macOS: see [INSTALL.md](https://github.com/OpenFodder/openfodder/blob/master/INSTALL.md) for system data-dir conventions and Flatpak notes
* Retail data (Cannon Fodder 1/2): [INSTALL.md](https://github.com/OpenFodder/openfodder/blob/master/INSTALL.md#retail-data) covers Amiga ADF, DOS CD, and CD32 layouts
* Latest CI build (a moving "head" snapshot for testers): [Windows x86 zip](https://s3.amazonaws.com/openfodder-builds/OpenFodder-x86-Release-latest.zip)

#### How to play

Open Fodder supports retail releases and demos across Amiga, DOS, 3DO, SNES and Genesis / Mega Drive.

**Campaigns** lists Cannon Fodder, Cannon Fodder 2 and installed demos by
campaign name. **F1** selects the platform. A campaign uses that platform
when available, or its installed release when it is exclusive to another platform.
DOS releases can use the Amiga sound files supplied in their data directory.
Use `--amiga`, `--pc`, `--3do`, `--snes` or `--genesis` to select a release at launch, or
set `platform` under `[engine]` in `openfodder.ini`.

**F3** opens Options from the main menu or pauses a local mission. **Save**
writes preferences. **Cancel**, **Esc** or **F3** restores the settings from
when you opened Options.

##### Gamepads

Connect an SDL-recognized controller before or during play. Use the left stick
to move the pointer and the D-pad to navigate menus that support arrow keys.

| Control | Action |
| --- | --- |
| Bottom face button (A / Cross), left trigger or left bumper | Click / move troops |
| Right trigger or right bumper | Fire. Hold the move and fire controls together to use the selected special weapon. |
| Left face button (X / Square) | Switch weapon |
| Top face button (Y / Triangle) | Map |
| Right face button (B / Circle) | Back |
| Start / Options | Confirm in menus or pause combat |
| Back / Share | Open Open Fodder Options |

Open Fodder uses one controller at a time. Use the keyboard to enter save names.

##### Cannon Fodder on 3DO

Both European and USA retail discs work. Unzip the disc archive and choose
its `.cue` in the setup wizard, with the matching `.bin` beside it. Select
**Copy Game Files** to install the disc assets. You can also put extracted
disc files in `Data/3DO` or pass `--3do-data PATH`.

| Redump data track | MD5 | SHA-1 |
| --- | --- | --- |
| Cannon Fodder (Europe).bin | `af2d5626f35565b1ceedb4e825891706` | `b8d4bc36bc7e4ef5e0b176d16dd5face1f1a03c1` |
| Cannon Fodder (USA).bin | `c236f4464795636d55a40a17f6752aa4` | `a566a1183f037ea22e54eb5ca298f6250b4233b4` |

Select **3DO** in the platform picker or start with `--3do`. The selected release
supplies the maps, terrain, gameplay sprites, intro and Boot Hill artwork.
The disc also supplies supported music, sound effects and intro audio.
At Boot Hill, use the load and save icons or press **L** or **S** to open
Open Fodder's named saves. 3DO replays require the disc files.

##### Cannon Fodder on Genesis / Mega Drive

Select your European ROM in the setup wizard and choose **Copy Game Files**.
You can also place it at `Data/Genesis/Cannon Fodder (Europe).gen` or pass
`--genesis-rom PATH`. Select **Genesis** in the platform picker or
launch with `--genesis`. It plays the shared Cannon Fodder campaign using the
cartridge's phase data, artwork, and audio.

##### Cannon Fodder on SNES

Select your European revision 0 ROM in the setup wizard and choose **Copy Game Files**.
The wizard accepts ROMs with a 512-byte copier header. You can also place it at
`Data/SNES/Cannon Fodder.sfc` or pass `--snes-rom PATH`. Select **SNES** in the platform picker or start with
`--snes`. The cartridge supplies the intro, Boot Hill, briefing, mission maps,
and combat graphics. At Boot Hill, the top-left **Load** and top-right **Save**
buttons open Open Fodder's named saves. **Tab** opens SNES controls and stereo settings.

##### Command Line Parameters
```
  OpenFodder [OPTION...]

      --about                   About
  -h, --help                    Help
      --pc                      Default to PC platform data
      --amiga                   Use the Amiga release
      --3do                     Use the 3DO release
      --snes                    Use the SNES release
      --genesis                 Use the Genesis / Mega Drive release
      --engine cf1              Default to engine (single map/random)
                                (default: cf1)
      --columns 22              Number of camera columns (default: 22)
      --rows 16                 Number of camera rows (default: 16)
  -w, --window                  Start in window mode
      --window-scale arg        Set the window scale (default: 0)
      --integer-scaling         Set integer scaling (default: true)
      --bilinear                Override automatic bilinear filtering (--bilinear=true or --bilinear=false)
      --cheats                  Enable cheat keys

      --max-sprite 45           Set the maximum sprites (default: 45)
      --max-spawn 10            Set the maximum spawn (default: 10)
      --sleep-delta 2           Set the engine speed (default: 2)
      --demo-record "Demo File"
                                Record Demo (default: )
      --demo-record-all         Record Demo
      --demo-play "Demo File"   Play Demo (default: )
      --unit-test               Run Tests
      --unit-test-headless      Run Tests, with no output

      --headless                Run without video or audio output
      --nosound                 Disable sound output
      --playground              Sprite playground
	  
      --skipintro               Skip all game intros
      --skipbriefing            Skip mission briefing
      --skipservice             Skip mission debriefing
      --skiphill                Skip the hill

      --list-campaigns          List available campaigns
  -c, --campaign "name"         Starting campaign (default: )
  -m, --mission 1               Starting mission (default: 0)
  -p, --phase 2                 Starting phase (default: 0)

      --single-map "MyMap"      Play a single map (default: )
  -r, --random                  Generate and play a random map
      --random-save "MyMap"     Generate and save a random map (default: )
      --script "script.js"      Name of script to execute (default: )				  
```
  
##### Hot Keys
  
```
* F1:    Choose an installed version
* F3:    Open Options
* F8:    Cycle bilinear filtering (Auto, On, Off)
* F9:    Make current squad invincible (with --cheats enabled)
* F10:   Complete current map (with --cheats enabled)
* F11:   Toggle full screen
* F12:   Lock cursor to window
* +:     Increase window size
* -:     Decrease window size  

* ESC:   Back menu/abort phase
* M:     Show map (Retail releases only)
* P:     Pause game
* 1:     Select squad 1
* 2:     Select squad 2
* 3:     Select squad 3
* Space: Switch weapon
```
  
#### Mods

##### Custom Soldier Names

All 360 original soldier names can be overridden by placing a `soldier_names.txt` in a game resources folder, or a single `soldier_names.txt` in the `Data/` folder shared by all versions. See [soldier_names.txt.example](https://github.com/OpenFodder/openfodder/blob/master/soldier_names.txt.example). One name per line, letters A-Z only, up to six letters long. Currently if fewer than 360 names are provided, the list will recycle at the top. Game folder takes priority. Place a blank soldier_names.txt in a game resource folder to revert only that game to the defaults.

#### Purchasing the retail release

Cannon Fodder can be purchased from [Good Old Games](https://www.gog.com), directly at [Cannon Fodder](https://www.gog.com/game/cannon_fodder) and [Cannon Fodder 2](https://www.gog.com/game/cannon_fodder_2)  
  
  
#### Supported Versions
  
##### Cannon Fodder
  
* Amiga
* Amiga CD32
* Dos CD
  
##### Cannon Fodder 2
  
* Amiga
* Dos CD
  
##### Demos
  
Six Amiga magazine cover disk demos and one PC demo are included in the data pack.  
  
* Amiga The One Issue #68: (Jun 1993)
* Amiga Power   Issue #31: (Nov 1993) Cannon Fodder Plus
* Amiga Action  Issue #51: (Dec 1993)
* Amiga Format  Issue #54: (Dec 1993) Christmas Special (Cannon Soccer)
* Amiga Power   Issue #45: (Jan 1995) Alien Levels
* Amiga Format  Issue #68: (Feb 1995) Not Very Festive Fodder
* PC    Format  CD-ROM #1: (May 1994)
  
#### Thanks To

Sensible Software, for the original game  
Alessandro Petralia, for his valuable testing  
ScummVM, for the Amiga sound routines  


#### License
[![FOSSA Status](https://app.fossa.io/api/projects/git%2Bgithub.com%2FOpenFodder%2Fopenfodder.svg?type=large)](https://app.fossa.io/projects/git%2Bgithub.com%2FOpenFodder%2Fopenfodder?ref=badge_large)
