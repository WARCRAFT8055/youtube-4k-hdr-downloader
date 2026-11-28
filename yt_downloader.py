#!/usr/bin/env python3
"""
YouTube downloader: best available video (capped at a chosen resolution,
4K by default) + the best audio track available, muxed into one .mkv
with no re-encode (zero quality loss from YouTube's own source streams).

REALITY CHECK ON HDR10+/DOLBY VISION/ATMOS (read this first)
--------------------------------------------------------------
YouTube's own servers do not offer Dolby Vision or Dolby Atmos to ANY
downloader, official app included -- this isn't something a smarter
format string can unlock. YouTube's actual ceiling is:
  video : HDR10 / HLG (static metadata) -- no Dolby Vision
  audio : up to 5.1 for a small slice of licensed music content -- no
          object-based Atmos, ever
This script grabs the best of what actually exists for a given video
(HDR over SDR, most channels, then highest bitrate). Run --list on a
video first if you want to see, before downloading, exactly what
YouTube exposed for it.

Video sort priority: HDR over SDR, then resolution, then framerate.
Audio sort priority: highest channel count, bitrate breaks ties.

Every download also gets a sidecar <name>.mediainfo.txt with the actual
encoder, resolution, fps, channels, and bitrate of what was really saved,
read back from the finished file with ffprobe -- not just what YouTube's
API claimed beforehand.

ONE-TIME SETUP
--------------
1) pip install -U yt-dlp

2) ffmpeg (used to mux the separate video+audio streams together, and to
   read back the saved file's real specs for the metadata report):
       Windows : winget install ffmpeg
       macOS   : brew install ffmpeg
       Linux   : sudo apt install ffmpeg

3) A JS runtime. Since late 2025, yt-dlp needs one to solve YouTube's
   player challenge -- without it, downloads fail or get stuck at low
   quality. yt-dlp supports four, in this priority order: deno, node,
   quickjs, bun. deno is the one it recommends and enables by default
   (zero extra config):
       Windows : winget install --id=DenoLand.Deno
       macOS   : brew install deno
       Linux   : curl -fsSL https://deno.land/install.sh | sh
   Already have Node (>=22), Bun (>=1.2.11) or QuickJS-ng instead? This
   script detects and uses any of them automatically -- see
   detect_js_runtimes() below. You don't need to pass yt-dlp's
   --js-runtimes flag yourself; that's handled for you.

USAGE
-----
    python yt_downloader.py
    python yt_downloader.py "https://www.youtube.com/watch?v=XXXXXXXXXXX"
    python yt_downloader.py --list "https://www.youtube.com/watch?v=XXXXXXXXXXX"
        -> prints every format YouTube actually offers for that video
           instead of downloading. Use this FIRST on any video you
           expect HDR/surround from -- it tells you definitively
           whether YouTube ever exposed more than SDR/stereo for it.

There's also a GUI: yt_downloader_gui.py (imports this module directly).

TROUBLESHOOTING
----------------
- "Sign in to confirm you're not a bot": pass cookies_from_browser=
  "chrome" (or "firefox", "edge", "brave"...) to download()/fetch_info().
- Anything else failing: update yt-dlp first (`pip install -U yt-dlp`).
  YouTube changes things often and this fixes the large majority of issues.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
from typing import Callable, Optional

try:
    import yt_dlp
except ImportError:
    sys.exit("yt-dlp isn't installed. Run:  pip install -U yt-dlp")

DOWNLOAD_DIR = "downloads"

# Sort priority applied across both the video and audio track selection:
# HDR beats SDR, then resolution/fps, then (for audio) channel count and
# bitrate. Fields not listed here fall back to yt-dlp's own defaults.
# NOTE: there is no "atmos" field -- see the module docstring for why.
FORMAT_SORT = ["hdr", "res", "fps", "channels", "abr"]

RESOLUTION_CHOICES = {
    "2160p (4K)": 2160,
    "1440p": 1440,
    "1080p": 1080,
    "720p": 720,
    "Unlimited (up to 8K if offered)": None,
}


# yt-dlp's own priority order (highest first) and minimum supported
# versions, per `yt-dlp --help` / yt_dlp.utils._jsruntime. deno is what
# yt-dlp recommends and what it uses with zero extra config; the others
# are supported fallbacks if that's what's actually installed.
_JS_RUNTIMES = (
    # (yt-dlp name, binary on PATH, version flag, version regex, min version)
    ("deno", "deno", ["--version"], r"deno (\S+)", (2, 3, 0)),
    ("node", "node", ["--version"], r"v?(\S+)", (22, 0, 0)),
    ("quickjs", "qjs", ["--help"], r"QuickJS(?:-ng)?\s+version\s+(\S+)", None),
    ("bun", "bun", ["--version"], r"(\S+)", (1, 2, 11)),
)


def _version_tuple(s: str) -> tuple:
    parts = []
    for chunk in s.split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def detect_js_runtimes() -> list[dict]:
    """Every JS runtime yt-dlp could use that's actually installed on this
    machine, in yt-dlp's own priority order, each as
    {"name", "path", "version", "recommended", "supported"}.
    "recommended" flags deno specifically (yt-dlp's zero-config default).
    "supported" is False if it's installed but below yt-dlp's minimum
    version for that runtime -- yt-dlp will skip it at that point, same
    as if it weren't installed, so we shouldn't rely on it either.
    Never raises; an empty list just means none were found."""
    found = []
    for name, binary, ver_flag, ver_re, min_version in _JS_RUNTIMES:
        path = shutil.which(binary)
        if not path:
            continue
        version = "unknown"
        supported = True
        try:
            out = subprocess.run(
                [path, *ver_flag], capture_output=True, text=True, timeout=5,
            ).stdout or ""
            m = re.search(ver_re, out)
            if m:
                version = m.group(1)
                if min_version:
                    supported = _version_tuple(version) >= min_version
        except (OSError, subprocess.SubprocessError):
            pass  # binary exists but wouldn't run; report it anyway, unsupported
            supported = False
        found.append({
            "name": name, "path": path, "version": version,
            "recommended": name == "deno", "supported": supported,
        })
    return found


def recommended_js_runtime_opts(runtimes: Optional[list[dict]] = None) -> dict:
    """The ydl_opts['js_runtimes'] value to actually pass: every installed,
    version-supported runtime, so yt-dlp's own priority order picks deno
    when it's there and quietly falls back to whatever else is installed
    when it isn't -- no manual --js-runtimes flag required from the user."""
    runtimes = detect_js_runtimes() if runtimes is None else runtimes
    return {r["name"]: {} for r in runtimes if r["supported"]}


def describe_js_runtime() -> str:
    """One line for a status bar / startup log: which JS runtime yt-dlp
    will actually use right now, and whether it's the recommended one."""
    runtimes = detect_js_runtimes()
    usable = [r for r in runtimes if r["supported"]]
    if not usable:
        return "JS engine: none found (recommended: deno) \u2014 downloads may fail or be low quality"
    active = usable[0]  # yt-dlp itself picks in this same priority order
    tag = "recommended" if active["recommended"] else f"deno not found, using {active['name']}"
    return f"JS engine: {active['name']} {active['version']} ({tag})"


def check_deps() -> list[str]:
    """Returns a list of human-readable missing-dependency messages (empty
    if everything required is present). Never exits by itself, so a GUI
    can display this instead of the process dying."""
    missing = []
    if shutil.which("ffmpeg") is None:
        missing.append("ffmpeg (see setup notes in yt_downloader.py)")
    runtimes = detect_js_runtimes()
    if not any(r["supported"] for r in runtimes):
        if runtimes:
            # installed, but too old for yt-dlp to use
            bad = ", ".join(f"{r['name']} {r['version']}" for r in runtimes)
            missing.append(
                f"a supported JS runtime -- found {bad}, but too old for "
                f"yt-dlp. Install/upgrade deno (recommended, see setup notes)."
            )
        else:
            missing.append(
                "a JS runtime (deno recommended) -- yt-dlp needs one to "
                "solve YouTube's player challenge (see setup notes in "
                "yt_downloader.py). Downloads may fail or silently cap at "
                "low quality without it."
            )
    return missing


def _base_ydl_opts(cookies_from_browser: Optional[str] = None) -> dict:
    opts = {"quiet": True, "no_warnings": True}
    js_opts = recommended_js_runtime_opts()
    if js_opts:
        opts["js_runtimes"] = js_opts
    if cookies_from_browser:
        opts["cookiesfrombrowser"] = (cookies_from_browser,)
    return opts


def channel_label(channels: Optional[int]) -> str:
    """Human name for a channel count -- so 'is this really 5.1' has a
    plain answer instead of a bare number. Never claims Atmos: channel
    count alone can't tell object-based audio from a channel-based bed,
    and YouTube doesn't serve Atmos at all (see module docstring)."""
    return {1: "Mono", 2: "Stereo", 3: "2.1", 6: "5.1", 8: "7.1"}.get(channels, f"{channels} ch" if channels else "-")


def fetch_info(url: str, cookies_from_browser: Optional[str] = None) -> dict:
    """Raw yt-dlp info dict for a URL (no download)."""
    with yt_dlp.YoutubeDL(_base_ydl_opts(cookies_from_browser)) as ydl:
        return ydl.extract_info(url, download=False)


def sorted_formats(info: dict) -> list[dict]:
    """Every format yt-dlp reports for this video, best audio-ish first.
    This is display-ordering only (channel count, then bitrate) -- it does
    not have to match FORMAT_SORT, which also weighs HDR/resolution for
    video tracks."""
    return sorted(
        info.get("formats", []),
        key=lambda f: (f.get("audio_channels") or 0, f.get("abr") or 0),
        reverse=True,
    )


def list_formats(url: str, cookies_from_browser: Optional[str] = None) -> None:
    """Print every format YouTube actually serves for this video -- the
    ground truth for what 'best' can possibly mean, audio included."""
    info = fetch_info(url, cookies_from_browser)
    print(f"{info.get('title')}\n")
    header = f"{'id':<8}{'ext':<6}{'res':<8}{'hdr':<6}{'vcodec':<16}{'acodec':<12}{'abr':<8}{'ch'}"
    print(header)
    print("-" * len(header))
    for f in sorted_formats(info):
        res = f"{f['height']}p" if f.get("height") else "-"
        hdr = f.get("dynamic_range") or "-"
        abr = f"{f['abr']:.0f}k" if f.get("abr") else "-"
        ch = f.get("audio_channels") or "-"
        print(
            f"{f.get('format_id', ''):<8}{f.get('ext', ''):<6}{res:<8}{hdr:<6}"
            f"{str(f.get('vcodec') or '-'):<16}{str(f.get('acodec') or '-'):<12}"
            f"{abr:<8}{ch}"
        )
    print(
        "\nAudio rows = anything with an acodec that isn't 'none'. "
        "'ch' above 2 is a genuine surround track, if one exists at all. "
        "'hdr' of SDR means no HDR was offered for that row."
    )


def build_format_string(max_height: Optional[int]) -> str:
    if max_height:
        return f"bestvideo[height<={max_height}]+bestaudio/best[height<={max_height}]"
    return "bestvideo+bestaudio/best"


def _is_hdr(fmt: dict) -> bool:
    dr = (fmt.get("dynamic_range") or "SDR").upper()
    return dr not in ("SDR", "")


def pick_best_formats(info: dict, max_height: Optional[int] = None) -> tuple[Optional[dict], Optional[dict]]:
    """What this script would actually pick for 'auto' -- same priority as
    FORMAT_SORT (HDR, then resolution, then fps for video; channels, then
    bitrate for audio) -- computed locally from the already-fetched format
    list so the GUI can show/confirm a pick before any download starts.
    Returns (video_format, audio_format); either can be None if this video
    genuinely has no separate stream of that kind (e.g. audio-only, or a
    combined-only progressive format -- rare on YouTube nowadays)."""
    formats = info.get("formats", [])
    videos = [f for f in formats if f.get("vcodec") not in (None, "none")
              and f.get("acodec") in (None, "none")
              and (not max_height or (f.get("height") or 0) <= max_height)]
    audios = [f for f in formats if f.get("acodec") not in (None, "none")
              and f.get("vcodec") in (None, "none")]

    best_video = max(
        videos, key=lambda f: (_is_hdr(f), f.get("height") or 0, f.get("fps") or 0),
        default=None,
    )
    best_audio = max(
        audios, key=lambda f: (f.get("audio_channels") or 0, f.get("abr") or 0),
        default=None,
    )
    return best_video, best_audio


def describe_pick(video_fmt: Optional[dict], audio_fmt: Optional[dict]) -> str:
    """One line describing an auto/manual pick, e.g.
    '2160p HDR10 (av01.0.12M.08) + 5.1 Surround (opus, 256 kbps)'."""
    if video_fmt:
        res = f"{video_fmt['height']}p" if video_fmt.get("height") else "?p"
        hdr = video_fmt.get("dynamic_range") or "SDR"
        v_part = f"{res} {hdr} ({video_fmt.get('vcodec', '?')})"
    else:
        v_part = "no video track"

    if audio_fmt:
        ch = channel_label(audio_fmt.get("audio_channels"))
        abr = f", {audio_fmt['abr']:.0f} kbps" if audio_fmt.get("abr") else ""
        a_part = f"{ch} ({audio_fmt.get('acodec', '?')}{abr})"
    else:
        a_part = "no audio track"

    return f"{v_part}  +  {a_part}"


def format_pair_to_selector(video_fmt: Optional[dict], audio_fmt: Optional[dict]) -> Optional[str]:
    """A yt-dlp format-selector string ('137+256') for an exact pair the
    user chose manually. None if either side is missing (falls back to
    build_format_string's auto bestvideo/bestaudio behaviour instead)."""
    if not video_fmt or not audio_fmt:
        return None
    return f"{video_fmt['format_id']}+{audio_fmt['format_id']}"


def _final_filepath(info: dict, output_dir: str) -> Optional[str]:
    """Find the actual merged file on disk, however yt-dlp's version of
    the info dict happens to expose it."""
    downloads = info.get("requested_downloads") or []
    if downloads and downloads[0].get("filepath"):
        return downloads[0]["filepath"]
    if info.get("filepath"):
        return info["filepath"]
    video_id = glob.escape(str(info.get("id") or ""))
    matches = sorted(
        glob.glob(os.path.join(glob.escape(output_dir), f"*{video_id}*.mkv")),
        key=os.path.getmtime, reverse=True,
    )
    return matches[0] if matches else None


def _kbps_from_bps(bps) -> Optional[str]:
    """ffprobe reports container bitrates in bits/sec."""
    try:
        return f"{int(float(bps)) // 1000} kbps"
    except (TypeError, ValueError):
        return None


def _kbps_from_ytdlp(val) -> Optional[str]:
    """yt-dlp reports its own abr/vbr/tbr fields in kbps already."""
    try:
        return f"{float(val):.0f} kbps"
    except (TypeError, ValueError):
        return None


def probe_streams(filepath: str) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", filepath],
        capture_output=True, encoding="utf-8", errors="replace", check=True,
    )
    return json.loads(result.stdout)


def _is_attached_thumbnail(stream: dict) -> bool:
    """An embedded thumbnail (from the EmbedThumbnail postprocessor) shows
    up in ffprobe as its own 'video' stream (mjpeg/png, attached_pic
    disposition). It is not a real video track and must not be reported
    as one -- this is the exact bug that slipped into an earlier version
    of this script when the mjpeg exclusion got dropped."""
    if stream.get("codec_name") in ("mjpeg", "png"):
        return True
    disposition = stream.get("disposition") or {}
    return bool(disposition.get("attached_pic"))


def build_report(filepath: str, info: dict) -> str:
    """Read the finished file back with ffprobe and build a plain-text
    summary of exactly what got saved -- ground truth, not just what
    YouTube's API claimed before the download ran."""
    probe = probe_streams(filepath)
    source = info.get("requested_formats") or [info]
    source_v = next((f for f in source if f.get("vcodec") not in (None, "none")), {})
    source_a = next((f for f in source if f.get("acodec") not in (None, "none")), {})

    lines = [f"File: {os.path.basename(filepath)}", ""]
    saw_video = False
    for s in probe.get("streams", []):
        if s.get("codec_type") == "video" and not _is_attached_thumbnail(s):
            saw_video = True
            fps = 0.0
            try:
                num, den = s.get("avg_frame_rate", "0/1").split("/")
                fps = float(num) / float(den) if float(den) else 0.0
            except (ValueError, ZeroDivisionError):
                pass
            bitrate = (_kbps_from_bps(s.get("bit_rate"))
                       or _kbps_from_ytdlp(source_v.get("vbr") or source_v.get("tbr"))
                       or "not available")
            lines += [
                "VIDEO",
                f"  encoder      : {s.get('codec_name')}",
                f"  resolution   : {s.get('width')}x{s.get('height')}",
                f"  fps          : {fps:.3f}",
                f"  dynamic range: {source_v.get('dynamic_range') or 'SDR'}",
                f"  bitrate      : {bitrate}",
                "",
            ]
        elif s.get("codec_type") == "audio":
            bitrate = (_kbps_from_bps(s.get("bit_rate"))
                       or _kbps_from_ytdlp(source_a.get("abr"))
                       or "not available")
            lines += [
                "AUDIO",
                f"  encoder      : {s.get('codec_name')}",
                f"  channels     : {s.get('channels')} ({s.get('channel_layout', 'unknown layout')})",
                f"  sample rate  : {s.get('sample_rate')} Hz",
                f"  bitrate      : {bitrate}",
                "",
            ]
    if not saw_video:
        lines.append("(no real video stream found -- audio-only download?)\n")
    fmt = probe.get("format", {})
    if fmt.get("bit_rate"):
        lines.append(f"Overall container bitrate: {_kbps_from_bps(fmt['bit_rate'])}")

    return "\n".join(lines)


def write_report(filepath: str, info: dict) -> str:
    report = build_report(filepath, info)
    report_path = os.path.splitext(filepath)[0] + ".mediainfo.txt"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report)
    return report_path


def download(
    url: str,
    output_dir: str = DOWNLOAD_DIR,
    max_height: Optional[int] = 2160,
    cookies_from_browser: Optional[str] = None,
    progress_hook: Optional[Callable[[dict], None]] = None,
    log: Optional[Callable[[str], None]] = None,
    format_override: Optional[str] = None,
) -> dict:
    """Downloads url, muxes to mkv, writes the sidecar report.
    Returns {"filepath", "report_path", "title", "report"}.
    log(str) is called with human-readable status lines (defaults to print).
    progress_hook(d) receives raw yt-dlp progress dicts if you want your
    own progress bar instead of the default percent/speed/ETA text.
    format_override, if given, is used as the exact yt-dlp format selector
    (e.g. "137+256" from format_pair_to_selector()) instead of the auto
    bestvideo/bestaudio pick -- this is how a manual quality choice from a
    config dialog actually takes effect.
    """
    log = log or print
    os.makedirs(output_dir, exist_ok=True)

    hooks = [progress_hook] if progress_hook else [_default_progress_hook(log)]

    ydl_opts = {
        **_base_ydl_opts(cookies_from_browser),
        "format": format_override or build_format_string(max_height),
        "format_sort": FORMAT_SORT,
        "merge_output_format": "mkv",      # mkv holds any codec pair with no re-encode
        "outtmpl": os.path.join(output_dir, "%(title)s [%(id)s].%(ext)s"),
        "noplaylist": True,                # only the pasted video, not a whole playlist
        "writethumbnail": True,
        "postprocessors": [
            {"key": "FFmpegMetadata", "add_chapters": True, "add_metadata": True},
            {"key": "EmbedThumbnail"},
        ],
        "progress_hooks": hooks,
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)

    result = {"title": info.get("title"), "filepath": None, "report_path": None, "report": None}
    log(f"Saved: {info.get('title')}  ->  {output_dir}/")

    filepath = _final_filepath(info, output_dir)
    result["filepath"] = filepath
    if filepath and os.path.isfile(filepath):
        try:
            report = build_report(filepath, info)
            report_path = os.path.splitext(filepath)[0] + ".mediainfo.txt"
            with open(report_path, "w", encoding="utf-8") as f:
                f.write(report)
            result["report"], result["report_path"] = report, report_path
            log(f"(full details saved to {report_path})")
        except (subprocess.CalledProcessError, FileNotFoundError, json.JSONDecodeError) as e:
            log(f"(couldn't generate the metadata report: {e})")
    else:
        log("(couldn't locate the final file to report on -- check the download folder)")
    return result


def _default_progress_hook(log: Callable[[str], None]):
    def hook(d):
        if d["status"] == "downloading":
            pct = d.get("_percent_str", "").strip()
            speed = d.get("_speed_str", "").strip()
            eta = d.get("_eta_str", "").strip()
            print(f"\r  {pct}  {speed}  ETA {eta}   ", end="", flush=True)
        elif d["status"] == "finished":
            log("\n  streams downloaded -- muxing with ffmpeg...")
    return hook


def main():
    parser = argparse.ArgumentParser(
        description="Download a YouTube video (best video + best audio actually offered) as MKV."
    )
    parser.add_argument("url", nargs="?", help="YouTube URL (omit to be prompted)")
    parser.add_argument(
        "-l", "--list", action="store_true",
        help="list available formats/bitrates/channels instead of downloading",
    )
    parser.add_argument(
        "--max-height", type=int, default=2160,
        help="cap video height in pixels (default 2160 = 4K). Use 0 for unlimited.",
    )
    parser.add_argument("--cookies-from-browser", default=None,
                         help="chrome / firefox / edge / brave / etc, if YouTube asks you to sign in")
    args = parser.parse_args()

    missing = check_deps()
    if missing:
        sys.exit("Missing:\n  - " + "\n  - ".join(missing))
    print(describe_js_runtime())

    url = args.url or input("Paste YouTube URL: ").strip()
    if not url:
        sys.exit("No URL given.")

    max_height = args.max_height or None
    try:
        if args.list:
            list_formats(url, args.cookies_from_browser)
        else:
            result = download(url, max_height=max_height, cookies_from_browser=args.cookies_from_browser)
            if result.get("report"):
                print(f"\n{result['report']}")
    except yt_dlp.utils.DownloadError as e:
        sys.exit(f"Failed: {e}")
    except KeyboardInterrupt:
        sys.exit("\nCancelled.")


if __name__ == "__main__":
    main()
