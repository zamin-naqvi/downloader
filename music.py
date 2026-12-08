"""Music: YouTube Music browsing (ytmusicapi), Spotify link matching, local media probing.

Spotify audio is DRM-encrypted and can't be played or saved by any app. Like spotDL, we read the
track list from Spotify's public embed page and play / download the same songs from YouTube Music.
"""
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request

import engines as E

_yt = None
_yt_lock = threading.Lock()
PROXY = None          # set while Tor / a proxy is on


def set_proxy(p):
    global _yt, PROXY
    if p != PROXY:
        PROXY = p
        with _yt_lock:
            _yt = None
        _cache.clear()
_cache = {}


def yt():
    global _yt
    with _yt_lock:
        if _yt is None:
            from ytmusicapi import YTMusic
            _yt = YTMusic(proxies={"http": PROXY, "https": PROXY} if PROXY else None)
    return _yt


def cached(key, ttl, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    val = fn()
    _cache[key] = (time.time(), val)
    return val


def thumb(item, size=544):
    th = item.get("thumbnails") or item.get("thumbnail") or []
    if isinstance(th, dict):
        th = th.get("thumbnails") or []
    if not th:
        return ""
    u = th[-1]["url"]
    # ask Google's image server for a sharper square cover
    return re.sub(r"=w\d+-h\d+", f"=w{size}-h{size}", u) if "googleusercontent" in u or "ggpht" in u else u


def artists_of(item):
    a = item.get("artists") or []
    if isinstance(a, list):
        return ", ".join(x.get("name", "") for x in a if x.get("name") and x.get("name") not in ("Song", "Video"))
    return str(a)


def secs(d):
    if isinstance(d, (int, float)):
        return int(d)
    if not d:
        return None
    parts = [int(p) for p in str(d).split(":") if p.isdigit()]
    s = 0
    for p in parts:
        s = s * 60 + p
    return s or None


def track(item):
    vid = item.get("videoId")
    if not vid:
        return None
    return {"type": "track", "id": vid, "title": item.get("title") or "Untitled", "artist": artists_of(item),
            "album": (item.get("album") or {}).get("name") if isinstance(item.get("album"), dict) else "",
            "duration": secs(item.get("duration_seconds") or item.get("duration") or item.get("length")),
            "thumb": thumb(item), "explicit": bool(item.get("isExplicit")),
            "video": item.get("videoType") == "MUSIC_VIDEO_TYPE_OMV" or item.get("resultType") == "video"}


def card(item):
    """Normalise any YT Music shelf item to track / album / playlist / artist."""
    if item.get("videoId"):
        return track(item)
    bid = item.get("browseId") or item.get("playlistId") or ""
    t = "artist" if (item.get("resultType") == "artist" or bid.startswith("UC")) and not item.get("playlistId") else \
        "album" if bid.startswith("MPRE") or item.get("resultType") == "album" or item.get("type") in ("Album", "Single", "EP") else "playlist"
    sub = item.get("description") or artists_of(item) or item.get("year") or item.get("subscribers") or item.get("author") or ""
    if isinstance(sub, list):
        sub = ", ".join(map(str, sub))
    return {"type": t, "id": item.get("playlistId") if t == "playlist" and item.get("playlistId") else bid,
            "title": item.get("title") or item.get("artist") or "", "sub": str(sub)[:80], "thumb": thumb(item)}


def home():
    def go():
        shelves = []
        for s in yt().get_home(limit=8):
            items = [c for c in (card(x) for x in s.get("contents") or []) if c and c.get("id")]
            if items:
                shelves.append({"title": s.get("title") or "", "items": items[:20]})
        return shelves
    return cached("home", 1800, go)


def charts(country="ZZ"):
    def go():
        c = yt().get_charts(country)
        out = []
        for key, name in (("videos", "Top music videos"), ("artists", "Top artists")):
            sec = c.get(key) or {}
            items = sec.get("items") if isinstance(sec, dict) else sec
            if isinstance(items, list) and items and isinstance(items[0], dict) and "items" not in items[0]:
                cards = [x for x in (card(i) for i in items) if x and x.get("id")]
            else:
                cards = []
                for pl in items or []:
                    if isinstance(pl, dict) and pl.get("playlistId"):
                        cards.append(card(pl))
            if cards:
                out.append({"title": name, "items": cards[:20]})
        return out
    return cached(("charts", country), 3600, go)


def search(q, kind=None):
    def go():
        res = yt().search(q, filter=kind, limit=30) if kind else yt().search(q, limit=30)
        top, songs, videos, albums, artists, playlists = None, [], [], [], [], []
        for r in res:
            rt = r.get("resultType")
            c = card(r)
            if not c or not c.get("id"):
                continue
            if r.get("category") == "Top result" and top is None:
                top = c
            {"song": songs, "video": videos, "album": albums, "artist": artists,
             "playlist": playlists}.get(rt, []).append(c)
        return {"top": top, "songs": songs[:20], "videos": videos[:12], "albums": albums[:12],
                "artists": artists[:12], "playlists": playlists[:12]}
    return cached(("s", q.lower(), kind), 900, go)


def collection(kind, cid):
    def go():
        if kind == "album":
            a = yt().get_album(cid)
            cover = thumb(a)
            tracks = []
            for t in a.get("tracks") or []:
                x = track(t)
                if x:
                    x["thumb"] = x["thumb"] or cover
                    x["album"] = a.get("title")
                    tracks.append(x)
            return {"title": a.get("title"), "sub": " · ".join(filter(None, [artists_of(a), str(a.get("year") or ""),
                                                                         f"{len(tracks)} songs"])),
                    "thumb": cover, "tracks": tracks}
        if kind == "artist":
            a = yt().get_artist(cid)
            songs = (a.get("songs") or {}).get("results") or []
            tracks = [x for x in (track(t) for t in songs) if x]
            if (a.get("songs") or {}).get("browseId"):
                try:
                    pl = yt().get_playlist(a["songs"]["browseId"], limit=50)
                    tracks = [x for x in (track(t) for t in pl.get("tracks") or []) if x] or tracks
                except Exception:
                    pass
            albums = [card(x) for x in ((a.get("albums") or {}).get("results") or [])]
            singles = [card(x) for x in ((a.get("singles") or {}).get("results") or [])]
            return {"title": a.get("name"), "sub": a.get("subscribers") and f"{a['subscribers']} subscribers" or "",
                    "thumb": thumb(a, 800), "tracks": tracks, "albums": albums + singles, "artist": True}
        pid = cid[2:] if cid.startswith("VL") else cid
        p = yt().get_playlist(pid, limit=100)
        return {"title": p.get("title"), "sub": " · ".join(filter(None, [(p.get("author") or {}).get("name") if isinstance(p.get("author"), dict) else "",
                                                                      f"{p.get('trackCount') or len(p.get('tracks') or [])} songs"])),
                "thumb": thumb(p), "tracks": [x for x in (track(t) for t in p.get("tracks") or []) if x]}
    return cached((kind, cid), 1800, go)


def up_next(video_id):
    def go():
        w = yt().get_watch_playlist(video_id, limit=30)
        return {"tracks": [x for x in (track(t) for t in w.get("tracks") or []) if x], "lyrics": w.get("lyrics")}
    return cached(("next", video_id), 1800, go)


def lyrics(browse_id):
    def go():
        ly = yt().get_lyrics(browse_id) or {}
        return {"text": ly.get("lyrics") or "", "source": ly.get("source") or ""}
    return cached(("ly", browse_id), 86400, go)


def _clean_title(t):
    t = re.sub(r"\s*[\(\[][^)\]]*(official|audio|video|lyric|visualizer|hd|4k|music)[^)\]]*[\)\]]", "", t or "", flags=re.I)
    t = re.sub(r"\s*\[[\w-]{11}\]$", "", t)
    return t.strip(" -")


def _lrc_parse(lrc):
    out = []
    for line in (lrc or "").splitlines():
        stamps = re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\]", line)
        text = re.sub(r"\[[^\]]*\]", "", line).strip()
        for m, s in stamps:
            out.append({"t": int(m) * 60 + float(s), "l": text})
    out.sort(key=lambda x: x["t"])
    return out


def full_lyrics(title, artist="", duration=None, browse_id=None):
    """Synced lyrics from LRCLIB when available, else plain lyrics from LRCLIB / YouTube Music."""
    title = _clean_title(title)
    if not artist and " - " in title:
        artist, title = [x.strip() for x in title.split(" - ", 1)]
    artist = (artist or "").split(",")[0].strip()

    def go():
        hdr = {"User-Agent": "Downloader (github.com/zamin-naqvi/downloader)"}
        q = urllib.parse.urlencode({"track_name": title, "artist_name": artist, **({"duration": int(duration)} if duration else {})})
        hits = []
        for url in (f"https://lrclib.net/api/get?{q}",
                    "https://lrclib.net/api/search?" + urllib.parse.urlencode({"q": f"{artist} {title}".strip()})):
            try:
                data = json.loads(E.http_get(url, headers=hdr, proxy=PROXY, timeout=15)[1])
            except Exception:
                continue
            hits = data if isinstance(data, list) else [data]
            if duration:
                hits.sort(key=lambda h: (not h.get("syncedLyrics"), abs((h.get("duration") or 0) - duration)))
            else:
                hits.sort(key=lambda h: not h.get("syncedLyrics"))
            if hits and (hits[0].get("syncedLyrics") or hits[0].get("plainLyrics")):
                break
        h = hits[0] if hits else {}
        if h.get("instrumental"):
            return {"synced": [], "text": "", "instrumental": True, "source": "LRCLIB"}
        if h.get("syncedLyrics"):
            return {"synced": _lrc_parse(h["syncedLyrics"]), "text": h.get("plainLyrics") or "", "source": "LRCLIB"}
        if h.get("plainLyrics"):
            return {"synced": [], "text": h["plainLyrics"], "source": "LRCLIB"}
        if browse_id:
            try:
                ly = yt().get_lyrics(browse_id) or {}
                if ly.get("lyrics"):
                    return {"synced": [], "text": ly["lyrics"], "source": ly.get("source") or "YouTube Music"}
            except Exception:
                pass
        return {"synced": [], "text": "", "source": ""}
    key = ("lyr", title.lower(), artist.lower())
    r = cached(key, 86400, go)
    if not r.get("synced") and not r.get("text") and not r.get("instrumental"):
        _cache.pop(key, None)          # don't remember a failed lookup (network hiccup)
    return r


def match(title, artist, duration=None):
    """Best YouTube Music song for a title/artist (used for Spotify tracks)."""
    def go():
        q = f"{artist} {title}".strip()
        res = yt().search(q, filter="songs", limit=8)
        best, best_score = None, -1
        tl, al = title.lower(), artist.lower().split(",")[0].strip()
        for r in res:
            t = track(r)
            if not t:
                continue
            score = 0
            if tl in t["title"].lower() or t["title"].lower() in tl:
                score += 3
            if al and al in t["artist"].lower():
                score += 3
            if duration and t["duration"] and abs(t["duration"] - duration) <= 4:
                score += 2
            if score > best_score:
                best, best_score = t, score
        return best
    return cached(("m", title.lower(), artist.lower()), 86400, go)


# --------------------------------------------------------------------------- favourites / history / for you
LIB_FILE = os.path.join(os.path.expanduser("~"), ".downloader", "music.json")
_lib_lock = threading.Lock()


def _lib():
    try:
        with open(LIB_FILE, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    d.setdefault("likes", [])
    d.setdefault("history", [])
    return d


def _lib_save(d):
    os.makedirs(os.path.dirname(LIB_FILE), exist_ok=True)
    tmp = LIB_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, LIB_FILE)


def _slim(t):
    return {k: t.get(k) for k in ("id", "title", "artist", "album", "duration", "thumb", "explicit")}


def likes():
    return _lib()["likes"]


def like(t, on=True):
    with _lib_lock:
        d = _lib()
        d["likes"] = [x for x in d["likes"] if x.get("id") != t.get("id")]
        if on and t.get("id"):
            d["likes"].insert(0, _slim(t) | {"added": time.time()})
        _lib_save(d)
        _cache.pop("foryou", None)
        return [x["id"] for x in d["likes"]]


def played(t):
    if not t.get("id"):
        return
    with _lib_lock:
        d = _lib()
        d["history"] = [_slim(t) | {"at": time.time()}] + [x for x in d["history"] if x.get("id") != t["id"]]
        del d["history"][200:]
        _lib_save(d)


def for_you():
    """Recommendation shelves from what you like and play: YouTube Music radio of your top seeds,
    mixed and with songs you already know filtered out."""
    def go():
        d = _lib()
        known = {x["id"] for x in d["likes"]} | {x["id"] for x in d["history"][:30]}
        # seeds: recent likes first, then most recently played; one per artist for variety
        seeds, artists = [], set()
        for x in d["likes"][:10] + d["history"][:20]:
            a = (x.get("artist") or "").split(",")[0].strip().lower()
            if x.get("id") and a not in artists:
                seeds.append(x)
                artists.add(a)
            if len(seeds) >= 4:
                break
        shelves, mix, seen = [], [], set(known)
        for s in seeds:
            try:
                rel = [t for t in up_next(s["id"])["tracks"] if t["id"] not in seen]
            except Exception:
                continue
            for t in rel:
                seen.add(t["id"])
            mix += rel[:8]
            if len(rel) >= 4:
                shelves.append({"title": f"Because you like {s['title']}", "items": rel[:16]})
        # interleave seeds for the main mix
        made = []
        for i in range(8):
            for s in shelves:
                if i < len(s["items"]):
                    made.append(s["items"][i])
        out = []
        if made:
            out.append({"title": "Made for you", "items": made[:24], "mix": True})
        if d["history"]:
            out.append({"title": "Recently played", "items": [dict(x, type="track") for x in d["history"][:16]]})
        return out + shelves[:3]
    return cached("foryou", 1200, go)


# --------------------------------------------------------------------------- Spotify
SPOTIFY_RX = re.compile(r"open\.spotify\.com/(?:intl-\w+/)?(track|album|playlist|artist|episode)/([A-Za-z0-9]+)")


def is_spotify(url):
    return bool(SPOTIFY_RX.search(url or ""))


def spotify(url):
    m = SPOTIFY_RX.search(url)
    kind, sid = m.group(1), m.group(2)

    def go():
        html = E.http_get(f"https://open.spotify.com/embed/{kind}/{sid}", headers={"Accept-Language": "en"}, proxy=PROXY)[1]
        data = json.loads(re.search(r'<script id="__NEXT_DATA__" type="application/json">(.+?)</script>', html, re.S).group(1))
        ent = data["props"]["pageProps"]["state"]["data"]["entity"]
        imgs = (ent.get("visualIdentity") or {}).get("image") or ent.get("coverArt", {}).get("sources") or []
        cover = max(imgs, key=lambda i: i.get("maxWidth") or i.get("width") or 0)["url"] if imgs else ""
        if kind == "track":
            artists = ", ".join(a.get("name", "") for a in ent.get("artists") or []) or ent.get("subtitle") or ""
            tracks = [{"title": ent.get("name") or ent.get("title"), "artist": artists,
                       "duration": (ent.get("duration") or 0) // 1000 or None, "thumb": cover}]
        else:
            tracks = [{"title": t.get("title"), "artist": t.get("subtitle") or "", "duration": (t.get("duration") or 0) // 1000 or None,
                       "thumb": cover} for t in ent.get("trackList") or [] if t.get("title")]
        return {"kind": kind, "title": ent.get("name") or ent.get("title") or "Spotify",
                "sub": ent.get("subtitle") or (ent.get("authors") or [{}])[0].get("name", "") if isinstance(ent.get("authors"), list) else ent.get("subtitle") or "",
                "thumb": cover, "tracks": tracks}
    return cached(("sp", kind, sid), 3600, go)


# --------------------------------------------------------------------------- local media
NATIVE_V = {"h264", "vp8", "vp9", "av1", "theora"}
NATIVE_A = {"aac", "mp3", "opus", "vorbis", "flac", "pcm_s16le", "pcm_s24le", "pcm_f32le", "pcm_u8", "alac"}
NATIVE_EXT = {".mp4", ".m4v", ".webm", ".mov", ".mp3", ".m4a", ".m4b", ".aac", ".ogg", ".oga", ".opus", ".wav", ".flac"}
AUDIO_EXT = {".mp3", ".m4a", ".m4b", ".aac", ".ogg", ".oga", ".opus", ".wav", ".flac", ".wma", ".ape", ".alac", ".aiff",
             ".aif", ".ac3", ".dts", ".amr", ".mka", ".wv", ".tta", ".mid", ".mp2", ".ra"}


def probe(path):
    ff = E.tool("ffprobe")
    if not ff:
        return None
    r = subprocess.run([ff, "-v", "error", "-show_entries", "format=duration:format_tags=title,artist:stream=codec_type,codec_name,width,height:stream_disposition=attached_pic",
                        "-of", "json", path], capture_output=True, text=True, timeout=30, creationflags=E.NO_WINDOW,
                       encoding="utf-8", errors="replace")
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None


def media_plan(path):
    """How to play a local file: natively, or through live FFmpeg conversion."""
    info = probe(path) or {}
    streams = info.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    ext = os.path.splitext(path)[1].lower()
    fmt = info.get("format") or {}
    tags = {k.lower(): v for k, v in (fmt.get("tags") or {}).items()}
    dur = float(fmt.get("duration") or 0) or None
    is_video = bool(v) and ext not in AUDIO_EXT
    vc, ac = (v or {}).get("codec_name"), (a or {}).get("codec_name")
    native = ext in NATIVE_EXT and (not is_video or vc in NATIVE_V) and (not a or ac in NATIVE_A)
    if ext == ".mov" and vc not in ("h264",):
        native = False
    return {"video": is_video, "native": native, "duration": dur, "vcodec": vc, "acodec": ac,
            "width": (v or {}).get("width"), "height": (v or {}).get("height"),
            "vcopy": vc in ("h264",), "acopy": ac in ("aac", "mp3"), "has_audio": bool(a),
            "title": tags.get("title") or re.sub(r"\s*\[[\w-]{11}\]$", "", os.path.splitext(os.path.basename(path))[0]),
            "artist": tags.get("artist") or ""}


def cover_art(path):
    """Embedded cover (data URL) for audio files, if any."""
    ff = E.tool("ffmpeg")
    if not ff:
        return ""
    r = subprocess.run([ff, "-v", "error", "-i", path, "-an", "-frames:v", "1", "-vf", "scale=400:-1", "-f", "mjpeg", "pipe:1"],
                       capture_output=True, timeout=20, creationflags=E.NO_WINDOW)
    if r.returncode == 0 and r.stdout:
        import base64
        return "data:image/jpeg;base64," + base64.b64encode(r.stdout).decode()
    return ""
