# Ledger

Ledger is the look of informed-news: a dark, flat, dense page with thin lines and monospaced controls.
This folder is a pinned, read-only copy. `SOURCE.json` says exactly where it came from. To change Ledger,
change it in informed-news and pin it again. Never edit it here, and never edit informed-news from this repository.

## Rules

1. Use only the tokens in `tokens.css` for colors, fonts and corners. CI rejects anything else it can read, which is
   CSS and the values written in Svelte, HTML, TypeScript and Python files. It cannot see a style worked out while the
   page runs, so keep styling in CSS.
2. Surfaces are flat: no shadows, no gradients. Separate things with 1px lines.
3. Text is Geist. Buttons, labels, numbers, times and status lines are Geist Mono.
4. Color means something. Blue is a link or the main action, amber is waiting or a warning, green is fine, red is failed.
   Everything else is a shade of gray.
5. On a phone (under 40rem wide) every button and field is at least 44px tall.
6. Focus is a 2px blue outline, 2px away from the control.

## Tokens

| Token | Value | Use |
|---|---|---|
| `--ledger-bg` | `#0a0a0b` | The page, and the inside of fields |
| `--ledger-panel` | `#111113` | Panels |
| `--ledger-raised` | `#1d1d21` | A pressed filter, and the lines between rows in a panel |
| `--ledger-line` | `#242428` | Panel borders and section rules |
| `--ledger-field-line` | `#34343a` | Field borders and key hints |
| `--ledger-control-line` | `#3f3f46` | Button borders |
| `--ledger-text` | `#ededed` | Text |
| `--ledger-secondary` | `#a1a1aa` | Introductions, notes and status lines |
| `--ledger-muted` | `#8b8b93` | Labels and links that are not current |
| `--ledger-blue` | `#8fb3ff` | Links, main action, focus |
| `--ledger-amber` | `#e5a53d` | Running, waiting, warning |
| `--ledger-green` | `#3fcf8e` | Working |
| `--ledger-red` | `#f87171` | Failed |
| `--radius-sm` | 4px | Key hints and small chips |
| `--radius-md` | 6px | Buttons and fields |
| `--radius-lg` | 8px | Phone-size buttons |
| `--radius-xl` | 10px | Panels |
| `--font-sans`, `--font-mono` | Geist, Geist Mono | See rule 3 |

## Components

- **Page.** `--ledger-bg`, 15px text at 1.45 line height, padding 1.25rem 1.5rem 3rem (1rem 0.9rem 2.5rem on a phone).
- **Header.** App name in mono, 0.8125rem, weight 600. Links beside it at 0.8125rem in `--ledger-muted`, the current one in
  `--ledger-text`. A 1px line below.
- **Page title.** 1.25rem, weight 600, letter spacing -0.01em.
- **Panel.** `--ledger-panel`, 1px `--ledger-line` border, `--radius-xl`, padding 0.9rem 1rem.
- **Panel label.** Mono, 0.7rem, letter spacing 0.08em, `--ledger-muted`.
- **Row.** Rows in a panel are separated by a 1px `--ledger-raised` line.
- **Button.** Mono, 0.75rem, clear background, 1px `--ledger-control-line` border, `--radius-md`, at least 2rem tall.
  The main action has a blue border and blue text. Disabled is 45% opacity.
- **Field.** `--ledger-bg`, 1px `--ledger-field-line` border, `--radius-md`, at least 2.4rem tall, with a mono label above.
- **Status line.** Mono, 0.75rem, `--ledger-secondary`. State is given in words, with color as a second cue.

## Where this differs from the live site

informed-news also has a few one-off values: near-duplicate grays, 5px and 7px corners, fully round pills and dots, a glow on
one chart and 2px inset row markers. They are left out on purpose, so this pin has one value for each job.
