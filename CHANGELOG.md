# Changelog

## 1.2.0

### New
- **Search suggestions** while you type in the YouTube, SoundCloud and Music search boxes (arrow keys + Enter, or click).
- **Lyrics saved with downloaded songs**: embedded in the file's tags and as a synced `.lrc` file next to the song (Settings › Extras).
- **Autoplay**: when a song or list ends, similar songs keep playing.
- **Security**
  - Tor **kill switch**: while Tor is on but not connected, the app blocks traffic instead of using your real IP.
  - With Tor on, everything in the main window (pictures, previews) also goes through Tor after a restart, with WebRTC IP leaks blocked.
  - The main window can't be navigated to outside pages; links open in the Private Browser.
  - **Wipe my traces**: deletes download/play history, sign-ins, browser data and caches.
  - Updates download through Tor when it's on.

### Fixed
- Songs failing with "can't be played": YouTube refuses brand-new stream links for a second or two, and the app now waits and retries.
- Tor stuck at "Connecting… 0%" with bridges (bridge program path), and after a crash (a leftover Tor locked its folder). If one method doesn't connect, the app tries obfs4, Snowflake and direct by itself.
- Music search, radio and streaming through Tor (YouTube Music sends empty results to Tor, so the app falls back to YouTube).
- App sometimes failing to start when Tor was on.

## 1.1.0
- Private Browser inside the app, free Tor IP hiding, Favourites and For you, new now-playing screen, in-app sign-in, synced lyrics fixes.

## 1.0.0
- First release.
