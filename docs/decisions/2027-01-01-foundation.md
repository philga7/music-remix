# Foundation: stack and guards (MUSIC-1)

**Date:** 2027-01-01 (agreed on the evening of December 31, 2026, New York time)
**Approach:** SDD. This file is the spec. Each guard had a failing test before it existed.

## What Phil decided

| Question | Decision |
|---|---|
| Python | 3.12, managed with uv |
| Web server | FastAPI, run by uvicorn |
| Frontend | TypeScript built with Vite into static files that the Python server serves, in the same UI framework as informed-news if it fits |
| semantic-release | On Node, as in informed-news |
| informedcrew website | A design reference only. The app never calls it |

## What followed from those

- **Svelte 5, without SvelteKit.** informed-news uses Svelte 5 inside SvelteKit. Svelte fits, so its components
  can be carried over. SvelteKit's server and routing are left out, because the Python server does that job.
- **Python 3.12 works for what is planned.** On January 1, 2027 demucs-mlx, PyTorch, demucs, librosa and the
  Signalsmith Stretch binding all resolved on 3.12. librosa 1.1 needs Python 3.13, so 3.12 gets librosa 1.0.1.
- **npm for the page and the release tooling.** semantic-release needs Node anyway, so Bun would be a second tool for no gain.
- **Release numbering** copies informed-news: a breaking change raises the minor number while the app is at 0.x.
  semantic-release calls the very first release 1.0.0 unless a tag exists. Phil chose to start at 0.1.0, so the first
  commit is tagged `v0.0.0`.

## Still to decide, before the library and remix tickets

librosa requires `soxr`, and the PyTorch `demucs` package requires `lameenc`. Both are LGPL, so the license
guard will reject them as soon as they are added. librosa also requires `soundfile`, which says it is BSD but ships the LGPL
library libsndfile inside, so the guard will not notice that one. demucs-mlx needs none of them. Nothing in MUSIC-1
uses them.

*Corrected in MUSIC-2: demucs-mlx does ask for an LGPL package, `mlx-audio-io`, which is left out. See
[Stem splitting on a Mac](2027-01-01-stem-splitting.md).*

## Spec

**Guards.** Each runs locally and in CI, prints every problem it finds, and exits nonzero on any.

1. *Content.* Looks at every tracked file, every new file git does not ignore, and every file added by any commit in
   the pull request, so a file added and then deleted is still caught. Looks inside zip, tar, gzip, bzip2 and xz. Rejects audio by extension or by its first bytes, model weights by
   extension or by their first bytes, and anything over 1 MB unless its path and sha256 are in
   `guards/large-files.toml`. Only fonts and images can be listed there.
2. *Secrets.* gitleaks (MIT), pinned by version and checksum, over the whole git history and the current files.
3. *Licenses.* Reads both npm lockfiles and `uv.lock`. Rejects GPL, AGPL and LGPL, the deny-list, and
   any license it does not recognize as permissive, until someone looks it up. `A OR B` passes if either side does; `A AND B` needs both. Checks that
   `THIRD_PARTY.md` is current.
4. *Ledger.* Every file in `design/ledger/` matches its sha256 in `SOURCE.json`, with none missing or extra.
   App styles use only Ledger colors, fonts and radii, with no shadows, gradients or remote files. Styles
   worked out while the page runs cannot be checked.

**Ledger pin.** Fonts and their license are byte-for-byte copies. `tokens.css` and `LEDGER.md` are written from the
live informed-news styles, and `SOURCE.json` records the source files and their hashes.

**Server.** Binds to `127.0.0.1` unless told otherwise, and accepts only loopback addresses from the command line,
the environment or `music-remix.toml`. It also refuses requests that did not arrive on loopback or whose Host header names
another site, which stops other web pages from reaching it through DNS tricks.

**Test audio.** Generated at test time with the standard library into a temp directory, and identical on every run.
A test that connects beyond loopback fails.

**Out of scope.** Any audio feature, and any deploy.
