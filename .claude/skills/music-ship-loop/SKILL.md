---
name: music-ship-loop
description: >-
  Ship one Music Remix ticket (MUSIC-<n>) from Jira to an open pull request in philga7/music-remix:
  read the ticket, choose TDD or SDD, write the failing test first, get CI green with the run linked, tick the
  test plan and propose follow-ups. Use when starting, continuing or finishing a MUSIC ticket, or when Phil says
  /music-ship-loop MUSIC-<n>. Never merges on its own.
---

# Music ship loop

One ticket in, one pull request out. Phil merges.

## Guardrails

These hold for every ticket. If a ticket asks for one of them to be broken, stop and ask Phil.

- **No fetching or streaming music** from any service. The app works on files Phil already owns.
- **No sharing output.** No upload, publish, export-to-service or public link.
- **No committed audio or model weights**, in any form, including renamed, zipped or as test fixtures. Tests generate their audio
  with `tests/support/audio.py`.
- **Localhost only.** The server binds to loopback and refuses anything else.
- **Ledger styling only.** Use the tokens in `design/ledger/`. Never edit that folder by hand.
- **Only this repository.** Never push to, edit or open anything in another one. informed-news is read-only,
  even when re-pinning Ledger.
- **No song titles, library paths or secrets** in code, tests, commits, screenshots or pull requests.
- **Never weaken a guard to get green.** Changing what a guard allows needs Phil's yes.

## Jira

Site `https://informedcrew.atlassian.net`, cloudId `ebcd227d-1f6d-4a54-a6d7-cfe70e377a50`, project **MUSIC** only.

## Loop

### 1. Read

1. Use the ticket Phil named. If he named none, take the next one in `ROADMAP.md` and confirm it in Jira. Jira wins.
2. Read the ticket **and its comments**. If they disagree with the prompt, stop and ask.
3. Ask Phil about every design decision that is not settled, all at once, with a recommendation for each. Do not write
   code until he answers.
4. Move the ticket to In Progress.

### 2. Choose the approach

State it as `MUSIC-<n> → TDD or SDD → one-line reason`.

- **TDD** when the ticket is small: one module, no new dependency or public interface, about three tasks or fewer.
- **SDD** otherwise: write a short spec in `docs/decisions/` first, then build it test-first. Have a fresh reviewer read the
  whole branch before the pull request opens.
- An `Approach:` line in the ticket or prompt wins.

### 3. Build

1. Branch from the latest `main`. Never commit to `main`.
2. Write the failing test first and **see it fail for the right reason**. Keep that output for the pull request.
3. Make it pass with the least code that does the job.
4. Tests never download weights and never use the network.
5. A new dependency needs a license the guard accepts. Run `uv run python -m guards.licenses --write` to update
   `THIRD_PARTY.md`.
6. Run `scripts/check.sh` after the last edit.

### 4. Write it down

In the same pull request:

- `ROADMAP.md`: the ticket's status.
- `docs/decisions/YYYY-MM-DD-<slug>.md` for anything Phil decided, with a row in `DECISIONS.md`.
- `README.md` when what the app does or how to run it changed.
- Leave `CHANGELOG.md` to semantic-release.

### 5. Open the pull request

- **One Conventional Commit per ticket**, with the key in the scope: `feat(MUSIC-<n>): …`. The pull request title is the same
  line, because it becomes the commit on `main` and sets the version: `feat` is a minor release, `fix` and `perf` are patch
  releases, `!` is a minor release while the app is at 0.x, and the other types release nothing.
- **Body:** summary, Phil's decisions, the test plan, how each test failed first, the CI run link, screenshots at 390 and
  1280 wide when the page changed, and proposed follow-ups.
- **Every test-plan item is ticked, with evidence.** Tick CI only once the run is green and linked. If an item cannot be
  ticked, say why and leave it open.
- If the diff is too big to review well, say so and propose a split before going on.

### 6. Follow-ups

List discovered work in the pull request body as proposals (type, one line, why), or write "None". **Never file them.** Phil does, or
says to.

### 7. Stop

Wait for Phil. This skill **never merges**. If Phil explicitly asks for a merge, that is a separate instruction: the required checks
must be green with the run linked, and no rule may be bypassed. After his merge, move the ticket to Done.
