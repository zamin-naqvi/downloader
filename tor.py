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
        lyre = os.path.join(TOR_DIR, "lyrebird.exe")
        lines.append(f'ClientTransportPlugin meek_lite,obfs4,snowflake,webtunnel exec "{lyre}"')
        lines.append("UseBridges 1")
        for b in cfg["bridges"].get(bridges, []):
            lines.append("Bridge " + b)
    path = os.path.join(DATA, "torrc")
    os.makedirs(DATA, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def _run(bridges, on_ready):
    global _proc
    port = _free_port()
    try:
        _proc = subprocess.Popen([exe(), "-f", _torrc(port, bridges)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, encoding="utf-8", errors="replace", creationflags=E.NO_WINDOW, cwd=TOR_DIR)
    except Exception as e:  # noqa: BLE001
        state.update(status="error", error=str(e)[:200])
        return
    state.update(port=port, status="connecting", progress=0)
    for line in _proc.stdout:
        m = re.search(r"Bootstrapped (\d+)%.*?: (.*)", line)
        if m:
            state["progress"] = int(m.group(1))
            state["summary"] = m.group(2).strip()
            if state["progress"] >= 100 and state["status"] != "on":
                state["status"] = "on"
                threading.Thread(target=_check_ip, daemon=True).start()
                if on_ready:
                    on_ready()
        elif "[err]" in line or "[warn] Problem bootstrapping" in line:
            state["error"] = line.split("]", 2)[-1].strip()[:200]
    if state["status"] != "off":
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


def start(bridges=None, on_ready=None):
    with _lock:
        if not exe():
            state.update(status="error", error="tor.exe is missing")
            return state
        if state["status"] in ("connecting", "on"):
            return state
        state.update(status="connecting", progress=0, error="", ip=None)
        threading.Thread(target=_run, args=(bridges, on_ready), daemon=True).start()
    return state


def stop():
    global _proc
    with _lock:
        state.update(status="off", port=None, ip=None, progress=0)
        if _proc:
            try:
                _proc.kill()
            except Exception:
                pass
            _proc = None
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
