#pragma once

class cResources_SNES;

// Builds an audio-only SPC stream directly from cartridge records.
tSharedBuffer LoadSNESMusic(const cResources_SNES& pResources, eMusicCue pCue, bool pStereo);
tSharedBuffer LoadSNESEffect(const cResources_SNES& pResources, uint8 pInstrument, uint8 pNote, uint8 pVoice);
