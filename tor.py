"""Built-in Tor: free, hides your IP address for everything the app does.

Starts the bundled tor.exe as a local SOCKS5 proxy (127.0.0.1:<port>). When on, downloads, the feed,
music and the private browser all go through it. Traffic is relayed through three volunteer servers,
so sites see a Tor exit IP instead of yours. Bridges (obfs4 / snowflake) work in countries that block Tor.
"""
import json
import os
import re
import socket
import subprocess
import threading
import time
import urllib.request

import engines as E

TOR_DIR = os.path.join(E.BIN_DIR, "tor")
DATA = os.path.join(os.path.expanduser("~"), ".downloader", "tor")
state = {"status": "off", "progress": 0, "port": None, "ip": None, "error": "", "summary": ""}
_proc = None
_lock = threading.Lock()


def exe():
    p = os.path.join(TOR_DIR, "tor.exe")
    return p if os.path.isfile(p) else None


def proxy_url():
    return f"socks5h://127.0.0.1:{state['port']}" if state["status"] == "on" and state["port"] else None


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _torrc(port, bridges):
    state["control"] = _free_port()
    lines = [f"SocksPort 127.0.0.1:{port}", f"ControlPort 127.0.0.1:{state['control']}", "CookieAuthentication 1",
             f"DataDirectory {DATA}", "AvoidDiskWrites 1", "ClientOnly 1",
             "SafeSocks 0", "Log notice stdout"]
    if bridges:
        cfg = json.load(open(os.path.join(TOR_DIR, "pt_config.json"), encoding="utf-8"))
        # torrc treats backslashes in quoted strings as escapes: use forward slashes
        lyre = os.path.join(TOR_DIR, "lyrebird.exe").replace("\\", "/")
        lines.append(f'ClientTransportPlugin meek_lite,obfs4,snowflake,webtunnel exec "{lyre}"')
        lines.append("UseBridges 1")
        for b in cfg["bridges"].get(bridges, []):
            lines.append("Bridge " + b)
    path = os.path.join(DATA, "torrc")
    os.makedirs(DATA, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def _kill_strays():
    """A Tor left behind by a crashed app keeps the data folder locked: stop it."""
    me = os.path.normcase(os.path.abspath(exe() or ""))
    try:
        out = subprocess.run(["wmic", "process", "where", "name='tor.exe'", "get", "ProcessId,ExecutablePath", "/format:csv"],
                             capture_output=True, text=True, timeout=10, creationflags=E.NO_WINDOW).stdout
    except Exception:  # noqa: BLE001
        out = ""
    for line in out.splitlines():
        parts = line.strip().split(",")
        if len(parts) >= 3 and parts[-1].isdigit() and os.path.normcase(parts[1]) == me:
            if not (_proc and _proc.pid == int(parts[-1])):
                subprocess.run(["taskkill", "/pid", parts[-1], "/f"], capture_output=True, creationflags=E.NO_WINDOW)
    try:
        os.remove(os.path.join(DATA, "lock"))
    except OSError:
        pass


FIXED_PORT = 9152          # the main window's pictures are sent through this port when Tor is on


def _port():
    try:
        sk = socket.socket()
        sk.bind(("127.0.0.1", FIXED_PORT))
        sk.close()
        return FIXED_PORT
    except OSError:
        return _free_port()


def _run(bridges, on_ready):
    global _proc
    _kill_strays()
    port = _port()
    try:
        proc = _proc = subprocess.Popen([exe(), "-f", _torrc(port, bridges)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, encoding="utf-8", errors="replace", creationflags=E.NO_WINDOW, cwd=TOR_DIR)
    except Exception as e:  # noqa: BLE001
        state.update(status="error", error=str(e)[:200])
        return
    state.update(port=port, status="connecting", progress=0)
    state["log"] = []
    for line in proc.stdout:
        if _proc is not proc:
            break
        state["log"] = (state["log"] + [line.rstrip()])[-40:]
        m = re.search(r"Bootstrapped (\d+)%.*?: (.*)", line)
        if m:
            state["progress"] = int(m.group(1))
            state["summary"] = m.group(2).strip()
            if state["progress"] >= 100 and state["status"] != "on" and _proc is proc:
                state["status"] = "on"
                threading.Thread(target=_check_ip, daemon=True).start()
                if on_ready:
                    on_ready()
        elif "[err]" in line or "[warn] Problem bootstrapping" in line:
            state["error"] = line.split("]", 2)[-1].strip()[:200]
    if _proc is proc and state["status"] != "off":   # (a replaced attempt must not touch the new one)
        state.update(status="error" if state["status"] != "on" else "off", port=None)


def _check_ip():
    """Ask the Tor Project which IP the world sees (confirms traffic really goes through Tor)."""
    try:
        status, text, _ = E.http_get("https://check.torproject.org/api/ip", proxy=proxy_url(), timeout=40)
        body = json.loads(text)
        state["ip"] = body.get("IP")
        state["is_tor"] = bool(body.get("IsTor"))
    except Exception as e:  # noqa: BLE001
        state["ip"] = None
        state["ip_error"] = str(e)[:100]


def _watchdog(bridges, on_ready, chain):
    """If Tor makes no progress, switch method: chosen -> obfs4 -> snowflake -> direct."""
    last, still = -1, 0
    while state["status"] == "connecting":
        time.sleep(3)
        if state["progress"] != last:
            last, still = state["progress"], 0
            continue
        still += 3
        if still >= (40 if state["progress"] < 10 else 90) and chain:
            nxt = chain.pop(0)
            state["summary"] = f"Trying {nxt or 'a direct connection'}…"
            _stop_proc()
            state.update(status="connecting", progress=0)
            threading.Thread(target=_run, args=(nxt, on_ready), daemon=True).start()
            state["method"] = nxt or "direct"
            last, still = -1, 0
    if state["status"] == "error" and chain:
        nxt = chain.pop(0)
        state.update(status="connecting", progress=0, error="", method=nxt or "direct")
        threading.Thread(target=_run, args=(nxt, on_ready), daemon=True).start()
        _watchdog(nxt, on_ready, chain)


def _stop_proc():
    global _proc
    if _proc:
        try:
            _proc.kill()
            _proc.wait(5)
        except Exception:  # noqa: BLE001
            pass
        _proc = None


def start(bridges=None, on_ready=None):
    with _lock:
        if not exe():
            state.update(status="error", error="tor.exe is missing")
            return state
        if state["status"] in ("connecting", "on"):
            return state
        state.update(status="connecting", progress=0, error="", ip=None, method=bridges or "direct")
        threading.Thread(target=_run, args=(bridges, on_ready), daemon=True).start()
        chain = [b for b in ("obfs4", "snowflake", None) if b != bridges]
        threading.Thread(target=_watchdog, args=(bridges, on_ready, chain), daemon=True).start()
    return state


def stop():
    global _proc
    with _lock:
        state.update(status="off", port=None, ip=None, progress=0)
        _stop_proc()
    return state


def new_identity():
    """Ask Tor for a fresh circuit (new exit IP). Used when a site blocks the current exit."""
    if state["status"] != "on" or not state.get("control"):
        return False
    try:
        cookie = open(os.path.join(DATA, "control_auth_cookie"), "rb").read().hex()
        with socket.create_connection(("127.0.0.1", state["control"]), timeout=10) as c:
            c.sendall(f"AUTHENTICATE {cookie}\r\nSIGNAL NEWNYM\r\nQUIT\r\n".encode())
            ok = b"250" in c.recv(1024)
        time.sleep(2)                       # Tor rate-limits NEWNYM; give the new circuit a moment
        state["ip"] = None
        threading.Thread(target=_check_ip, daemon=True).start()
        return ok
    except Exception:  # noqa: BLE001
        return False


def real_ip():
    try:
        with urllib.request.urlopen("https://api.ipify.org?format=json", timeout=10) as r:
            return json.loads(r.read()).get("ip")
    except Exception:  # noqa: BLE001
        return None
