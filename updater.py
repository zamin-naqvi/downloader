"""In-app updates from GitHub Releases.

Publishing: run  release.bat 1.2.0  (bumps version.py, builds, zips, creates the GitHub release).
Users: the app checks the latest release on start; if it's newer it shows "Update available".
Installing downloads the zip, unpacks it next to the app and a tiny script swaps the files once
the app has closed, then starts the new version.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile

from version import ASSET, REPO, __version__

FROZEN = getattr(sys, "frozen", False)
API = f"https://api.github.com/repos/{REPO}/releases/latest"
UA = {"User-Agent": f"Downloader/{__version__}", "Accept": "application/vnd.github+json"}
state = {"status": "idle", "progress": 0, "error": "", "info": None}


def _ver(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "0")[:4]) or (0,)


PROXY = None    # set by the app while Tor / a proxy is on


def check():
    try:
        if PROXY:
            import engines as E
            st, txt, _ = E.http_get(API, headers=UA, proxy=PROXY, timeout=40)
            if st in (403, 404, 429):
                raise urllib.error.HTTPError(API, st, "", {}, None)
            rel = json.loads(txt)
        else:
            with urllib.request.urlopen(urllib.request.Request(API, headers=UA), timeout=15) as r:
                rel = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 404:   # repo has no published release yet: nothing newer than this build
            info = {"ok": True, "current": __version__, "latest": __version__, "available": False, "can_install": False}
            state["info"] = info
            return info
        if e.code in (403, 429):  # API rate limit: read the tag from the public releases page instead
            return _check_page()
        return {"ok": False, "error": f"GitHub answered {e.code}", "current": __version__}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": "No internet connection" if "urlopen" in str(e) else str(e)[:200], "current": __version__}
    tag = (rel.get("tag_name") or "").lstrip("v")
    asset = next((a for a in rel.get("assets") or [] if a.get("name") == ASSET), None)
    info = {"ok": True, "current": __version__, "latest": tag, "available": _ver(tag) > _ver(__version__),
            "notes": (rel.get("body") or "")[:4000], "url": rel.get("html_url"), "date": rel.get("published_at"),
            "asset": asset and asset["browser_download_url"], "size": asset and asset.get("size"),
            "can_install": bool(asset) and FROZEN}
    state["info"] = info
    return info


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _check_page():
    if PROXY:
        return {"ok": False, "error": "GitHub is rate-limiting this Tor exit. Try again later.", "current": __version__}
    try:
        opener = urllib.request.build_opener(_NoRedirect)
        opener.open(urllib.request.Request(f"https://github.com/{REPO}/releases/latest", headers={"User-Agent": UA["User-Agent"]}), timeout=15)
        return {"ok": False, "error": "No release found", "current": __version__}
    except urllib.error.HTTPError as e:
        loc = e.headers.get("Location") or ""
        if e.code not in (301, 302) or "/tag/" not in loc:
            return {"ok": True, "current": __version__, "latest": __version__, "available": False, "can_install": False}
        tag = loc.rsplit("/tag/", 1)[1].lstrip("v")
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)[:200], "current": __version__}
    info = {"ok": True, "current": __version__, "latest": tag, "available": _ver(tag) > _ver(__version__), "notes": "",
            "url": f"https://github.com/{REPO}/releases/tag/v{tag}", "asset": f"https://github.com/{REPO}/releases/download/v{tag}/{ASSET}",
            "size": 0, "can_install": FROZEN}
    state["info"] = info
    return info


def _install(info):
    try:
        state.update(status="downloading", progress=0, error="")
        tmp = tempfile.mkdtemp(prefix="dl-update-")
        zpath = os.path.join(tmp, ASSET)
        total = int(info.get("size") or 0)
        got = 0
        with open(zpath, "wb") as f:
            if PROXY:
                from curl_cffi import requests as creq
                r = creq.get(info["asset"], headers={"User-Agent": UA["User-Agent"]}, proxies={"http": PROXY, "https": PROXY},
                             stream=True, timeout=600, allow_redirects=True)
                total = int(r.headers.get("Content-Length") or total)
                chunks = r.iter_content(chunk_size=1 << 20)
            else:
                r = urllib.request.urlopen(urllib.request.Request(info["asset"], headers={"User-Agent": UA["User-Agent"]}), timeout=60)
                total = int(r.headers.get("Content-Length") or total)
                chunks = iter(lambda: r.read(1 << 20), b"")
            for buf in chunks:
                f.write(buf)
                got += len(buf)
                state["progress"] = round(got * 100 / total, 1) if total else 0
        state["status"] = "extracting"
        new_dir = os.path.join(tmp, "new")
        with zipfile.ZipFile(zpath) as z:
            z.extractall(new_dir)
        # the zip contains a top-level "Downloader" folder
        inner = os.path.join(new_dir, "Downloader")
        src = inner if os.path.isdir(inner) else new_dir
        app_dir = os.path.dirname(sys.executable)
        exe = os.path.join(app_dir, os.path.basename(sys.executable))
        bat = os.path.join(tmp, "apply-update.bat")
        with open(bat, "w", encoding="utf-8") as f:
            f.write(f"""@echo off
:wait
tasklist /fi "PID eq {os.getpid()}" | find "{os.getpid()}" >nul && (timeout /t 1 /nobreak >nul & goto wait)
robocopy "{src}" "{app_dir}" /E /R:3 /W:1 /NFL /NDL /NJH /NJS >nul
start "" "{exe}"
rd /s /q "{tmp}"
""")
        state["status"] = "ready"
        state["bat"] = bat
    except Exception as e:  # noqa: BLE001
        state.update(status="error", error=str(e)[:300])


def start_install():
    info = state.get("info") or check()
    if not info.get("ok") or not info.get("available"):
        return {"ok": False, "error": "No update available"}
    if not info.get("can_install"):
        return {"ok": False, "error": "Running from source: pull the latest code with git (git pull)."}
    if state["status"] in ("downloading", "extracting"):
        return {"ok": True}
    threading.Thread(target=_install, args=(info,), daemon=True).start()
    return {"ok": True}


def apply_and_restart(close_app):
    """Run the swap script hidden, then close the app so it can replace the files."""
    bat = state.get("bat")
    if not bat or not os.path.exists(bat):
        return False
    subprocess.Popen(["cmd", "/c", bat], creationflags=0x08000000 | 0x00000008)   # no window, detached
    close_app()
    return True
