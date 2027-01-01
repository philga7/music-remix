# Music Remix

A local app that remixes your own songs. It runs on your Mac and opens in your browser.

When it is finished it will split a song into stems, lay a synthesized disco or house
four-on-the-floor groove under them (120 BPM by default), and mix tracks into beat-matched sets.
Today it has only the foundation: the guards, the Ledger styling and a local placeholder page.
What comes next is in [ROADMAP.md](ROADMAP.md).

## What it is for

- **Private listening of music you own.** It does not fetch or stream music, and it has nothing for sharing what it makes.
- **Your computer only.** The page is served on `127.0.0.1`, and the server refuses to start on any other network address.
- **No external services.** It needs no account, API key or cloud service to run. Installing it downloads
  packages and, once stem splitting exists, the model weights.

Audio, stems, exports and model weights are never committed to this repository.

## Run it

You need [uv](https://docs.astral.sh/uv/) and Node 22 or later. uv installs Python 3.12 for you.

```bash
uv sync                          # Python dependencies
npm ci && npm ci --prefix web    # release tooling and the page
npm run build --prefix web       # build the page
uv run music-remix               # http://127.0.0.1:8765
```

The port can be changed with `--port`, `MUSIC_REMIX_PORT`, or `port` under `[server]` in a
`music-remix.toml` file. The host accepts loopback addresses only.

## Check your work

```bash
scripts/check.sh                 # everything CI runs
```

| Guard | What it stops | Run it alone |
|---|---|---|
| Content | Audio (even renamed), model weights, and files over 1 MB that are not approved fonts or images | `uv run python -m guards.content` |
| Secrets | Keys and tokens in the git history or the current files | `scripts/scan-secrets.sh` |
| Licenses | GPL, AGPL and LGPL dependencies, unknown licenses, and a deny-list | `uv run python -m guards.licenses` |
| Ledger | Changes to the pinned styling, and colors, fonts or radii that are not Ledger tokens | `uv run python -m guards.ledger` |

## Layout

| Path | What it holds |
|---|---|
| `src/music_remix/` | The Python app and local server |
| `web/` | The page (Svelte and TypeScript, built by Vite into static files) |
| `design/ledger/` | Ledger styling, pinned from informed-news. Do not edit it here |
| `guards/` | The checks CI runs on every pull request |
| `tests/` | Tests, and the generator for test audio |
| `docs/decisions/` | One dated file per decision, indexed in [DECISIONS.md](DECISIONS.md) |

## License

Proprietary. See [LICENSE](LICENSE). Third-party packages are listed in [THIRD_PARTY.md](THIRD_PARTY.md).
