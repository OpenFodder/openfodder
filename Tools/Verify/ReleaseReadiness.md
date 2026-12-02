# Release readiness audit — 2026-09-16

## Fix verification

**The reported metadata, failed-install, and script-activation defects are fixed
in the local working tree.** Publication remains a separate release step.

- Metadata types and integer bounds are validated, null release notes are
  accepted, and worker exceptions are surfaced as errors.
- Downloads require compatibility metadata and a usable archive layout; embedded
  version records must agree, including normalized manifest paths.
- Installs stage a copy, validate it, and swap directories with rollback on
  publication failure. Existing local files survive, and ZIP handles close
  before cleanup. Competing installs cannot share the staging directory.
- About keeps gameplay blocked until completion is applied on the main thread.
  Installed scripts replace the old script engine. Failed activation disables
  scripting; a different active script directory produces an explicit error.
- Startup rejects incompatible or malformed installed script versions before
  loading JavaScript, while allowing legacy trees without a manifest.
- Cold start detects missing scripts even when data is already available, and
  repairs scripts without redownloading existing data.

Validation after the fixes:

| Check | Result |
| --- | --- |
| Manifest, archive, installation, rollback, and competing-install cases | 45/45 pass |
| Real libcurl HTTP integration | 4/4 pass |
| Updater and cold-start state machines | 14/14 pass |
| Real executable startup compatibility checks | 4/4 pass |
| Windows x64 Release build | Pass |
| Ice seed `3156408432`, `grammar_ice`, using the rebuilt executable | Pass; map bytes identical to the pre-fix working-tree baseline |

**67 automated checks pass.** Updater tests substitute UI and script-engine
boundaries; actual executable startup and generation are tested separately.
Interactive platform acceptance and Linux execution still need their release
checks. The existing version comparison policy remains unchanged (see the
original version-policy finding below).

The transaction preserves a recovery directory if the process is killed or the
filesystem prevents rollback; recovery in that case is manual. Staging also
requires space for a second copy of the target. See the
[installation contract and test commands](../../Tests/SetupRelease/README.md).

Retained post-fix evidence:

- [Manifest/install results](../../build/release-fixes/results.json)
- [HTTP results](../../build/release-fixes/http-results.json)
- [Updater/cold-start results](../../build/release-fixes/update-results.json)
- [Executable startup results](../../build/release-fixes/startup-results.json)
- [Release build log](../../build/release-fixes-rebuild.log)
- [Generation log](../../build/release-fixes/map-smoke.log)
- [Generated map and input hashes](../../build/release-fixes/ice.mapgen.json)

## Original audit — before the fixes

The following records the initial findings and their evidence. The implementation
findings marked above as fixed are historical; their source line numbers refer
to the original code. Publication steps and platform coverage remain applicable.

**The local build, manifests, and map-generation smoke test pass.** Confirmed
metadata-validation and failed-install recovery defects still need attention
before release. The candidate under review is the unpushed local work: missing
commits and unpublished assets are expected preparation steps, not defects in
that candidate.

## Scope and evidence

Audited engine HEAD `1f42b9e4a6258f5938f0b7449bf7bad205fac7c0` (version 1.5.4),
data gitlink `77be6a1a56f9a30fdf832b41e075a9b47081c673`, and scripts gitlink
`becac84d0b702494867bc7ecd5a2bc9cf40b8a6e`. The scripts working-tree HEAD was
`486f0bcbb29ad537c814b67793b6192bc8ee95ce`, with additional local edits. Runtime
smoke tests used isolated copies; the generated replay manifest records the
exact script hashes tested. These results apply to those snapshots. Comparisons
against committed HEAD and live endpoints describe the older published/pinned
state; they do not establish failures of the unpushed candidate.

During the initial audit, production engine code and release workflows were not changed. Reusable probes,
test runners, and this report were added. No release was published.

| Check | Result |
| --- | --- |
| Existing Windows x64 Release build | Pass; local untracked JIT sources participate |
| Previously committed source: compile `ScriptingEngine.cpp` | Missing uncommitted JIT header; repeat after committing candidate |
| Actual local `Run/Data/installed.json` and `Run/Scripts/installed.json` | Pass; data 1 / scripts 1, within engine ranges |
| Production manifest/install code with controlled HTTP fixtures | 16 pass, 22 fail release-readiness criteria; 38 cases |
| Real libcurl + ZIP + manifest loopback integration | 4/4 pass: install/readback, incompatible version, HTTP 404, invalid ZIP |
| Live scripts release lookup | Publication pending; current endpoint returns HTTP 404 |
| Live data release lookup | Publication pending; current release `1.8.0` has no attached ZIP assets |
| Standard ice generation with older Git-pinned scripts | Older revision fails materialized-map validation; candidate passes below |
| Same seed/profile with copied working-tree scripts | Pass; 72×56 map, 8,160 bytes |
| Startup with installed script version 999 | **Fail:** incompatible scripts still execute |
| Engine rendering of the generated map using local development tiles | Pass; PNG inspected |

The 22 fixture failures include stricter requirements that the existing API does
not promise, such as rejecting missing compatibility metadata and transactional
installation. They are release risks, not 22 independently introduced bugs.
The four real-HTTP checks verify the normal transport/extraction path separately.

## Implementation findings

### 1. P1 — Metadata can escape as an exception or silently become the wrong version

`Source/Setup/DataRelease.cpp:327` reads typed JSON values outside the parse
exception handler. Actual production-code probes show:

- `{"scriptVersion":"1"}` and `{"scriptVersion":null}` throw.
- `true`, `1.9`, and `4294967297` are all accepted as script version **1**.
- Negative installed versions are accepted.

The same issues affect `compat.json` at lines 161–162. Release `body:null` and
wrongly typed tag/asset fields also throw at lines 107–120. The worker thread
entry points have no exception boundary; an escaping exception terminates the
application rather than producing the promised error message.

**Required:** validate types and integer bounds before conversion; reject invalid
metadata and catch failures across the complete parse/validation operation and
worker boundary. Tolerate optional absent/null release notes.

### 2. Compatibility behavior — installed script versions are not checked at startup

The only callers of `ReadInstalledManifest` are the About-screen updater.
`Source/Fodder.cpp:2827` checks data availability, then creates the scripting
engine. `Source/ScriptingEngine.cpp:220` loads script folders without consulting
the installed version.

In an isolated working-runtime copy, `Scripts/installed.json` was changed to
`scriptVersion:999`. A diagnostic script throwing
`AUDIT_INCOMPATIBLE_INSTALLED_SCRIPTS_EXECUTED` was still executed by the real
engine, proving the compatibility gate was not applied. The fixture manifest
was then restored.

**Required if this metadata is meant to protect runtime compatibility:** validate
the actual selected script tree before loading it, including a deliberate policy
for missing, damaged, legacy, and incompatible manifests. Merely shipping the
JSON does not enforce anything on normal launches.

### 3. P1 — Failed installs leave a mixed or partially overwritten installation

`Source/Setup/DataRelease.cpp:226` extracts directly into the live target before
writing the new manifest. Aborting before the second ZIP entry or encountering
a bad second entry leaves `a.js = new-a`, `b.js = old-b`, and the old manifest.
A manifest write failure leaves both new scripts in place while reporting failure.

On Windows the failed-extraction ZIP also remains: deletion is attempted while
`ZipArchive` still owns the open file (`DataRelease.cpp:229`); the destructor
runs only after the failed removal. This was reproduced in the fixtures.

**Required:** extract and validate in a temporary directory, publish with rollback
or a recoverable commit procedure, and publish metadata last. Close the archive
before cleanup. Include failure-injection checks for actual filesystem errors.

### 4. Compatibility safeguard — missing or conflicting archive metadata can defeat the install gate

`Source/Setup/DataRelease.cpp:135` treats `compat.json` as optional, and lines
182–191 skip checks for version zero. An archive containing
`installed.json` with `scriptVersion:999` and incompatible script content was
accepted with a zero-version release manifest. The embedded manifest was then
overwritten with version zero. A manifest claiming version 1 likewise overrides
an embedded version 999 without any cross-check.

Empty and incorrectly nested ZIPs are also reported as successful installations
and receive version records. `installed.json` alone cannot substitute for the
separate `compat.json` asset expected by the downloader.

**Required:** establish one authoritative metadata contract, reject unknown
compatibility for managed installs or explicitly validate legacy archives,
cross-check embedded metadata, and verify required files and archive layout
before declaring success.

### 5. Version-policy limitation — no upgrade path once version 1 is installed

`Source/Setup/UpdateChecker.cpp:150` requires the remote integer to be both
greater than the installed integer and within the compiled compatibility range.
`Source/Setup/EngineVersion.hpp:49`–54 fixes both ranges at `[1,1]`.

Once version 1 is installed, a new tag that still declares version 1 is ignored;
version 2 is incompatible. `tagName` is written but never read for comparison.
Missing remote metadata also results in no update and an “up to date” message.

**Required:** decide whether the integer represents content release identity or
API compatibility. If compatible script fixes should arrive independently of
engine updates, use a separate release identity and test version-1-to-newer
compatible content explicitly. If coupling is intentional, document that limit.

### 6. P2 — Success and recovery do not ensure the new scripts are active

After installation, `Source/Setup/UpdateChecker.cpp:270` calls only resource
discovery refresh. The scripting engine loads Common/Objectives/MapGen once in
its constructor; it is constructed only at `Source/Fodder.cpp:2867`. Script entry
points are read again from disk on `Run`, so a running process can mix newly
installed entry points with old loaded functions. This is a code-trace finding;
the interactive About dialog was not driven end to end.

Also, `Source/Setup/ColdStart.cpp:38` skips setup as soon as any game data is
present. If the data download succeeds and scripts download fails, the next
launch skips the retry entirely. The source itself notes that data-only installs
cannot use the modern script-dependent menu paths.

**Required:** define a safe script reload or require a restart after updating,
and check for missing/incomplete scripts independently of game-data presence.

## Publication steps — expected to be pending

These observations are not counted as implementation defects. The user confirmed
that the new work has not been pushed or published yet.

### Include the candidate files and scripts revision in the release checkout

`Source/ScriptingEngine.cpp:27` includes `JitScripting.hpp`, but both
`Source/JitScripting.hpp` and `Source/JitScripting.cpp` are untracked. Compiling
the older Git-exported source reproduced MSVC C1083. The candidate's local build
passes; repeat CI validation once its files are committed.

Both `Run/Data/installed.json` and `Run/Scripts/installed.json` are also untracked
in their owning repositories. The release workflow copies a recursive checkout;
it neither generates nor validates those records (`.github/workflows/release.yml:172`).
They will not be in the tagged release as currently committed.

The data repository pins scripts `becac84`, ten commits behind working HEAD
`486f0bc`. At seed `3156408432`, profile `grammar_ice`, the pinned scripts fail
with `rendered_tree_tiles_too_low:463/484` and
`live_structure_water_clearance_overlap:0/3/3`. The copied working-tree scripts
pass the same smoke test with the same executable and tracked demo data.

**Required:** include the JIT sources and manifests in their owning repositories,
record the intended scripts commit in the data repository, then record the data
commit in the parent. Repeat the tests on that exact recursive checkout.

### Publish the new data and scripts assets, then validate public downloads

Using the production HTTP client and `QueryLatest`:

- `https://api.github.com/repos/OpenFodder/scripts/releases/latest` returns 404.
- The data endpoint returns tag `1.8.0`, published 2024-02-09, with an empty
  `assets` array. GitHub's automatic source archives are not attached ZIP assets.

`Source/Setup/DataRelease.cpp:130` requires an attached ZIP;
`Source/Setup/ColdStart.cpp:102` and `Source/Setup/UpdateChecker.cpp:128` depend on
these lookups. The new data/scripts releases have not been published yet, so
these responses are expected. Real HTTP installation was tested independently
using loopback fixtures; public end-to-end validation must follow publication.

**Required:** publish compatible ZIP + `compat.json` assets before enabling the
engine release. Validate the actual archives, not just repository files.
Scripts must extract directly to `Scripts/Common`, `Scripts/MapGen`, etc.; a
`scripts-v1/` wrapper currently creates an unusable nested installation.
Confirm the data archive's intended root against the target `Data/` directory
and ensure fresh-install campaign/about resources are supplied as required.

## Additional release coverage still needed

- A clean Windows machine without development tools: the audited binary imports
  `MSVCP140.dll`, `VCRUNTIME140.dll`, and `VCRUNTIME140_1.dll`. The ZIP workflow
  copies only the engine and SDL DLLs; verify redistributable installation or
  distribution. This host already has the runtime, so its launch is insufficient.
- A clean Linux installation: the workflow builds SDL into `/usr/local` but
  archives only the executable and runtime data. Verify the resulting dynamic
  dependencies on the supported target distributions. No Linux execution was
  possible in this Windows audit. The Linux workflow also fetches SDL_mixer's
  moving default branch rather than the Windows-pinned revision.
- Interactive cold-start, About/update, cancellation, and relaunch on supported
  platforms; custom resource paths; read-only portable installs; two processes
  updating simultaneously; recovery after process termination.
- Broader gameplay, multiplayer, audio/video, and seed coverage. One map-generation
  smoke test is not a gameplay sign-off.

The isolated demo-only tree could generate the map, but the developer PNG
renderer could not locate tiles in that tree's empty `Data/Amiga` folder. Rendering
passed using the development checkout's extracted Amiga tiles. This does not
establish that the diagnostic renderer works from the downloadable demo package.

## Reproduction and retained results

See [the check suite instructions](../../Tests/SetupRelease/README.md).

- [Fixture results](../../build/release-audit/results.json)
- [Real HTTP integration results](../../build/release-audit/http-results.json)
- [Live endpoint observations](../../build/release-audit/live-releases.json)
- [Exact checkout inventory](../../build/release-audit/checkout/snapshot.json)
- [Clean compile failure](../../build/release-audit/clean-build.log)
- [Working-tree smoke log](../../build/release-audit/current-smoke.log)
- [Startup compatibility probe](../../build/release-audit/startup-gate.log)
- [Pinned-script map failure](../../build/release-audit/checkout/Run/mapgen_failure_3156408432.json)
- [Successful map and input hashes](../../build/release-audit/current-ice.mapgen.json)
- [Rendered map](../../build/release-audit/current-ice.tiles.png)

`build/release-audit/` is a local, ignored artifact directory. Preserve its results
externally if needed for release sign-off. The test sources and this report can
be reviewed and committed independently of the production fixes.
