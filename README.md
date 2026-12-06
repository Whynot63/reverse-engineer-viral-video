<div align="center">

# reverse-engineer-viral-video

[![Agent Skill](https://img.shields.io/badge/Agent-Skill-7c3aed)](skills/reverse-engineer-viral-video/SKILL.md)
[![Claude Code](https://img.shields.io/badge/Claude_Code-compatible-8b5cf6)](#claude-code)
[![Codex](https://img.shields.io/badge/Codex-compatible-111827)](#codex)
[![Cursor](https://img.shields.io/badge/Cursor-compatible-111827)](#any-agent)
[![Gemini CLI](https://img.shields.io/badge/Gemini_CLI-compatible-1a73e8)](#any-agent)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![GitHub stars](https://img.shields.io/github/stars/Whynot63/reverse-engineer-viral-video?style=flat)](https://github.com/Whynot63/reverse-engineer-viral-video/stargazers)

**Reverse engineer any viral video. Send a YouTube Shorts, Instagram Reels or TikTok link and get a scene-by-scene script and a storyboard: what is shown, said and written on screen.**

An [Agent Skill](https://agentskills.io) that works with any agent supporting the format. It is plain instructions and four Python scripts, with no model-specific parts.

</div>

![A storyboard of four panels: a close-up with a title, a medium shot with a phone on a tripod, a wide shot of two people, and a phone screen](assets/storyboard-example.svg)

## Install

Pick one.

### Any agent

With the [`skills`](https://github.com/vercel-labs/skills) CLI, for Codex, Cursor, Copilot, Gemini CLI, Claude Code and other Agent Skills hosts:

```bash
npx skills add Whynot63/reverse-engineer-viral-video -g
```

`-g` installs it for your user, across all projects. Drop it to install into the current project only. Add `-a <agent>` to target one agent, for example `-a cursor`.

### Claude Code

As a plugin, which updates itself:

```
/plugin marketplace add Whynot63/reverse-engineer-viral-video
/plugin install reverse-engineer-viral-video@whynot63
```

### Codex

```bash
codex plugin marketplace add Whynot63/reverse-engineer-viral-video
```

### By hand

Copy the skill folder into your agent's skills directory:

```bash
git clone https://github.com/Whynot63/reverse-engineer-viral-video
```

```bash
mkdir -p ~/.agents/skills && cp -r reverse-engineer-viral-video/skills/reverse-engineer-viral-video ~/.agents/skills/
```

Claude Code reads `~/.claude/skills/` instead of `~/.agents/skills/`.

## Use

Send a link and ask in your own words; the agent picks the skill up by itself:

```
Reverse engineer this reel into a script: https://www.instagram.com/reel/...
```

Or call it by name: `/reverse-engineer-viral-video <link>` in Claude Code, `$reverse-engineer-viral-video <link>` in Codex.

## What it does

1. **Downloads** the video with its metadata and captions.
2. **Splits it into scenes** and saves still frames from each one.
3. **Gets the words** with timestamps, from captions or by transcribing the audio locally.
4. **Writes the script**: the agent looks at the frames, reads the transcript and fills one row per scene.
5. **Builds the storyboard**: one panel per scene with its frame, shot size, on-screen text and spoken words.

| # | Time | Visual | Spoken | On-screen text |
| --- | --- | --- | --- | --- |
| 1 | 0:00–0:02 | Close-up, woman looks into the camera, kitchen behind her | "You are doing this wrong." | "3 MISTAKES" in large white type, centre |
| 2 | 0:02–0:07 | Medium shot, she holds up a phone on a tripod | "Here are three mistakes everyone makes when they film short videos." | — |

Steps 1 to 3 and the rendering in step 5 are scripts the agent runs for you. You can also run them yourself; each prints one JSON object, and on failure exits with status 1 and prints `{"ok": false, "error": "<kind>", "message": "...", "hint": "..."}`.

## 1. Download

| Source | Works without login | Notes |
| --- | --- | --- |
| YouTube Shorts | Yes | Captions are downloaded too: the creator's, or auto captions in the original language |
| TikTok | Usually | Needs browser impersonation (`curl-cffi`) |
| Instagram Reels | Sometimes | Instagram often demands a login; see below |
| Local video file | Always | `.mp4`, `.mov`, `.m4v`, `.webm`, `.mkv`; no platform metadata |

```bash
python3 skills/reverse-engineer-viral-video/scripts/fetch_video.py "<link or path to a video file>" --out ./work
```

On success:

```json
{
  "ok": true,
  "platform": "youtube",
  "video": "/abs/path/Youtube_abc123.mp4",
  "info_json": "/abs/path/Youtube_abc123.info.json",
  "subtitles": ["/abs/path/Youtube_abc123.en-orig.vtt"],
  "subtitles_auto": true,
  "metadata": {"title": "...", "uploader": "...", "duration": 27, "view_count": 1200000},
  "warnings": []
}
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--out DIR` | a new temp directory | Where to put the files |
| `--max-duration SEC` | `300` | Refuse longer videos |

| `error` | Meaning |
| --- | --- |
| `missing_dependency` | yt-dlp or ffmpeg is not installed |
| `unsupported_url` | Not a YouTube, Instagram or TikTok link, and not a video file |
| `login_required` | The platform demanded a login or rate-limited the request |
| `private` | The video is private |
| `geo_blocked` | The video is blocked in this region |
| `too_long` | Longer than `--max-duration` |
| `not_found` | Deleted, or the link is wrong |
| `download_failed` | Anything else; updating yt-dlp is the usual fix |

### When a platform asks for a login

The script fails with `login_required`. Save the video from the app (Share, then Save video) and pass the file path. This always works.

The script never reads browser cookies or any other login data.

## 2. Split into scenes

```bash
python3 skills/reverse-engineer-viral-video/scripts/split_scenes.py "<video>" --out ./work
```

Finds the cuts with ffmpeg's scene-change detector and saves JPEG frames to `./work/frames/`. Every scene gets its first frame, long scenes get one more every 2 seconds, and the first 3 seconds are sampled every half second, because that is where the hook is. A video with no cuts is treated as one scene and sampled the same way.

```json
{
  "ok": true,
  "duration": 14.5,
  "detection": "cuts",
  "scene_count": 4,
  "frame_count": 12,
  "scenes": [
    {"index": 1, "start": 0.0, "end": 2.0, "duration": 2.0,
     "frames": [{"time": 0.1, "path": "/abs/path/frames/s01_0000.10.jpg"}]}
  ]
}
```

The same JSON is written to `./work/scenes.json`.

| Option | Default | Meaning |
| --- | --- | --- |
| `--out DIR` | a new temp directory | Where to put `scenes.json` and `frames/` |
| `--threshold N` | `0.3` | Cut sensitivity from 0 to 1; lower finds more cuts |
| `--interval SEC` | `2.0` | Gap between extra frames inside a scene |
| `--max-frames N` | `40` | Upper limit on saved frames; sampling is thinned to fit |
| `--width PX` | `768` | Maximum frame width |

## 3. Get the words

```bash
python3 skills/reverse-engineer-viral-video/scripts/transcribe.py "<video>" --scenes ./work/scenes.json --out ./work
```

With `--subtitles <file.vtt>` it reads a caption file, such as the one the download step returns for YouTube. Without it, the audio is transcribed on your machine with [faster-whisper](https://github.com/SYSTRAN/faster-whisper); nothing is sent to a server. The speech model is downloaded on first use.

```json
{
  "ok": true,
  "source": "whisper",
  "language": "en",
  "segments": [
    {"start": 0.0, "end": 1.36, "text": "You are doing this wrong.", "scene": 1}
  ],
  "text": "You are doing this wrong. ..."
}
```

The same JSON is written to `./work/transcript.json`. `scene` is the scene each segment falls in.

| Option | Default | Meaning |
| --- | --- | --- |
| `--subtitles FILE` | none | Use this `.vtt` or `.srt` file instead of transcribing |
| `--scenes FILE` | none | `scenes.json` from the previous step, to tag segments with scenes |
| `--out DIR` | a new temp directory | Where to put `transcript.json` |
| `--language CODE` | detect | Spoken language, such as `en` or `ru` |
| `--model NAME` | `small` | Whisper model: `tiny`, `base`, `small`, `medium`, `large-v3` |

## 4. Write the script

This step is the agent's own work, guided by [SKILL.md](skills/reverse-engineer-viral-video/SKILL.md): it views every frame, matches the transcript to the scenes and writes the table shown above, with a header of the video's title, author and numbers.

## 5. Build the storyboard

The agent describes each scene in a short JSON file: the frame that shows it best, shot size, on-screen text and camera movement. A script lays the panels out with the real frame as the reference picture of each scene.

A panel without a frame is drawn as a diagram instead, from the same set of figures, icons and backdrops: the place, where people stand, which way they face and what they hold, and the objects that matter. The picture at the top of this page is drawn that way.

```bash
python3 skills/reverse-engineer-viral-video/scripts/render_storyboard.py ./work/storyboard.json
```

It writes `storyboard.svg` and `storyboard.html` next to the JSON. The picture at the top of this page was drawn from [assets/storyboard-example.json](assets/storyboard-example.json).

```json
{
  "title": "3 mistakes in short videos",
  "aspect": "9:16",
  "panels": [
    {
      "time": "0:00–0:02",
      "shot": "close-up",
      "setting": "kitchen",
      "backdrop": "room",
      "subjects": [{"x": "center", "facing": "camera", "hair": "long", "action": "points at the camera"}],
      "objects": [{"icon": "window", "x": 82, "y": 16, "size": "small"}],
      "overlay": [{"text": "3 MISTAKES", "position": "top"}],
      "camera": "zoom-in",
      "spoken": "You are doing this wrong."
    }
  ]
}
```

| Field | Values |
| --- | --- |
| `aspect` | width:height of the frame, from `scenes.json`; default `9:16` |
| `frame` | path to a frame image, absolute or relative to the JSON; it becomes the picture, and `backdrop`, `subjects` and `objects` are not drawn |
| `shot` | `close-up`, `medium`, `wide` |
| `backdrop` | `room`, `street`, `nature`, `car`, `tabletop` |
| `subjects[]` | people: `x` (`left`, `center`, `right`, or 0–100), `facing` (`camera`, `away`, `left`, `right`), `hair` (`short`, `long`), `pose` (`standing`, `sitting`), `holds` (an icon or a drawing), optional `label` and `action` |
| `objects[]` | things: `icon` or `draw`, `label`, `x` and `y` (`left`/`center`/`right`, `top`/`middle`/`bottom`, or 0–100), `size` (`small`, `medium`, `large`), `layer` (`behind`, `front`). With neither, `shape` (`box`, `round`, `bar`) is drawn with the label inside |
| `overlay[]` | on-screen text: `text`, `position` (`top`, `center`, `bottom`) |
| `camera` | `static`, `zoom-in`, `zoom-out`, `pan-left`, `pan-right`, `tilt-up`, `tilt-down`, `handheld`, `follow` |
| `setting`, `time`, `spoken`, `note` | free text shown under the panel |

Icons: `bag`, `bed`, `book`, `bottle`, `box`, `building`, `camera`, `car`, `chair`, `clock`, `clothes`, `cosmetics`, `cup`, `document`, `door`, `glass`, `keyboard`, `lamp`, `laptop`, `microphone`, `mirror`, `money`, `pet`, `phone`, `plant`, `plate`, `screen`, `sofa`, `sun`, `table`, `tablet`, `tree`, `wheel`, `window`.

When no icon fits, the agent draws the thing itself: `draw` is a list of SVG path strings on a 100 × 100 grid, such as `["M20 80 L50 20 L80 80 Z"]`. The script scales it and draws it with the same lines as the icons. Only path data is accepted.

Unknown fields, unknown values and panels with nothing drawn are reported in `warnings`.

| Option | Default | Meaning |
| --- | --- | --- |
| `--out DIR` | next to the JSON | Where to put the two files |
| `--list-icons` | | Print the icon and backdrop names |
| `--columns N` | `4` for vertical video, `3` otherwise | Panels per row |

## Requirements

- An agent that can run shell commands and view image files.
- Python 3.9 or newer.
- [ffmpeg](https://ffmpeg.org/download.html) on `PATH`.
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) with the `curl-cffi` extra:

  ```bash
  uv tool install "yt-dlp[default,curl-cffi]"
  ```

  If yt-dlp is not installed but [uv](https://docs.astral.sh/uv/) is, the script runs yt-dlp through uv on its own.
- [Deno](https://deno.com), which yt-dlp needs for YouTube.
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper), only for videos without captions. If it is not installed but uv is, the script runs it through uv on its own.

Keep yt-dlp up to date: platforms change their defences every few weeks, and an old version is the first cause of failures.

## Layout

```
.
├── README.md
├── LICENSE
├── assets/                      example storyboard for this page
├── .claude-plugin/              Claude Code plugin and marketplace manifests
├── .codex-plugin/               Codex plugin manifest
├── .agents/plugins/             Codex marketplace manifest
└── skills/
    └── reverse-engineer-viral-video/
        ├── SKILL.md             the skill, in the Agent Skills format
        ├── agents/openai.yaml   display name and default prompt for Codex
        └── scripts/
            ├── fetch_video.py
            ├── split_scenes.py
            ├── transcribe.py
            └── render_storyboard.py
```

## Note

Downloading other people's videos can be against a platform's terms of service. Use this for studying a video, not for re-uploading it.

## License

[MIT](LICENSE).
