<div align="center">

# reverse-engineer-viral-video

[![Agent Skill](https://img.shields.io/badge/Agent-Skill-7c3aed)](skills/reverse-engineer-viral-video/SKILL.md)
[![Claude Code](https://img.shields.io/badge/Claude_Code-compatible-8b5cf6)](#claude-code)
[![Codex](https://img.shields.io/badge/Codex-compatible-111827)](#codex)
[![Cursor](https://img.shields.io/badge/Cursor-compatible-111827)](#any-agent)
[![Gemini CLI](https://img.shields.io/badge/Gemini_CLI-compatible-1a73e8)](#any-agent)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![GitHub stars](https://img.shields.io/github/stars/Whynot63/reverse-engineer-viral-video?style=flat)](https://github.com/Whynot63/reverse-engineer-viral-video/stargazers)

**An [Agent Skill](https://agentskills.io) that downloads a YouTube Shorts, Instagram Reels or TikTok video with its metadata and captions.**

Works with any agent that supports Agent Skills. It is plain instructions and one Python script, with no model-specific parts.

</div>

> Status: early. The download script has not yet been run against the live platforms.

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
Download this reel and show me its caption and view count: https://www.instagram.com/reel/...
```

Or call it by name: `/reverse-engineer-viral-video <link>` in Claude Code, `$reverse-engineer-viral-video <link>` in Codex.

## What it does

Downloads one video and returns the file, the platform metadata and the captions.

| Source | Works without login | Notes |
| --- | --- | --- |
| YouTube Shorts | Yes | Captions are downloaded too: the creator's, or auto captions in the original language |
| TikTok | Usually | Needs browser impersonation (`curl-cffi`) |
| Instagram Reels | Sometimes | Instagram often demands a login; see below |
| Local video file | Always | `.mp4`, `.mov`, `.m4v`, `.webm`, `.mkv`; no platform metadata |

### The script

The agent runs it for you, and you can run it yourself:

```bash
python3 skills/reverse-engineer-viral-video/scripts/fetch_video.py "<link or path to a video file>" --out ./work
```

It prints one JSON object. On success:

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

On failure it exits with status 1 and prints `{"ok": false, "error": "<kind>", "message": "...", "hint": "..."}`.

| Option | Default | Meaning |
| --- | --- | --- |
| `--out DIR` | a new temp directory | Where to put the files |
| `--max-duration SEC` | `300` | Refuse longer videos |
| `--cookies-from-browser BROWSER` | off | Use the login session from `chrome`, `safari`, `firefox`, ... |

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

The script fails with `login_required`. There are two ways forward:

- Save the video from the app (Share, then Save video) and pass the file path. This always works.
- Re-run with `--cookies-from-browser chrome`. This reads the login session from your browser, and Instagram can flag accounts used for automated requests, so use a spare account.

The script never reads browser cookies unless that option is passed, and the skill tells the agent to ask you first.

## Requirements

- An agent that can run shell commands.
- Python 3.9 or newer.
- [ffmpeg](https://ffmpeg.org/download.html) on `PATH`.
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) with the `curl-cffi` extra:

  ```bash
  uv tool install "yt-dlp[default,curl-cffi]"
  ```

  If yt-dlp is not installed but [uv](https://docs.astral.sh/uv/) is, the script runs yt-dlp through uv on its own.
- [Deno](https://deno.com), which yt-dlp needs for YouTube.

Keep yt-dlp up to date: platforms change their defences every few weeks, and an old version is the first cause of failures.

## Layout

```
.
├── README.md
├── LICENSE
├── .claude-plugin/              Claude Code plugin and marketplace manifests
├── .codex-plugin/               Codex plugin manifest
├── .agents/plugins/             Codex marketplace manifest
└── skills/
    └── reverse-engineer-viral-video/
        ├── SKILL.md             the skill, in the Agent Skills format
        ├── agents/openai.yaml   display name and default prompt for Codex
        └── scripts/
            └── fetch_video.py
```

## Note

Downloading other people's videos can be against a platform's terms of service. Use this for studying a video, not for re-uploading it.

## License

[MIT](LICENSE).
