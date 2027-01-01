# Stem splitting on a Mac (MUSIC-2)

**Date:** 2027-01-01
**Approach:** SDD. This file is the spec. Each guard and behavior had a failing test before it existed.

## What Phil decided

| Question | Decision |
|---|---|
| First platform | macOS on Apple Silicon. Mac-only parts stay replaceable, but nothing else is supported yet |
| How CI tests splitting | A job on GitHub's Mac runner. It is free while the repository is public; if it goes private, Mac minutes count against the plan |
| Where stems live | `~/Library/Application Support/Music Remix/`, outside the repository. Changeable in `music-remix.toml` |
| Stem format | 24-bit WAV at 44.1 kHz. Lossless, no extra package, about 250 MB for a 4-minute song |
| How a song gets in | A file picker in the page. The app keeps the stems and the file name, and deletes its temporary copy of the song. The original is never touched |
| Model weights | `htdemucs`, for private listening only. Its author says the MIT license does not cover the weights and that they are provided "only for scientific purposes" ([demucs issue 327](https://github.com/facebookresearch/demucs/issues/327)). The MIT label on the converted copy does not change that |

## Correction to the foundation note

The foundation note says demucs-mlx needs no LGPL package. That is wrong. demucs-mlx 1.6.1 requires `mlx-audio-io`, whose
Mac wheel has LAME compiled in and ships libsoxr. Both are LGPL, and its metadata says only MIT.

demucs-mlx uses it only to read, write and resample files. `Separator.separate_tensor()` takes an array and never
imports it. So uv leaves it out (`exclude-dependencies`), and this app reads and writes files itself.

## Spec

**License guard.** `mlx-audio-io` and `soundfile` join the deny-list. A new check looks inside every installed package for
GNU license texts, known copyleft library files, and LAME, libsoxr, libsndfile or FFmpeg compiled into another binary. A
license that only mentions the GNU licenses, as MPL 2.0 does, passes. The engine is installed on Apple Silicon only, so
its licenses are also written in `guards/license-policy.toml`, and a Mac test checks that they match the packages.

**Platform parts.** Two small interfaces in `platforms.py`, which pass files and not arrays, so that nothing outside
`music_remix/macos/` needs numpy:

- A *reader* turns any song into a 44.1 kHz stereo 24-bit WAV. On a Mac it runs `/usr/bin/afconvert` with a fixed argument
  list and no shell. A file is judged by whether it converts, not by its name. A FLAC or M4A with its end missing is
  refused. A WAV, AIFF or MP3 cut short is split as far as it goes, because nothing in it reliably says so.
- An *engine* turns that WAV into `drums.wav`, `bass.wav`, `other.wav` and `vocals.wav`. On a Mac it is demucs-mlx.

On any other computer the app runs, and says that splitting needs a Mac with Apple Silicon.

**Weights.** `uv run music-remix setup` downloads them through demucs-mlx's own downloader, which checks a built-in SHA-256
before keeping anything. Running it again does nothing when the files are good. The app itself sets
`DEMUCS_MLX_NO_DOWNLOAD=1` and never loads a model unless both files are there.

**Splitting.** One worker, one song at a time; a second song is refused until the first is done. The model stays loaded.
MLX's buffer cache is capped. Songs over 20 minutes are refused (`max_minutes`), and so is a split the disk has no room
for. Stems are written to a temporary folder that is renamed when all four are done, and leftovers are deleted at the next
start. The stems folder may already hold other files, so the app deletes only folders it named itself. A lock file lets
one copy of the app split into a folder at a time. If a stem would clip, all four are scaled by the same amount.

**API.** Ids are generated. File names never appear in a URL or a path.

| Request | Does |
|---|---|
| `GET /api/splits` | Whether splitting can run, the current or last job, and the earlier splits |
| `POST /api/splits` | Starts a split. The body is the song, streamed to disk, at most 1 GB. `X-Song-Name` is its percent-encoded name |
| `GET /api/splits/{id}/{stem}.wav` | Plays a stem, with seeking |
| `DELETE /api/splits/{id}` | Deletes a split |

Any request that is not a read must carry an `Origin` equal to this app's own address. A browser always sends it, and another
website cannot fake it.

**Page.** A file picker, a status line with the elapsed time (demucs-mlx reports no progress, so there is no percentage),
four players for each split, and a list of earlier splits. Deleting asks first.

**CI.** A `macos-15` job installs the locked packages, runs the license guard and runs the tests marked `mac`, with a tiny
random model that proves the wiring and not the sound. macOS has no MP3 encoder, so MP3 is checked on Phil's Mac only.

## For the later tempo and key ticket

Skip librosa: it requires soxr (LGPL) and soundfile (ships LGPL libsndfile). Write a small tempo and key detector on numpy,
test it against the generated click tracks and tonal loops, and let Phil correct a wrong result in the page. Its accuracy
on real songs is unproven until he tries it.

## Out of scope

Other platforms, tempo and key, a song library, the groove, mixing, export, sharing, and the six-stem and fine-tuned models.
