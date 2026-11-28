#!/usr/bin/env python3
"""
Dark-themed desktop GUI for yt_downloader.py.

Run:
    python yt_downloader_gui.py

Requires the same things yt_downloader.py does (yt-dlp, ffmpeg, a JS
runtime) plus tkinter, which ships with Python on Windows/macOS
installers. On Linux, if "import tkinter" fails: sudo apt install python3-tk

This file has no other dependencies -- it imports yt_downloader.py, which
must sit in the same folder.
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import yt_downloader as core  # noqa: E402

# ---------------------------------------------------------------- palette --
BG = "#1a1a1e"
BG_PANEL = "#232328"
BG_INPUT = "#2b2b31"
FG = "#e6e6ea"
FG_DIM = "#9a9aa2"
ACCENT = "#5b8def"
ACCENT_HOVER = "#7aa3f2"
GOOD = "#4caf7d"
WARN = "#e0a83e"
BAD = "#e05c5c"
BORDER = "#37373f"

RESOLUTION_LABELS = list(core.RESOLUTION_CHOICES.keys())
COOKIE_BROWSERS = ["(none)", "chrome", "firefox", "edge", "brave", "opera", "vivaldi"]


class BusyDialog(tk.Toplevel):
    """A small, centered, undecorated 'working' popup with a spinner. This
    exists so an operation that takes a few seconds (fetching formats,
    which has to solve YouTube's JS challenge before it can even reply)
    is visibly doing something, instead of the window just looking frozen
    with only a greyed-out button as the only sign anything happened."""

    def __init__(self, parent):
        super().__init__(parent)
        self.overrideredirect(True)
        self.configure(bg=BG_PANEL, highlightbackground=BORDER, highlightthickness=1)
        self._label_var = tk.StringVar(value="Working\u2026")
        ttk.Label(self, textvariable=self._label_var, style="Panel.TLabel",
                  font=("Segoe UI", 10, "bold")).pack(padx=22, pady=(18, 8))
        self._bar = ttk.Progressbar(self, mode="indeterminate", length=220)
        self._bar.pack(padx=22, pady=(0, 20))
        self.withdraw()

    def show(self, text: str):
        self._label_var.set(text)
        self.update_idletasks()
        parent = self.master
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        self.geometry(f"+{px + (pw - w) // 2}+{py + (ph - h) // 3}")
        self.deiconify()
        self.lift()
        self._bar.start(12)

    def hide(self):
        if not self.winfo_exists():
            return
        self._bar.stop()
        self.withdraw()


class YTDownloaderGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("YT Downloader")
        self.geometry("1000x680")
        self.minsize(860, 600)
        self.configure(bg=BG)

        self._msg_queue: "queue.Queue[tuple]" = queue.Queue()
        self._current_info: dict | None = None
        self._auto_video: dict | None = None
        self._auto_audio: dict | None = None
        self._manual_video: dict | None = None
        self._manual_audio: dict | None = None
        self._fetched_url: str | None = None  # which URL _current_info actually belongs to
        self._output_dir = os.path.abspath(core.DOWNLOAD_DIR)
        self._busy = False
        self._fetch_busy_shown = False

        self._build_style()
        self._build_layout()
        self.busy_dialog = BusyDialog(self)
        self._poll_queue()
        self.url_var.trace_add("write", self._on_url_edited)

        missing = core.check_deps()
        if missing:
            self._log("Missing dependencies:", tag="warn")
            for m in missing:
                self._log(f"  - {m}", tag="warn")
            self._log("The app will still run, but downloads may fail or be low quality until these are installed.\n", tag="warn")
        else:
            self._log("ffmpeg detected.", tag="good")

        engine_line = core.describe_js_runtime()
        self._log(engine_line, tag="good" if "recommended" in engine_line else "warn")
        self.engine_var.set(engine_line)

        self._log(
            "\nNote: YouTube itself never serves Dolby Vision or Atmos, to any "
            "downloader -- its real ceiling is HDR10/HLG video and up to 5.1 "
            "audio on select content. This app grabs the best that actually "
            "exists for a given video; it can't invent tracks YouTube didn't send.\n",
            tag="dim",
        )

    # ---------------------------------------------------------------- UI --
    def _build_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(".", background=BG, foreground=FG, fieldbackground=BG_INPUT,
                         bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                         font=("Segoe UI", 10))
        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=BG_PANEL)
        style.configure("TLabel", background=BG, foreground=FG)
        style.configure("Dim.TLabel", background=BG, foreground=FG_DIM)
        style.configure("Header.TLabel", background=BG, foreground=FG, font=("Segoe UI", 14, "bold"))
        style.configure("Plan.TLabel", background=BG, foreground=GOOD, font=("Segoe UI", 10, "bold"))
        style.configure("Panel.TLabel", background=BG_PANEL, foreground=FG)

        style.configure("TEntry", fieldbackground=BG_INPUT, foreground=FG, insertcolor=FG,
                         bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
        style.map("TEntry", fieldbackground=[("readonly", BG_INPUT)])

        style.configure("TButton", background=BG_INPUT, foreground=FG, bordercolor=BORDER,
                         focusthickness=0, padding=(10, 6))
        style.map("TButton", background=[("active", "#3a3a42"), ("disabled", "#242428")],
                  foreground=[("disabled", FG_DIM)])

        style.configure("Accent.TButton", background=ACCENT, foreground="#0e0e10", padding=(12, 8),
                         font=("Segoe UI", 10, "bold"))
        style.map("Accent.TButton", background=[("active", ACCENT_HOVER), ("disabled", "#3a3f4a")],
                  foreground=[("disabled", FG_DIM)])

        style.configure("TCombobox", fieldbackground=BG_INPUT, background=BG_INPUT, foreground=FG,
                         arrowcolor=FG, bordercolor=BORDER)
        style.map("TCombobox", fieldbackground=[("readonly", BG_INPUT)],
                  foreground=[("readonly", FG)])
        self.option_add("*TCombobox*Listbox.background", BG_INPUT)
        self.option_add("*TCombobox*Listbox.foreground", FG)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)

        style.configure("TProgressbar", background=ACCENT, troughcolor=BG_INPUT,
                         bordercolor=BORDER, lightcolor=ACCENT, darkcolor=ACCENT)

        style.configure("Treeview", background=BG_INPUT, fieldbackground=BG_INPUT, foreground=FG,
                         bordercolor=BORDER, rowheight=24)
        style.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", "#0e0e10")])
        style.configure("Treeview.Heading", background=BG_PANEL, foreground=FG_DIM, relief="flat")
        style.map("Treeview.Heading", background=[("active", BG_PANEL)])

        style.configure("TCheckbutton", background=BG, foreground=FG)
        style.map("TCheckbutton", background=[("active", BG)])
        style.configure("TRadiobutton", background=BG_PANEL, foreground=FG)
        style.map("TRadiobutton", background=[("active", BG_PANEL)])

    def _build_layout(self):
        pad = {"padx": 14, "pady": 8}

        header = ttk.Frame(self)
        header.pack(fill="x", **pad)
        ttk.Label(header, text="YT Downloader", style="Header.TLabel").pack(side="left")
        ttk.Label(header, text="best video + best audio actually offered  \u2192  lossless MKV",
                  style="Dim.TLabel").pack(side="left", padx=(12, 0))
        self.engine_var = tk.StringVar(value="JS engine: checking\u2026")
        ttk.Label(header, textvariable=self.engine_var, style="Dim.TLabel").pack(side="right")

        # URL row
        url_row = ttk.Frame(self)
        url_row.pack(fill="x", padx=14)
        ttk.Label(url_row, text="URL").pack(side="left")
        self.url_var = tk.StringVar()
        url_entry = ttk.Entry(url_row, textvariable=self.url_var)
        url_entry.pack(side="left", fill="x", expand=True, padx=8)
        url_entry.bind("<Return>", lambda e: self._on_fetch())
        self.fetch_btn = ttk.Button(url_row, text="Fetch formats", command=self._on_fetch)
        self.fetch_btn.pack(side="left")

        # options row
        opts_row = ttk.Frame(self)
        opts_row.pack(fill="x", padx=14, pady=(10, 0))

        ttk.Label(opts_row, text="Max resolution").pack(side="left")
        self.res_var = tk.StringVar(value=RESOLUTION_LABELS[0])
        res_combo = ttk.Combobox(opts_row, textvariable=self.res_var, values=RESOLUTION_LABELS,
                                  state="readonly", width=26)
        res_combo.pack(side="left", padx=(6, 18))
        res_combo.bind("<<ComboboxSelected>>", lambda e: self._on_resolution_change())

        ttk.Label(opts_row, text="Cookies from browser").pack(side="left")
        self.cookies_var = tk.StringVar(value=COOKIE_BROWSERS[0])
        cookies_combo = ttk.Combobox(opts_row, textvariable=self.cookies_var, values=COOKIE_BROWSERS,
                                      state="readonly", width=12)
        cookies_combo.pack(side="left", padx=(6, 18))

        self.out_dir_var = tk.StringVar(value=self._output_dir)
        ttk.Label(opts_row, text="Save to").pack(side="left")
        out_entry = ttk.Entry(opts_row, textvariable=self.out_dir_var, width=30)
        out_entry.pack(side="left", padx=(6, 6))
        ttk.Button(opts_row, text="Browse\u2026", command=self._choose_dir).pack(side="left")

        # format table
        table_frame = ttk.Frame(self, style="Panel.TFrame")
        table_frame.pack(fill="both", expand=True, padx=14, pady=(12, 8))

        columns = ("id", "ext", "res", "hdr", "vcodec", "acodec", "abr", "ch")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=9)
        headings = {"id": "ID", "ext": "Ext", "res": "Res", "hdr": "HDR",
                    "vcodec": "Video codec", "acodec": "Audio codec", "abr": "Audio kbps", "ch": "Channels"}
        widths = {"id": 55, "ext": 55, "res": 65, "hdr": 60, "vcodec": 150,
                  "acodec": 120, "abr": 85, "ch": 80}
        for c in columns:
            self.tree.heading(c, text=headings[c])
            self.tree.column(c, width=widths[c], anchor="w")
        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        hint = ttk.Label(
            self,
            text="Table is informational (everything YouTube actually offers for this video). "
                 "\u201cChannels\u201d already tells you plainly if a track is genuinely 5.1/7.1 or just stereo.",
            style="Dim.TLabel", wraplength=960, justify="left",
        )
        hint.pack(fill="x", padx=14)

        # plan row -- what will actually be downloaded, shown BEFORE the download starts
        plan_row = ttk.Frame(self)
        plan_row.pack(fill="x", padx=14, pady=(10, 2))
        ttk.Label(plan_row, text="Will download:", style="Dim.TLabel").pack(side="left")
        self.plan_var = tk.StringVar(value="(fetch formats to see the pick)")
        ttk.Label(plan_row, textvariable=self.plan_var, style="Plan.TLabel").pack(side="left", padx=(6, 0))
        self.config_btn = ttk.Button(plan_row, text="Config\u2026", command=self._open_config_dialog, state="disabled")
        self.config_btn.pack(side="right")

        # download row
        dl_row = ttk.Frame(self)
        dl_row.pack(fill="x", padx=14, pady=(4, 4))
        self.download_btn = ttk.Button(dl_row, text="\u2b07  Download", style="Accent.TButton",
                                        command=self._on_download)
        self.download_btn.pack(side="left")
        self.progress = ttk.Progressbar(dl_row, mode="determinate", maximum=100)
        self.progress.pack(side="left", fill="x", expand=True, padx=12)
        self.status_var = tk.StringVar(value="Idle")
        ttk.Label(dl_row, textvariable=self.status_var, style="Dim.TLabel", width=28).pack(side="left")

        # log console
        log_frame = ttk.Frame(self, style="Panel.TFrame")
        log_frame.pack(fill="both", expand=False, padx=14, pady=(4, 14))
        self.log_text = tk.Text(log_frame, height=9, bg=BG_INPUT, fg=FG, insertbackground=FG,
                                 relief="flat", padx=10, pady=8, wrap="word", state="disabled")
        self.log_text.tag_configure("good", foreground=GOOD)
        self.log_text.tag_configure("warn", foreground=WARN)
        self.log_text.tag_configure("bad", foreground=BAD)
        self.log_text.tag_configure("dim", foreground=FG_DIM)
        log_vsb = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_vsb.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        log_vsb.pack(side="right", fill="y")

    # ------------------------------------------------------------ helpers --
    def _choose_dir(self):
        d = filedialog.askdirectory(initialdir=self._output_dir or ".")
        if d:
            self._output_dir = d
            self.out_dir_var.set(d)

    def _log(self, text: str, tag: str | None = None):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", text + "\n", tag or ())
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _set_busy(self, busy: bool):
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.fetch_btn.configure(state=state)
        self.download_btn.configure(state=state)
        if not busy:
            self.config_btn.configure(state="normal" if self._current_info else "disabled")
        else:
            self.config_btn.configure(state="disabled")

    def _selected_max_height(self) -> int | None:
        return core.RESOLUTION_CHOICES.get(self.res_var.get())

    def _selected_cookies(self) -> str | None:
        v = self.cookies_var.get()
        return None if v == "(none)" else v

    def _refresh_plan(self):
        """Recompute and display what 'Download' would actually do right
        now -- the manual pick if the user configured one (and it's still
        valid for the current resolution cap), else the auto pick."""
        video = self._manual_video or self._auto_video
        audio = self._manual_audio or self._auto_audio
        prefix = "[manual] " if (self._manual_video or self._manual_audio) else "[auto] "
        self.plan_var.set(prefix + core.describe_pick(video, audio))

    def _on_resolution_change(self):
        if not self._current_info:
            return
        cap = self._selected_max_height()
        self._auto_video, self._auto_audio = core.pick_best_formats(self._current_info, cap)
        # a manual pick that no longer fits the new cap gets cleared rather
        # than silently ignored
        if self._manual_video and cap and (self._manual_video.get("height") or 0) > cap:
            self._manual_video = None
            self._log(f"Manual video pick cleared -- it's above the new {self.res_var.get()} cap.", tag="warn")
        self._refresh_plan()

    def _reset_fetch_state(self, log_message: str | None = None, clear_url: bool = False):
        """Wipe every trace of whatever video was last fetched -- the
        format table, the auto/manual picks, the plan line, and the
        Config button go back to their empty starting state. Used both
        right after a completed download (so leftover picks from that
        video can't accidentally get reused for a different one) and the
        moment the URL box is edited away from what was actually fetched
        (so a stale format id from video A is never sent to video B)."""
        self._current_info = None
        self._fetched_url = None
        self._auto_video = self._auto_audio = None
        self._manual_video = self._manual_audio = None
        self.tree.delete(*self.tree.get_children())
        self.plan_var.set("(fetch formats to see the pick)")
        self.config_btn.configure(state="disabled")
        self.title("YT Downloader")
        if clear_url:
            self.url_var.set("")
            self.progress["value"] = 0
            self.status_var.set("Idle")
        if log_message:
            self._log(log_message, tag="dim")

    def _on_url_edited(self, *_args):
        """If there's fetched info on screen and the URL box no longer
        matches the video it came from, that info is stale -- drop it
        immediately rather than let a leftover format id ride along to
        whatever URL ends up in the box when Download gets clicked."""
        if self._current_info and self.url_var.get().strip() != self._fetched_url:
            self._reset_fetch_state("URL changed -- fetch formats again before downloading this one.")

    # -------------------------------------------------------------- queue --
    def _poll_queue(self):
        try:
            while True:
                kind, payload = self._msg_queue.get_nowait()
                if kind == "log":
                    text, tag = payload
                    self._log(text, tag)
                elif kind == "status":
                    self.status_var.set(payload)
                elif kind == "progress":
                    self.progress["value"] = payload
                elif kind == "formats":
                    self._populate_table(payload)
                elif kind == "reset_after_download":
                    self._reset_fetch_state(
                        "Ready for another one -- paste a new URL and Fetch formats.",
                        clear_url=True,
                    )
                elif kind == "done":
                    self._set_busy(False)
                    self.busy_dialog.hide()
                elif kind == "error":
                    self._set_busy(False)
                    self.busy_dialog.hide()
                    messagebox.showerror("Error", payload)
        except queue.Empty:
            pass
        self.after(80, self._poll_queue)

    def _populate_table(self, info: dict):
        self._current_info = info
        self._fetched_url = self.url_var.get().strip()
        self._manual_video = self._manual_audio = None
        self.tree.delete(*self.tree.get_children())
        for f in core.sorted_formats(info):
            res = f"{f['height']}p" if f.get("height") else "-"
            hdr = f.get("dynamic_range") or "-"
            abr = f"{f['abr']:.0f}" if f.get("abr") else "-"
            ch = core.channel_label(f.get("audio_channels")) if f.get("audio_channels") else "-"
            self.tree.insert("", "end", values=(
                f.get("format_id", ""), f.get("ext", ""), res, hdr,
                f.get("vcodec") or "-", f.get("acodec") or "-", abr, ch,
            ))
        self._auto_video, self._auto_audio = core.pick_best_formats(info, self._selected_max_height())
        self._refresh_plan()
        self.title(f"YT Downloader \u2014 {info.get('title', '')}")

    # ------------------------------------------------------------ actions --
    def _on_fetch(self):
        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning("No URL", "Paste a YouTube URL first.")
            return
        self._set_busy(True)
        self.status_var.set("Fetching info\u2026")
        self._log(f"Fetching formats for: {url}", tag="dim")
        self.busy_dialog.show("Fetching formats\u2026\n(solving YouTube's player challenge)")

        def work():
            try:
                info = core.fetch_info(url, self._selected_cookies())
                self._msg_queue.put(("formats", info))
                self._msg_queue.put(("log", (f"Found {len(info.get('formats', []))} formats for "
                                              f"\u201c{info.get('title')}\u201d.", "good")))
                self._msg_queue.put(("status", "Ready to download"))
            except Exception as e:  # noqa: BLE001 - surface any yt-dlp/network error to the user
                self._msg_queue.put(("error", str(e)))
                self._msg_queue.put(("log", (f"Fetch failed: {e}", "bad")))
                self._msg_queue.put(("status", "Fetch failed"))
            finally:
                self._msg_queue.put(("done", None))

        threading.Thread(target=work, daemon=True).start()

    def _open_config_dialog(self):
        if not self._current_info:
            return
        formats = self._current_info.get("formats", [])
        cap = self._selected_max_height()
        videos = sorted(
            (f for f in formats if f.get("vcodec") not in (None, "none")
             and f.get("acodec") in (None, "none") and (not cap or (f.get("height") or 0) <= cap)),
            key=lambda f: (core._is_hdr(f), f.get("height") or 0, f.get("fps") or 0), reverse=True,
        )
        audios = sorted(
            (f for f in formats if f.get("acodec") not in (None, "none") and f.get("vcodec") in (None, "none")),
            key=lambda f: (f.get("audio_channels") or 0, f.get("abr") or 0), reverse=True,
        )

        dlg = tk.Toplevel(self)
        dlg.title("Configure quality")
        dlg.configure(bg=BG)
        dlg.transient(self)
        dlg.grab_set()
        w, h = 620, 480
        px, py = self.winfo_rootx(), self.winfo_rooty()
        pw, ph = self.winfo_width(), self.winfo_height()
        dlg.geometry(f"{w}x{h}+{px + max(0, (pw - w) // 2)}+{py + max(0, (ph - h) // 2)}")

        ttk.Label(dlg, text="Video track", style="Header.TLabel").pack(anchor="w", padx=16, pady=(14, 4))
        current_video = self._manual_video or self._auto_video
        video_choice = tk.StringVar(value=current_video.get("format_id") if current_video else "")
        v_frame = ttk.Frame(dlg, style="Panel.TFrame")
        v_frame.pack(fill="x", padx=16, pady=(0, 12))
        for f in videos[:12]:
            label = (f"{f['format_id']:<6} {f['height']}p  {f.get('dynamic_range') or 'SDR':<6} "
                      f"{f.get('vcodec')}" + ("  (auto pick)" if self._auto_video and f is self._auto_video else ""))
            ttk.Radiobutton(v_frame, text=label, value=f["format_id"], variable=video_choice,
                            style="TRadiobutton").pack(anchor="w", padx=10, pady=2)
        if not videos:
            ttk.Label(v_frame, text="(no separate video-only formats offered for this video)",
                      style="Panel.TLabel").pack(anchor="w", padx=10, pady=4)

        ttk.Label(dlg, text="Audio track", style="Header.TLabel").pack(anchor="w", padx=16, pady=(4, 4))
        current_audio = self._manual_audio or self._auto_audio
        audio_choice = tk.StringVar(value=current_audio.get("format_id") if current_audio else "")
        a_frame = ttk.Frame(dlg, style="Panel.TFrame")
        a_frame.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        for f in audios[:12]:
            ch = core.channel_label(f.get("audio_channels"))
            abr = f"{f['abr']:.0f}kbps" if f.get("abr") else "?kbps"
            label = (f"{f['format_id']:<6} {ch:<8} {abr:<10} {f.get('acodec')}" +
                      ("  (auto pick)" if self._auto_audio and f is self._auto_audio else ""))
            ttk.Radiobutton(a_frame, text=label, value=f["format_id"], variable=audio_choice,
                            style="TRadiobutton").pack(anchor="w", padx=10, pady=2)
        if not audios:
            ttk.Label(a_frame, text="(no separate audio-only formats offered for this video)",
                      style="Panel.TLabel").pack(anchor="w", padx=10, pady=4)

        by_id = {f["format_id"]: f for f in formats}

        def use_auto():
            self._manual_video = self._manual_audio = None
            self._refresh_plan()
            dlg.destroy()

        def save():
            self._manual_video = by_id.get(video_choice.get())
            self._manual_audio = by_id.get(audio_choice.get())
            self._refresh_plan()
            dlg.destroy()

        btn_row = ttk.Frame(dlg)
        btn_row.pack(fill="x", padx=16, pady=(0, 16))
        ttk.Button(btn_row, text="Use auto (recommended)", command=use_auto).pack(side="left")
        ttk.Button(btn_row, text="Cancel", command=dlg.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btn_row, text="Save", style="Accent.TButton", command=save).pack(side="right")

    def _on_download(self):
        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning("No URL", "Paste a YouTube URL first.")
            return
        missing = core.check_deps()
        if missing and not messagebox.askyesno(
            "Missing dependencies",
            "Missing:\n- " + "\n- ".join(missing) + "\n\nDownload anyway?",
        ):
            return

        if self._current_info and url != self._fetched_url:
            # shouldn't happen -- the URL-edit trace already clears stale
            # info -- but never risk sending format ids from a different
            # video than the one actually in the box
            self._log("URL doesn't match the last fetch -- using automatic quality instead of a stale pick.", tag="warn")
            video = audio = None
            format_override = None
        else:
            video = self._manual_video or self._auto_video
            audio = self._manual_audio or self._auto_audio
            format_override = core.format_pair_to_selector(video, audio) if self._current_info else None
        if format_override:
            self._log(f"Quality confirmed: {core.describe_pick(video, audio)}", tag="good")

        self._set_busy(True)
        self.progress["value"] = 0
        self.status_var.set("Starting\u2026")
        out_dir = self.out_dir_var.get().strip() or core.DOWNLOAD_DIR

        def gui_progress_hook(d):
            if d["status"] == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                done = d.get("downloaded_bytes") or 0
                pct = (done / total * 100) if total else 0
                speed = d.get("_speed_str", "").strip()
                eta = d.get("_eta_str", "").strip()
                self._msg_queue.put(("progress", pct))
                self._msg_queue.put(("status", f"{pct:0.0f}%  {speed}  ETA {eta}"))
            elif d["status"] == "finished":
                self._msg_queue.put(("progress", 100))
                self._msg_queue.put(("status", "Muxing with ffmpeg\u2026"))
                self._msg_queue.put(("log", ("Stream downloaded -- muxing with ffmpeg\u2026", "dim")))

        def gui_log(text: str):
            self._msg_queue.put(("log", (text, None)))

        def work():
            try:
                result = core.download(
                    url,
                    output_dir=out_dir,
                    max_height=self._selected_max_height(),
                    cookies_from_browser=self._selected_cookies(),
                    progress_hook=gui_progress_hook,
                    log=gui_log,
                    format_override=format_override,
                )
                self._msg_queue.put(("status", "Done"))
                self._msg_queue.put(("log", (f"\u2713 Saved to {result.get('filepath')}", "good")))
                if result.get("report"):
                    self._msg_queue.put(("log", ("\n" + result["report"], None)))
                self._msg_queue.put(("reset_after_download", None))
            except Exception as e:  # noqa: BLE001
                self._msg_queue.put(("error", str(e)))
                self._msg_queue.put(("log", (f"Download failed: {e}", "bad")))
                self._msg_queue.put(("status", "Failed"))
            finally:
                self._msg_queue.put(("done", None))

        threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    app = YTDownloaderGUI()
    app.mainloop()
