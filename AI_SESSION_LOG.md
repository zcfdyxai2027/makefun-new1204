# AI Session Log — makefun-new1204

## Task
Rebuild the 4 December 2026 world-news infographic (`news-image-20261204`) as a
clean, deterministic Python + Pillow entry for the make.fun bounty relay.
A visual prototype (print-magazine style, 2x supersampled, six illustrated
cards) was provided as reference; the prototype file was read for architecture,
never copied.

## Process
1. **Round 1** — Read the reference implementation end to end (supersampling
   pipeline, palette, card/illustration architecture, deterministic save path).
   Wrote `requirements.txt` (`Pillow>=10.0.0`) and the MIT `LICENSE`.
2. **Round 2** — Authored `main.py` from scratch in this session: own module
   layout (config / font subsystem / text metrics / `Canvas` primitive layer /
   six illustration functions / card specs / card renderer / page renderer /
   deterministic save + CLI). Rendered the first image successfully
   (339,391 bytes).
3. **Round 3** — Inspected the output image and found a real bug introduced
   during the rewrite: cards 2–6 declared their boxes as `(x0, y0, x1, y1)`
   instead of the spec's `(x, y, w, h)`, so five cards ballooned past the page
   bottom and the paper gaps between cards vanished. First real `Edit` pass:
   corrected all five boxes and added a hard assertion that every card box lies
   inside the 1024x1024 page (the exact guard that would have caught this).
   Re-rendered; spare-space report returned to sane values (5.5–28.5 px).
4. **Round 4** — Second real `Edit` pass: hardened the deterministic save into
   an encode-in-memory -> assert size/mode/<1 MiB -> single atomic write
   pipeline (`io.BytesIO`, empty `PngImagePlugin.PngInfo()`), documented the
   determinism rationale, and added a determinism epilog to the CLI parser.
   Ran twice (`out1.png`, `out2.png`): SHA-256 identical, `cmp -s` clean.
5. **Round 5** — Wrote `README.md` (three live badges verbatim) and filled in
   the measured SHA-256 and run command via `Edit`; wrote `makefun-run.json`.
6. **Round 6** — Wrote `RUN_LOG.txt` and this log; removed temporary artifacts
   (`out1.png`, any `__pycache__`).

## Honest notes
- The layout bug in Round 3 was introduced by me during the rewrite and caught
  by the required image inspection step — it is documented here rather than
  hidden.
- News content follows the content baseline established by the relay prototype;
  the headline set, figures (7 conditions, 148/193, day 49) and source lines
  reproduce that baseline faithfully.
- Web search was unavailable in this session (auth required), so no independent
  online fact-check of the headlines was possible; nothing was invented beyond
  the provided baseline.

## Red lines honoured
- No copying of the prototype file; all code written and revised in-session.
- No network calls, no plaintext secrets, no intranet addresses, no hand-written
  `[REDACTED]` placeholders.
- No GitHub repository created, no submission performed to make.fun from here.
