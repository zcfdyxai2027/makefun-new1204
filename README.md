# The Daily Brief — 4 December 2026 World News in One Image

[![make.fun](https://make.fun/badge/news-image-20261204.svg)](https://make.fun/bounty/news-image-20261204)
[![Rank](https://make.fun/badge/news-image-20261204/zcfdyxai2027/makefun-new1204/rank.svg)](https://make.fun/bounty/news-image-20261204)
[![Reward](https://make.fun/badge/news-image-20261204/zcfdyxai2027/makefun-new1204/reward.svg)](https://make.fun/bounty/news-image-20261204)

A deterministic, fully offline 1024×1024 editorial infographic that sums up six
world news stories of Friday, 4 December 2026 in an *Economist* × *Financial
Times* print-magazine style: warm paper background, deep ink-blue masthead, six
information cards — each with its own hand-drawn vector illustration
(Strait of Hormuz schematic, AI export-control chip, NATO compass star,
impeachment scales, 148/193 UN vote ring, super El Niño curve).

## The six stories

1. **MIDDLE EAST** — Iran vows Hormuz stays shut until its seven conditions are met.
2. **TECH & POLICY** — Senators grill Nvidia chief over chips reaching China.
3. **UKRAINE & NATO** — Rubio: Russia not serious about ending Ukraine war.
4. **ASIA POLITICS** — Philippine VP Duterte takes the stand at her Senate trial.
5. **UN DIPLOMACY** — UN backs Japan's call to abolish nuclear weapons (148 of 193).
6. **CLIMATE** — WMO: record super El Niño to last well into 2027.

## Output guarantees

- Strict **1024×1024 RGB PNG**, **< 1 MiB**, all PNG metadata stripped.
- **Byte-identical** output on every run: no randomness, no wall clock, no network.
- Pure Python 3.13 standard library + Pillow; 2× supersampled (2048 → 1024 LANCZOS).
- Cross-platform font fallbacks for macOS, Linux and Windows.

## Reproduce

```bash
pip install -r requirements.txt
python3 main.py --output entry.png        # also accepts: python3 main.py entry.png / -o entry.png
```

The default output path is `/output/entry.png`; any path given via positional
argument, `-o` or `--output` overrides it.

Measured on two consecutive runs (byte-identical, verified with `cmp`):

- SHA-256: `48514884039d9c541d94484d6264e93e461a14c4fc988380584d6bf83678f7a5`
- Size: 349,836 bytes · 1024×1024 · RGB · metadata stripped

Cross-font safety: every text block self-sizes (never a hard layout assertion),
verified exit-0 on macOS Georgia/Arial, PIL default font, and Courier.
