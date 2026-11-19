# Showreel — "Built in 92 Days"

A 99-second pitching reel for the workshop portfolio: 57 projects shipped
between 2026-06-22 and 2026-09-22, including 9 Android APKs.

Everything in it is generated — no stock footage, no licensed music, nothing
fabricated. Every figure is read off the real artifacts (APK byte counts from
disk, package IDs from `aapt2 dump badging`, dates from file mtimes).

## Output

| File | Size | Use |
|---|---|---|
| `showreel.mp4` | 137 MB | Master. 1920×1080, 30fps, H.264 CRF 18, AAC 192k. |
| `showreel_web.mp4` | 36 MB | Compressed for email, LinkedIn, messaging. Same picture. |
| `showreel_silent.mp4` | — | Intermediate, removed after muxing. |

## Structure

| Time | Scene |
|---|---|
| 0:00 | Cold open — `./gradlew :app:assembleDebug` types out, `BUILD SUCCESSFUL`, vermilion wipe into the title |
| 0:06 | The constraint — 92 days, 1 laptop, 7.5 GB RAM, 0 swap |
| 0:12 | Android release roll — 9 APKs with their real launcher icons, bars scaled to real byte counts, running total |
| 0:34 | Shipping cadence — projects per month, 6 → 17 → 29 → 3 |
| 0:48 | Screenshot gallery — 10 real captures, one every 1.7s |
| 1:05 | Catalogue flood — all 57 entries in 8 category blocks |
| 1:25 | Logo wall — all 17 marks assembling |
| 1:32 | Stats slam — 9 APKs / 559 MB / 57 projects |
| 1:36 | End card |

## Rebuilding

```bash
/usr/bin/python3 build_assets.py         # logos  -> assets/logos/ (run once)
/usr/bin/python3 render_reel.py          # picture -> showreel_silent.mp4 (~3 min)
/usr/bin/python3 render_audio.py         # score   -> reel_audio.wav
ffmpeg -y -i showreel_silent.mp4 -i reel_audio.wav \
       -c:v copy -c:a aac -b:a 192k -shortest showreel.mp4
```

Use `/usr/bin/python3`, not the Homebrew one — PIL and numpy live in the system
Python on this machine. `render_reel.py --preview 200` renders just the opening
for a fast look.

## Design

Same riso print-shop identity as the manifest page: ink `#101820` ground,
vermilion `#E8410A` accent, riso blue `#6C8CFF` for data, paper `#E9EAE5` text,
with chunky quarter-resolution grain over every frame.

Type is Archivo Black for display and IBM Plex Mono for every real datum
(package IDs, byte counts, dates) — the TTFs sit next to the scripts. Archivo
Black's Google build is Latin-only, so `font()` falls through a chain to
DejaVu and Droid Sans Fallback for the Vietnamese and CJK titles.

The score is synthesized in numpy at 120 BPM — kick, sub bass, harmonic-stacked
arpeggio, pads and noise impacts — arranged against the same scene boundaries
the picture cuts on. Royalty-free by construction.


## Assets

`build_assets.py` collects the logos from the repos themselves:

- **Android adaptive icons** (PageVoice, TapRead, Wall Scanner) are VectorDrawable
  XML. The script converts them to SVG — Android path data *is* SVG path syntax —
  rasterises with `rsvg-convert`, then crops to the 72/108dp safe zone and rounds
  the corners the way a launcher would.
- **Plain PNG icons** (Family Library, SignalWatch, Math Art, Screen Recorder,
  WD Data Recovery, Obsidian Gambit, Bài Ma Thuật, Han Reader, gdrive-accel,
  Scroll Snippet) are letterboxed onto matching tiles.
- **Four apps never had artwork** — OCR Scanner, Bookshelf Scanner, Phone
  Projector, File Searcher — so they get monogram tiles in the reel's palette.
  File Searcher is in that group deliberately: its launcher icon is an
  unmodified copy of Wall Scanner's magnet mark, and showing the same logo
  twice would read as a mistake. The reel says so on screen: "thirteen pulled
  from their own repos, four drawn to fill the gaps".

`assets/shots/` holds ten real screenshots. Six were captured headlessly
(`google-chrome --headless=new --screenshot`) against a loopback-only
`http.server`, which is needed because ES modules do not load over `file://`.
The rest were already in their repos. Nothing was staged or mocked up.

Not captured: the Android apps (would need the phone or an emulator, and the
emulator only survives a few minutes on this machine) and the Godot games
(would need launching on the real desktop).
