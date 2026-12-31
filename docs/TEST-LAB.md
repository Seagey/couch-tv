# Couch TV compatibility lab

The lab connects existing Couch TV tests, official Android TV virtual devices,
and small reports from owners. It is not a new TV operating system or a promise
that every TV works.

## For someone helping test their TV

In Couch TV Setup, connect to the TV using its normal permission steps. Connecting
may ask you to allow this computer on the TV; saving a report never starts pairing
by itself.

On the plan screen choose **Save a compatibility report without installing
anything**, or after setup choose **More, Compatibility report**.

1. Read the explanation.
2. Press **Read the TV details**.
3. Open **Everything that will be saved** and check it.
4. Press **Save report**. The file stays on your computer.
5. Attach it yourself if you want to share it. No Couch TV account is needed.

This first collector uses an already connected Android TV, Google TV, or Fire OS
TV. It does not collect native Samsung, LG, Roku, or Apple TV reports yet.

It reads named model/system/browser/version and display/memory facts, including
the reported firmware build label (not the firmware contents). Each field
says whether it was observed, inferred, unknown, unavailable, or failed. A home
role command being available does not prove that the Home button works.

The export leaves out IP/MAC addresses, serials, Wi-Fi names, accounts, your app
list, viewing history, settings files, logs, screenshots, pairing keys and firmware images.
It does not press keys, change settings, benchmark, install, upload, or contact
Couch TV Studio. Existing account profiles and health reports are separate and
unchanged. Even a model/version report can identify an unusual setup in context:
check before sharing.

**Undo:** saving a report changes nothing on the TV. Delete the downloaded file
to remove that copy. Any debugging permission you previously granted is separate:
use Setup's existing **Switch debugging off** when you no longer need it.

## Developer setup

Use Python 3.11 or newer and the project's Node version requirements. Keep tools
inside your checkout where possible. Do not copy your real `config.json`, `.env`,
bridge data, device keys or accounts into test environments.

On Windows, use `.venv\Scripts\python.exe`; on macOS/Linux use `.venv/bin/python`.
After creating that virtual environment, install:

```text
python -m pip install --require-hashes -r setup-app/requirements.txt
python -m pip install -r bridge/requirements.txt -r tests/requirements.txt
npm --prefix tests ci
npm --prefix roku ci
```

Set `PLAYWRIGHT_BROWSERS_PATH` to an absolute path inside `build/playwright`, then:

```text
node tests/node_modules/playwright/cli.js install chromium
```

The Python and Node adapters use the same pinned Playwright version/browser.
Windows also uses the development-only psutil package to track owned subprocesses.
Nothing is installed by the lab command itself.

The repository's LF attributes keep source-based JS/CSS regressions consistent.
Existing Windows checkouts may still have CRLF files: use a fresh LF checkout
rather than weakening those tests or overwriting local changes. The runner sets
`TZ=UTC` for date-sensitive fixtures.

## Run the free local lane

From the repository root, using the virtual environment:

```text
python scripts/test-lab.py run --lane local --output build/test-lab/local-1
```

Use a new empty output directory for each run. `--timeout` sets the per-suite
deadline (default 600 seconds, maximum 3600).

The inventory is bounded to root `tests/test_*.py`, `test_*.js`, `test_*.mjs`,
and `setup-app/tests/test_*.py`. Python modules run separately so modules with
the same name and global state do not leak across suites. Device helpers,
stand-ins, debug scripts and emulator scripts are not discovered as local tests.

`results.json` is updated after each suite. It records revision, lane, per-suite
outcome, available Python test counts, and duration. Node's existing standalone
scripts do not provide a uniform assertion count: that number remains unknown,
not invented. Raw stdout/stderr is saved separately and **is not safe to publish**.
It can contain local paths or details produced by existing tests.

If a locked file or disk error prevents updating `results.json`, the run remains
blocked and prints an explicit error. When writable, `results.json.part` retains
the latest blocked checkpoint; do not mistake an older `results.json` for the
latest outcome.

| Outcome | Meaning |
|---|---|
| PASS | That suite completed without a reported required skip or missing dependency |
| FAIL | A test process failed |
| BLOCKED | A tool/input is missing, a required check skipped, no Python tests ran, a timeout occurred, or execution was interrupted |

A skipped test with exit code zero is still BLOCKED. Missing optional external
assets in an existing test are visible, not silently counted as coverage.
Exit codes are 0 for lane PASS, 1 for FAIL, and 2 for BLOCKED.

Some existing checks need other hosts or inputs: Windows symbolic-link permission,
Unix shell scripts, Mac application unpacking, or the separate Designer editor
file selected by `TVD_EDITOR`. Do not fabricate these inputs or suppress checks.
Baseline failures should be recorded separately from failures caused by a change.

## Official Android virtual-device lane

Install the official Android SDK/Java, accept the publisher's terms yourself, and
build the TV apps using the existing [build guide](SETUP.md). The lab neither
accepts licenses nor redistributes system images.

Create and start an official TV AVD through Android Studio or the supported
command-line tools installed on your host. Confirm TV profile/image/ABI support
in that SDK's catalog. Do not substitute a phone image or relabel an Android AVD
as Fire OS.

The current Setup harness allows local emulator serials `emulator-5554`,
`emulator-5556`, `emulator-5558`, `emulator-5560`, and `emulator-5590`.

```text
python scripts/test-lab.py run --lane android --serial emulator-5554 --home-apk dist/couch-tv-home.apk --ontv-apk dist/couch-tv-ontv.apk --output build/test-lab/android-1
```

Select an emulator explicitly. Both the serial and the target's QEMU identity
are checked before mutations. The phone endpoint is loopback-only. The runner
owns one temporary ADB forwarding port and removes only that port; it does not
stop a pre-existing AVD or shared ADB server.

This lane **changes the emulator**, including installing the supplied APKs,
setting its home, accepting test pairing dialogs, and driving its remote. Never
point it at a real TV. The local-APK Setup journey omits Wi-Fi listening and
release downloads. The on-TV journey returns a failing exit code when a check
fails. `android-runtime.json` records image/API and APK hashes, not a retail-TV
certification.

Choose images for distinct old-runtime, permission-boundary, and current-runtime
checks. Record the exact package/API/ABI, active WebView, code revision and APK
hashes. Unavailable historical images remain unavailable, never approximated as
an exact match.

The publisher catalog checked on 4 December 2026 lists Android TV API 25, 28 and 34
for `x86`, and API 36 for `x86_64` (other ABIs also exist). API 34 is not listed
as `android-tv;x86_64`; do not manufacture that package ID. The manual CI lane
uses API 25/x86 for the older Setup-supported runtime, API 34/x86 for the modern
permission boundary, and API 36/x86_64 for a current runtime. Listing availability
is not a successful emulator run. Recheck the [Android TV catalog](https://dl.google.com/android/repository/sys-img/android-tv/sys-img2-3.xml)
before expanding the matrix. None of these images reproduces Fire OS firmware.

## From an owner report to a regression

```text
python scripts/test-lab.py validate-report couch-tv-compatibility.json
```

This validates a bounded, versioned data format offline. It cannot run commands
inside a report, automatically import a TV, or certify OS support. Collection and
validation share one contract in Setup; no account or SDK is needed to validate.

Follow [fixture admission](../tests/fixtures/compatibility/README.md): a maintainer
reviews the source and uncertainty, then reduces the observation to a synthetic
case that exercises the real adapter/parser. Never commit the owner's file.

Example evidence table for a reviewed report:

| Model family | Reported OS/firmware | Code/artifact | Environment | Case | Result |
|---|---|---|---|---|---|
| Synthetic example | unknown | exact revision | fixture | permission refused | PASS |

Keep fixture, desktop-browser, official-image and real-TV observations separate.
Desktop CPU throttling is not a physical TV GPU measurement; a user-agent string
does not install an older browser engine.

## Full validation and PR readiness

A lane PASS is not full readiness. Before a PR, run `/validate` with the full
changed scope and the full repository inventory:

- Static checks, syntax, builds and diff hygiene.
- Root and Setup Python, JS/browser, Android/shared unit tests, remote build,
  Roku checks, native tvOS checks and desktop packaging on appropriate hosts.
- Failing/passing proof for new regressions.
- The actual Setup preview/download and official-image journeys on changed builds.
- Explicit real-device gaps when no owner authorized a named TV.

The local lane does not build APKs, package the desktop app, compile Roku or tvOS,
or run physical-device checks. Existing build/packaging workflows remain required.
The existing Build and Setup app workflows remain automatic PR checks, and the JS
tests workflow runs every `tests/test_*.js` on each PR. The
new compatibility lab workflow is manual-only while its full-suite baseline is
not green; it does not turn unrelated pull requests red. Its FAIL/BLOCKED results
remain visible when an operator runs it and must not be presented as coverage
that passed. Android jobs also need operator review of SDK terms and image
availability. Manual lab runs do not establish that the full suite is green
unless every required lane actually passes.

For interruption recovery record: step number, branch/base SHA, command, output
directory, completed suite count, first unresolved failure, and missing resources.
Do not delete successful evidence to make a run look green.

## Existing tools, and their limits

- [Android TV AVDs](https://developer.android.com/training/tv/get-started/create)
  run generic TV images, not every manufacturer's firmware.
- Samsung has a [TV Simulator](https://developer.samsung.com/smarttv/develop/getting-started/using-sdk/tv-simulator.html)
  and [TV Emulator](https://developer.samsung.com/smarttv/develop/getting-started/using-sdk/tv-emulator.html);
  both have documented platform/hardware gaps.
- LG has a [TV Simulator](https://webostv.developer.lge.com/develop/tools/simulator-introduction)
  and [older TV emulators](https://webostv.developer.lge.com/develop/tools/emulator-introduction).
  LG stopped providing TV emulators from webOS TV 22. webOS OSE is not commercial TV firmware.
- Apple has Xcode's tvOS Simulator. Roku's Cloud Emulator has restricted rollout
  and subscription terms; it is not the required free baseline.
- Suitest and HeadSpin offer commercial multi-platform real-device testing.
  Their inventory/access is not a guarantee of every model/version.

Manufacturer boot/wake policies, Home handling, CEC, retail app behavior, DRM and
performance still need selected genuine-device checks. REA can inspect authorized
packages or recordings when source/docs do not answer a question; its recorded
web environments do not create a TV kernel, firmware, drivers or secure hardware.
No firmware copying, rooting, credential extraction or DRM work belongs here.
