# mpv-subtitle-history

A subtitle history window for [mpv](https://mpv.io) on Windows.

When a video plays, a second window opens beside it and lists every subtitle line
that has been spoken so far, with its timestamp. Nothing after the current
position is ever shown, so it is spoiler-free. If you missed a line or didn't
catch a name, glance at the window or press Ctrl+F instead of rewinding.

<!-- Add your own screenshot here, e.g. docs/screenshot.png -->
<!-- ![The viewer next to mpv](docs/screenshot.png) -->

## Features

- **Always in sync.** The window holds exactly the lines spoken up to the
  current position. Seek forward and the skipped lines are filled in; seek back
  and later lines disappear.
- **Works with embedded and external subtitles.** Text tracks inside `.mkv`
  files and separate `.srt` files are both supported, and the window follows
  you when you switch tracks.
- **Search.** Ctrl+F finds text in everything said so far, and wraps around at
  the end.
- **Latest line highlighted**, with a **↓ Latest** button to jump back after
  scrolling up or searching.
- **Two columns:** timestamps on the left, dialogue on the right. Copying
  (Ctrl+C) copies only the dialogue.
- **Easy on the eyes:** sepia background, Consolas font, dark title bar, slim
  Firefox-style scrollbar. All of it is configurable.
- **Doesn't interrupt playback.** Subtitles are extracted in the background.

## Requirements

| | Notes |
|---|---|
| **Windows 10 or 11** | The viewer runs elsewhere, but the launch command and dark title bar are Windows-specific. |
| **mpv** | Tested with mpv 0.34 (the shinchiro Windows build). Lua scripting must be enabled, which it is in standard builds. |
| **Python 3** with tkinter | Tested with Python 3.12. The python.org installer includes tkinter. Tick **"Add python.exe to PATH"** when installing. |
| **ffmpeg** | Must be on your PATH, e.g. `winget install Gyan.FFmpeg`. Used to read the full subtitle track. |

Check them from a Command Prompt:

```
python --version
where pythonw
where ffmpeg
```

## Installation

1. Find your mpv config folder. It is usually `%APPDATA%\mpv` (paste that into
   Explorer's address bar). If you use a portable mpv, it is the
   `portable_config` folder next to `mpv.exe`.
2. Copy the two folders from this repository into it:

   ```
   %APPDATA%\mpv\
   ├── scripts\
   │   └── subtitle-history.lua
   └── subtitle-history\
       └── viewer.py
   ```

   The viewer has its own folder rather than living in `scripts\`. mpv tries to
   load everything in `scripts\` and would complain about a `.py` file.
3. Start a video with text subtitles. The viewer window opens by itself.

## Usage

| Key / action | What it does |
|---|---|
| **Ctrl+F** | Open the search bar |
| **Enter** / **F3** | Next match (wraps to the first after the last) |
| **Shift+Enter** / **Shift+F3** | Previous match |
| **Esc** | Close the search bar |
| **↓ Latest** button | Jump back to the newest line and resume following |
| **Ctrl+C** | Copy the selected dialogue, without timestamps |

Scrolling up, or searching, stops the window from following new lines so you
can read in peace. Click **↓ Latest**, or scroll back to the bottom, to follow
again.

The script also writes a `<video name>.subs.log` file next to each video. The
viewer reads this file. It's plain text, so you can open it in any editor.

## Configuration

**Script** (`scripts/subtitle-history.lua`, top of the file):

| Option | Default | Meaning |
|---|---|---|
| `PYTHON` | `"pythonw"` | Command that runs the viewer. Use `"python"` to see the viewer's errors in a console. |
| `VIEWER` | `"~~/subtitle-history/viewer.py"` | Where the viewer lives. `~~/` is mpv's config folder. |
| `FFMPEG` | `"ffmpeg"` | ffmpeg command, or a full path to `ffmpeg.exe`. |
| `LOG_SUFFIX` | `".subs.log"` | Added to the video's file name to make the log file's name. |
| `EXTRACT_DELAY` | `1` | Seconds to wait after a subtitle track change before extracting. Avoids extracting every track you skip past. |
| `SYNC_INTERVAL` | `0.25` | Seconds between window updates. |

**Viewer** (`subtitle-history/viewer.py`, top of the file):

| Option | Default | Meaning |
|---|---|---|
| `BG` / `FG` | `#F4ECD8` / `#111111` | Background and text colour |
| `TIMESTAMP_FG` | `#383737` | Timestamp column colour |
| `LATEST_BG` | `#E6D3A3` | Highlight behind the latest line |
| `MATCH_BG` / `CURRENT_MATCH_BG` | `#F3D67A` / `#E89A3C` | Search highlights |
| `THUMB`, `THUMB_HOVER`, `THUMB_WIDTH`, `THUMB_WIDTH_HOVER` | | Scrollbar thumb look |
| `TITLE_BAR_BG` | `#303030` | Title bar colour. Applies on Windows 11 only; Windows 10 uses its own dark grey. |
| `FONT_FAMILY` / `FONT_SIZE` | `Consolas` / `13` | Font |
| `COLUMN_GAP` | `18` | Pixels between the timestamp and text columns |

## How it works

1. **On file load**, the script creates `<video>.subs.log` next to the video and
   starts the viewer, which watches that file.
2. **Live lines.** Each subtitle mpv shows is appended to the file straight
   away, using mpv's `sub-text` property.
3. **Full track.** About a second after the subtitle track is settled, the
   script runs `ffmpeg` in the background to extract the whole track as SRT, and
   parses it into a list of cues. Embedded tracks are found through mpv's
   `track-list` (`ff-index`); external `.srt` files are read directly. On a
   large `.mkv` this can take ~15 seconds, and the live lines cover that gap.
4. **Sync.** Once the cue list is ready, the script keeps the file equal to
   "every cue that has started by now" (respecting `sub-delay`). After normal
   playback or a forward seek it appends, and after a backward seek it rewrites.
5. **The viewer** checks the file a few times a second. If the text only grew,
   it adds the new lines. If it was rewritten, it redraws everything.

## Limitations

- **Image-based subtitles** (Blu-ray PGS `hdmv_pgs_subtitle`, DVD
  `dvd_subtitle`) are pictures, not text, so there's nothing to show. The script
  logs a warning and skips them.
- **One viewer window per video.** Close old ones yourself; they don't close
  when mpv quits.
- **`.subs.log` files are left next to your videos.** Delete them whenever you
  like; they're recreated on the next play.
- **Network streams** (YouTube URLs etc.) have no folder to write the log into.
- Formatting such as italics is stripped; the viewer shows plain text.

## Troubleshooting

Run mpv from a Command Prompt so you can see the script's messages:

```
mpv.com --msg-level=all=warn,subtitle-history=info "C:\path\to\video.mkv"
```

| Message / symptom | Fix |
|---|---|
| `ffmpeg failed: ... init ...` | mpv can't find ffmpeg. Check `where ffmpeg`, open a new Command Prompt after installing, or sign out and back in. Alternatively set `FFMPEG` to the full path. |
| No viewer window appears | Check `where pythonw`. Set `PYTHON = "python"` to get a console with the viewer's error message. |
| `track N is image-based` | The selected track is a picture-based subtitle. Pick a text track with `j`. |
| Lines appear but don't update after seeking | Wait a few seconds for `parsed N cues` in the log. Until then only live lines are shown. |
| Playback stutters while extracting | Enable hardware decoding: add `hwdec=auto-safe` to `mpv.conf`. |

You can test the viewer on its own:

```
python "%APPDATA%\mpv\subtitle-history\viewer.py" "C:\path\to\video.mkv.subs.log"
```

This plugin was developed AI-Native. I designed and tested it; much of the code was written in AI.