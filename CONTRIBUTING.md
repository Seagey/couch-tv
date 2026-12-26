# Contributing to couch-tv

Thanks for helping with couch-tv.

## Before you start

- **Ask first for big changes.** Open an issue before moving files, reshaping the README, or changing how releases work.
- **Keep pull requests small.** One topic per PR makes review fast and easy.
- **Setting up with an AI agent?** Read [AGENTS.md](AGENTS.md) first rather than inventing setup steps.

## Pull request workflow

1. Fork `Seagey/couch-tv` on GitHub and clone your fork.
2. Add `upstream` and branch from `upstream/main`:

```bash
git remote add upstream https://github.com/Seagey/couch-tv.git
git fetch upstream
git switch -c my-branch upstream/main
```

3. Make your change, keep existing docs/credits/anchors intact, and run the relevant tests before pushing:

```bash
python3 -m unittest tests/test_docs_permissions.py tests/test_release_script.py
node tests/test_data_credits.js
```

4. Push to your fork and open a pull request against `Seagey/couch-tv` (`main`), explaining what changed and why.

## Reporting a TV that works or fails

Open an issue with:
- TV or box brand, model, and OS/Android version
- How you set it up (Couch TV Setup, option A/B/C, or platform doc)
- What worked or where it stopped (and any compatibility report from Couch TV Setup, if you have one)

## Security issues

Please do not open a public issue for security vulnerabilities. Follow [SECURITY.md](SECURITY.md).
