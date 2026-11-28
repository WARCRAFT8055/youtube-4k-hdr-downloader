# YT Downloader

Best available video (HDR preferred, capped at 4K by default) + the best
audio track actually offered, muxed into one `.mkv` with **no re-encode**
(`-c copy` under the hood — zero quality loss versus YouTube's own source
streams). Every download gets a sidecar `<name>.mediainfo.txt` read back
from the finished file with `ffprobe`, so you know exactly what was saved.

Four files, all in the same folder:
- `yt_downloader.py` — the engine. Also works standalone as a CLI.
- `yt_downloader_gui.py` — dark-themed desktop GUI on top of it.
- `run.sh` (macOS/Linux) / `run.bat` (Windows) — one-click setup + launch.
- `requirements.txt` — just `yt-dlp`.

## Fastest way to run it

**macOS/Linux:**
```bash
chmod +x run.sh   # only needed once
./run.sh
```
**Windows:** double-click `run.bat` (or run it from a terminal).

Either one checks Python/tkinter, installs `yt-dlp`, checks for `ffmpeg`
and a JS runtime, offers to install what's safely installable, and then
launches the GUI. Safe to re-run any time — every step skips itself if
already satisfied. (`run.bat` is hand-reviewed but, unlike everything else
in this project, not something I was able to actually execute-test — I
don't have a Windows/cmd.exe environment here. If it misbehaves, `python
yt_downloader_gui.py` directly is the fallback.)

## Before you get your hopes up: read this

**YouTube does not serve Dolby Vision or Dolby Atmos to anyone** — not to
this tool, not to the official app, not to any paid downloader. Its real
ceiling is:
- Video: HDR10 / HLG (static metadata) — no Dolby Vision, ever.
- Audio: up to 5.1 surround, and only for a small slice of licensed music
  content — no object-based Atmos, ever.

If your TV shows "Dolby Vision" or "Atmos" while watching YouTube, that's
your TV's own upscaling/upmixing kicking in on playback — not something
YouTube sent. Click "Fetch formats" (GUI) or run `--list` (CLI) any time
you want the ground truth on what a specific video actually offers — the
table shows plain labels ("5.1", "Stereo", "HDR10", "SDR"), not raw numbers
you'd have to interpret yourself.

## Setup (manual, if you'd rather not use run.sh/run.bat)

```bash
pip install -r requirements.txt
```

You also need, on your system PATH (not via pip):

| Tool  | Why | Install |
|---|---|---|
| **ffmpeg** | muxes video+audio, reads back real specs | `winget install ffmpeg` / `brew install ffmpeg` / `apt install ffmpeg` |
| **a JS runtime** | yt-dlp needs one to solve YouTube's player challenge (required since late 2025) | see below |
| **tkinter** (GUI only) | ships with Python on Windows/macOS installers; on Linux: `apt install python3-tk` | — |

On the JS runtime: yt-dlp supports **deno, node (≥22), quickjs, or bun
(≥1.2.11)**, in that priority order — deno is what it recommends (zero
extra config), but **this app auto-detects whichever of the four you
actually have installed and configures yt-dlp to use it automatically**.
You don't need to pass any extra flags yourself. The GUI's title bar shows
which one it found and is using. If you have none of them:
`winget install --id=DenoLand.Deno` / `brew install deno` /
`curl -fsSL https://deno.land/install.sh | sh`.

The GUI shows a warning banner on startup if anything's missing, rather
than silently producing a broken or low-quality file.

## Using the GUI

1. Paste a URL → **Fetch formats**. A small popup shows while it's
   working (this can take a few seconds — it's solving YouTube's player
   challenge, not stalling).
2. The table fills in with everything YouTube actually offers for that
   video. The **"Will download: …"** line above the Download button shows
   exactly what the app picked automatically (e.g. *"2160p HDR10 (av01) +
   5.1 (opus, 256 kbps)"*) — nothing downloads until you click Download.
3. Happy with the automatic pick? Click **Download**. Want something
   else? Click **Config…** to see every video and audio track as a plain
   list and choose manually — your choice is shown in the plan line
   before you commit. "Use auto (recommended)" reverts to the automatic
   pick at any time.
4. Changing "Max resolution" after a manual pick clears only the part of
   your choice that no longer fits the new cap (video or audio), not both.

## Using the CLI

```bash
python yt_downloader.py "https://www.youtube.com/watch?v=XXXXXXXXXXX"
python yt_downloader.py --list "https://www.youtube.com/watch?v=XXXXXXXXXXX"
python yt_downloader.py --max-height 0 "https://..."   # 0 = unlimited (up to 8K if offered)
python yt_downloader.py --cookies-from-browser chrome "https://..."   # if YouTube asks you to sign in
```
(The CLI always auto-picks best video+audio — the manual Config step is a
GUI-only feature, since "click to override" doesn't map cleanly onto a
non-interactive command.)

## Turning it into a double-clickable app (optional, beyond run.sh/run.bat)

If you want a single `.exe`/`.app` with no visible console/terminal window
at all:
```bash
pip install pyinstaller
pyinstaller --onefile --windowed --name "YT Downloader" yt_downloader_gui.py
```
`ffmpeg` and a JS runtime still need to be installed separately on
whatever machine runs it — PyInstaller bundles your Python code, not
system tools.

## What was actually verified before you got this

I don't have network access to youtube.com from where I built this, so
nothing here was run against a real YouTube URL by me — use "Fetch
formats" / `--list` on a video you own to verify that yourself before
trusting it further. What *was* tested directly:
- The `.mediainfo.txt` sidecar-writing bug in an earlier draft (confirmed
  missing, now fixed), and a thumbnail-misreported-as-video regression
  that same draft introduced (confirmed, now fixed, with a regression
  test guarding it).
- JS-runtime auto-detection against this machine's real environment
  (which has Node 22 but no Deno) — confirmed it detects Node, validates
  its version, and configures yt-dlp to use it with no manual flags.
- The full GUI flow end-to-end via a virtual display: fetch (with the
  busy popup correctly showing/hiding), the format table's human-readable
  channel labels, opening Config, picking non-default video/audio tracks,
  confirming the manual pick actually reaches the download call (not just
  the display), and changing the resolution cap correctly invalidating
  only the now-too-high part of a manual pick.
- Both the fetch-fails and download-fails error paths — the app surfaces
  the error and recovers rather than freezing or crashing.
- **`run.sh` itself**, for real, unmocked: ran the literal script in an
  environment with real `ffmpeg` and real `node` installed, confirmed it
  detects both correctly, installs `yt-dlp` via pip, and launches the
  actual `yt_downloader_gui.py` as a live process.
- `run.sh` passes `shellcheck` with zero warnings.

What's *not* verified: `run.bat` (no Windows environment available here —
reviewed by hand only), and anything downstream of a real YouTube URL
(actual format lists, actual download behavior against YouTube's live
servers). Try a video you own with `--list` first.
