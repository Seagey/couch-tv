# Compatibility evidence is not firmware

These are minimized synthetic conditions for Couch TV's production adapters. They
are not recordings or complete models of the TVs named in the linked issues.
The Samsung issue establishes the false-success observation; the visibility
control is a synthetic contrast. The LG issue establishes an unavailable app list;
the test omits the native service bridge to exercise the existing fallback.

Run `node tests/test_samsung_app.js`, `node tests/test_lg_webos_apps.js`, and
the Setup compatibility-report tests. The developer lab includes them.

## Proposing a case

1. The owner previews and saves a minimal compatibility report and shares it
   manually. Never ask for credentials, firmware, raw logs, or their settings.
2. Validate it offline with `python scripts/test-lab.py validate-report report.json`.
   Valid data is not proof of OS support or of a reported root cause.
3. A maintainer reviews the observation, source, uncertainty and expected outcome.
4. Reduce it to synthetic values and one failing behavior. Exercise the real
   parser/adapter, not a second implementation of it.
5. Demonstrate that the regression detects a broken implementation.
6. Submit the minimized case and public evidence for review. Do not commit the
   owner's report, app inventory, identifiers, address, tokens, or screenshots.

Per-field unknown/refused/error cases for Android-family collection live in
`setup-app/tests/test_compatibility.py`. They deliberately do not model Fire OS
with an ordinary Android image.
