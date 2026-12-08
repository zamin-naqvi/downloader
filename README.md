<div align="center">

<img src="docs/logo.png" width="128" alt="Downloader logo">

# Downloader

**Download video and music from 1,800+ sites in the best quality there is.**<br>
A clean, macOS-style desktop app for Windows with an ad-free YouTube feed, a YouTube Music player with synced lyrics,<br>
a universal media player and a private Chromium browser.

[![Release](https://img.shields.io/github/v/release/zamin-naqvi/downloader?color=ff5a5f&label=release)](https://github.com/zamin-naqvi/downloader/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/zamin-naqvi/downloader/total?color=ff5a5f)](https://github.com/zamin-naqvi/downloader/releases)
![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-555)
![Python](https://img.shields.io/badge/python-3.12-3776ab)
[![License](https://img.shields.io/github/license/zamin-naqvi/downloader?color=555)](LICENSE)

[**Download for Windows**](https://github.com/zamin-naqvi/downloader/releases/latest/download/Downloader-win64.zip) · [Features](#features) · [Screenshots](#screenshots) · [Build from source](#build-from-source)

<img src="docs/screenshots/download.png" alt="Downloader main window" width="900">

</div>

---

## Features

### Download anything
- **1,800+ sites**: YouTube, TikTok, Instagram, X, Facebook, Reddit, Twitch, Vimeo, SoundCloud, Dailymotion, Bilibili and many more.
- **Always the best quality**: up to 8K, 60 fps and HDR. The best video and best audio are merged without re-encoding.
- **Pick exactly what you want**: every resolution with its codec and file size, audio-only as MP3, M4A, FLAC, WAV, Opus or the original stream, and MP4 or MKV output.
- **Playlists and channels**: choose the items you want and download them all in one click.
- **Spotify links**: paste a track, album or playlist and the songs are matched on YouTube Music, then played or downloaded there. Spotify's own audio is DRM-locked.
- **Six engines with automatic fallback**: when one engine can't handle a link, the next one tries.

| Engine | Used for |
|---|---|
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | Main engine, 1,800+ sites |
| [Streamlink](https://streamlink.github.io) | Recording live streams (Twitch, Kick, YouTube Live) |
| [lux](https://github.com/iawia002/lux) | Fast Go engine, strong on Asian sites |
| [gallery-dl](https://github.com/mikf/gallery-dl) | Posts with images and videos on social and art sites |
| [you-get](https://github.com/soimort/you-get) | Extra extractors |
| Direct catcher | Finds `.m3u8` / `.mpd` / `.mp4` streams on any page and pulls them with FFmpeg |

- **Fast**: multi-connection downloads with [aria2](https://aria2.github.io), parallel fragment downloads, resume after a stop, and a queue with up to 8 downloads at once.
- **Extras**: embedded cover art, chapters, subtitles and metadata, clipboard link detection, drag-and-drop, and importing links from a text file.

### Feed: YouTube without ads
- Browse and search YouTube with infinite scroll, category chips and suggestions based on what you download.
- An **ad-free player** with no tracking that plays up to 4K. Streams go through a local proxy, so no YouTube scripts ever load.
- Hover the seek bar to preview frames, choose quality and speed, use picture-in-picture, chapters, and "more from this channel".

### Music
- **YouTube Music** home, charts, new releases, search, albums, artists and playlists.
- A player bar with queue, shuffle, repeat, radio ("up next") and media keys.
- A **full-screen now-playing view** with large cover art and a blurred background, and **synced lyrics** that scroll and highlight the current line, Apple Music style.
- Download single songs or whole albums as tagged MP3s with cover art.

### Player: plays every format
- MP4, MKV, WebM, AVI, MOV, WMV, FLV, TS and 3GP; H.264, HEVC, VP9 and AV1; MP3, FLAC, WAV, M4A, Opus, WMA, AC-3, DTS, APE and more.
- Formats Windows can't decode are converted live with FFmpeg, so seeking still works.
- Edge-to-edge full screen and frame previews on the seek bar.
- Optional: show the songs in your Windows **Music** folder (off by default).

### Private Browser
- A Chromium (WebView2) browser with tabs, plus a **Download** button that grabs the video on the page or any stream it detected.
- **Blocks trackers and ads** (65k-domain blocklist plus Edge's Strict tracking prevention) and blocks pop-ups.
- **Fingerprint protection**: canvas, WebGL and audio noise, and hidden hardware details.
- HTTPS-only mode, WebRTC IP-leak protection, Global Privacy Control and Do Not Track.
- InPrivate sessions that **forget everything on close**, and an optional proxy or Tor (`socks5://127.0.0.1:9050`).

### Built-in safety and updates
- **Block adult sites** (on by default, 100k+ domains) in downloads, the feed and the browser.
- **In-app updates**: the app checks GitHub Releases and installs new versions in one click.

### Design
- A clean macOS-style interface with light and dark mode that can follow Windows.
- A floating sidebar you can collapse, Windows-style title bar buttons and a full menu bar (File, Edit, View, Go, Downloads, Help).
- Inter font, Lucide icons and real brand logos.

## Screenshots

| | |
|---|---|
| ![Download](docs/screenshots/download.png) | ![Feed](docs/screenshots/feed.png) |
| **Download**: every quality with codec and size | **Feed**: ad-free YouTube |
| ![Music](docs/screenshots/music.png) | ![Now playing](docs/screenshots/now-playing.png) |
| **Music**: YouTube Music home | **Now playing**: synced lyrics |
| ![Music search](docs/screenshots/music-search.png) | ![Player](docs/screenshots/player.png) |
| **Music search** and the player bar | **Player**: every format |
| ![Browser](docs/screenshots/browser.png) | ![Downloads](docs/screenshots/downloads.png) |
| **Private Browser** | **Downloads** queue |
| ![Dark mode](docs/screenshots/music-dark.png) | ![Settings](docs/screenshots/settings-dark.png) |
| **Dark mode** | **Settings** |

## Install

1. Download **[Downloader-win64.zip](https://github.com/zamin-naqvi/downloader/releases/latest/download/Downloader-win64.zip)** from the latest release.
2. Unzip it anywhere and run `Downloader.exe`.

Everything is bundled: Python, FFmpeg, aria2, lux and a JavaScript runtime. Requires Windows 10 or 11 with the WebView2 runtime, which is preinstalled on Windows 11.

## Build from source

```powershell
git clone https://github.com/zamin-naqvi/downloader.git
cd downloader
python -m pip install -r requirements.txt pyinstaller
powershell -ExecutionPolicy Bypass -File tools\get-bins.ps1   # ffmpeg, aria2, lux, QuickJS -> bin\
python app.py                                                 # run from source
build.bat                                                     # build dist\Downloader\Downloader.exe
```

## Publishing an update

```powershell
release.bat 1.1.0 "New: ... Fixed: ..."
```

This command bumps `version.py`, builds, zips and creates the GitHub release. Every installed copy then shows an **Update available** banner, downloads the new version and restarts into it.

## Project layout

| File | What it does |
|---|---|
| `app.py` | Backend API for the UI: analysing links, downloads, feed, settings |
| `engines.py` | Fallback engines, bundled tools, blocklists |
| `music.py` | YouTube Music, Spotify matching, lyrics (LRCLIB), local media probing |
| `streamproxy.py` | Local media server: stream proxy, parallel song cache, live FFmpeg conversion, thumbnails |
| `browser.py` | Private tabbed WebView2 browser |
| `updater.py` | GitHub Releases updater |
| `ui/` | HTML, CSS and JS interface (`app.js`, `music.js`, `player.js`, `update.js`) |

## Disclaimer

Downloader is for downloading content you have the right to download: your own uploads, public domain and Creative Commons works, or content whose owner allows downloads. Respect copyright and each site's terms of service. DRM-protected services (Netflix, Disney+, Spotify audio, etc.) are not supported and won't be.

## Credits

Built on [yt-dlp](https://github.com/yt-dlp/yt-dlp), [FFmpeg](https://ffmpeg.org), [pywebview](https://pywebview.flowrl.com), [ytmusicapi](https://github.com/sigma67/ytmusicapi), [LRCLIB](https://lrclib.net), [Streamlink](https://streamlink.github.io), [gallery-dl](https://github.com/mikf/gallery-dl), [lux](https://github.com/iawia002/lux), [you-get](https://github.com/soimort/you-get), [aria2](https://aria2.github.io), [QuickJS](https://github.com/quickjs-ng/quickjs), [HaGeZi blocklists](https://github.com/hagezi/dns-blocklists), [Inter](https://rsms.me/inter/), [Lucide](https://lucide.dev) and [Simple Icons](https://simpleicons.org).

<div align="center"><sub>Made by <a href="https://github.com/zamin-naqvi">@zamin-naqvi</a></sub></div>
