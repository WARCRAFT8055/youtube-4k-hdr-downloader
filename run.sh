#!/usr/bin/env bash
# One-click setup + launch for the YT Downloader GUI.
#   chmod +x run.sh   (only needed once)
#   ./run.sh
#
# Checks Python/tkinter, installs yt-dlp, checks ffmpeg and a JS runtime
# (installing what it safely can), then launches the GUI. Safe to re-run
# any time -- every step skips itself if already satisfied.

set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1

bold() { printf '\033[1m%s\033[0m\n' "$1"; }
ok()   { printf '  \xe2\x9c\x93 %s\n' "$1"; }        # checkmark
warn() { printf '  \xe2\x9a\xa0 %s\n' "$1"; }        # warning triangle
fail() { printf '  \xc3\x97 %s\n' "$1"; }            # cross

OS="$(uname -s 2>/dev/null || echo unknown)"

bold "YT Downloader -- setup & launch"
echo

# ---------------------------------------------------------------- Python --
PYTHON=""
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
        PYTHON="$candidate"
        break
    fi
done
if [ -z "$PYTHON" ]; then
    fail "Python 3 not found."
    echo "    Install it from https://www.python.org/downloads/ (get 3.9+), then re-run this script."
    exit 1
fi
PY_VERSION="$("$PYTHON" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)"
ok "Python $PY_VERSION found ($PYTHON)"

# ---------------------------------------------------------------- tkinter --
if ! "$PYTHON" -c "import tkinter" >/dev/null 2>&1; then
    fail "tkinter (needed for the GUI) isn't available for $PYTHON."
    case "$OS" in
        Linux)
            echo "    Install it with:  sudo apt install python3-tk    (Debian/Ubuntu)"
            echo "                  or: sudo dnf install python3-tkinter   (Fedora)" ;;
        Darwin)
            echo "    Reinstall Python from https://www.python.org/downloads/ -- the official"
            echo "    installer bundles tkinter (Homebrew's does too: brew install python-tk)" ;;
        *)
            echo "    Reinstall Python with tkinter support, then re-run this script." ;;
    esac
    exit 1
fi
ok "tkinter available"

# ------------------------------------------------------------------ pip --
echo
bold "Checking Python packages…"
if ! "$PYTHON" -m pip --version >/dev/null 2>&1; then
    fail "pip isn't available for $PYTHON."
    echo "    Try:  $PYTHON -m ensurepip --upgrade"
    exit 1
fi

install_requirements() {
    "$PYTHON" -m pip install -q -r requirements.txt "$@"
}
if install_requirements 2>/tmp/ytdl_pip_err.$$; then
    ok "yt-dlp installed/up to date"
elif grep -qi "externally-managed-environment" /tmp/ytdl_pip_err.$$ 2>/dev/null; then
    # PEP 668 systems (recent Debian/Ubuntu, Homebrew Python, etc.)
    if install_requirements --break-system-packages 2>/tmp/ytdl_pip_err.$$; then
        ok "yt-dlp installed/up to date"
    else
        fail "pip install failed even with --break-system-packages:"
        sed 's/^/    /' /tmp/ytdl_pip_err.$$
        rm -f /tmp/ytdl_pip_err.$$
        exit 1
    fi
else
    fail "pip install failed:"
    sed 's/^/    /' /tmp/ytdl_pip_err.$$
    rm -f /tmp/ytdl_pip_err.$$
    exit 1
fi
rm -f /tmp/ytdl_pip_err.$$

# --------------------------------------------------------------- ffmpeg --
echo
bold "Checking system tools…"
if command -v ffmpeg >/dev/null 2>&1; then
    ok "ffmpeg found"
else
    warn "ffmpeg not found -- muxing/reporting will fail without it."
    case "$OS" in
        Linux)
            if command -v apt-get >/dev/null 2>&1; then
                read -r -p "    Install with 'sudo apt-get install -y ffmpeg' now? [y/N] " reply
                if [[ "$reply" =~ ^[Yy]$ ]]; then
                    if sudo apt-get install -y ffmpeg; then ok "ffmpeg installed"; else fail "ffmpeg install failed -- install it manually."; fi
                fi
            else
                echo "    Install it with your distro's package manager, e.g.: sudo dnf install ffmpeg"
            fi ;;
        Darwin)
            if command -v brew >/dev/null 2>&1; then
                read -r -p "    Install with 'brew install ffmpeg' now? [y/N] " reply
                if [[ "$reply" =~ ^[Yy]$ ]]; then
                    if brew install ffmpeg; then ok "ffmpeg installed"; else fail "ffmpeg install failed -- install it manually."; fi
                fi
            else
                echo "    Install Homebrew (https://brew.sh) then: brew install ffmpeg"
            fi ;;
        *)
            echo "    Windows: winget install ffmpeg" ;;
    esac
fi

# ----------------------------------------------------------- JS runtime --
JS_FOUND=""
for rt in deno node bun qjs; do
    if command -v "$rt" >/dev/null 2>&1; then
        JS_FOUND="$rt"
        break
    fi
done
if [ -n "$JS_FOUND" ]; then
    ok "JS runtime found ($JS_FOUND) -- the app auto-detects and uses whichever you have"
else
    warn "No JS runtime found (deno/node/bun/quickjs) -- yt-dlp needs one to solve"
    echo "    YouTube's player challenge, or downloads will fail/be low quality."
    case "$OS" in
        Linux)
            read -r -p "    Install deno now (recommended, zero extra config)? [y/N] " reply
            if [[ "$reply" =~ ^[Yy]$ ]]; then
                if curl -fsSL https://deno.land/install.sh | sh; then
                    ok "deno installed"
                else
                    fail "deno install failed -- see https://docs.deno.com/runtime/getting_started/installation/"
                fi
            fi ;;
        Darwin)
            if command -v brew >/dev/null 2>&1; then
                read -r -p "    Install with 'brew install deno' now? [y/N] " reply
                if [[ "$reply" =~ ^[Yy]$ ]]; then
                    if brew install deno; then ok "deno installed"; else fail "deno install failed -- install it manually."; fi
                fi
            else
                echo "    Install deno: curl -fsSL https://deno.land/install.sh | sh"
            fi ;;
        *)
            echo "    Windows: winget install --id=DenoLand.Deno" ;;
    esac
fi

# -------------------------------------------------------------- launch --
echo
bold "Launching YT Downloader…"
exec "$PYTHON" yt_downloader_gui.py
