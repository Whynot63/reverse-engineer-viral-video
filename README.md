# Reverse Engineer Viral Video

A skill for Claude that downloads a short-form video from a link, with its metadata and captions.

## Downloading a video

```bash
python3 scripts/fetch_video.py "<link or path to a video file>" --out ./work
```

The script prints one JSON object. On success:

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

### Supported sources

| Source | Works without login | Notes |
| --- | --- | --- |
| YouTube Shorts | Yes | Captions are downloaded too: the creator's, or auto captions in the original language |
| TikTok | Usually | Needs browser impersonation (`curl-cffi`) |
| Instagram Reels | Sometimes | Instagram often demands a login; see below |
| Local video file | Always | `.mp4`, `.mov`, `.m4v`, `.webm`, `.mkv`; no platform metadata |

### Options

| Option | Default | Meaning |
| --- | --- | --- |
| `--out DIR` | a new temp directory | Where to put the files |
| `--max-duration SEC` | `300` | Refuse longer videos |
| `--cookies-from-browser BROWSER` | off | Use the login session from `chrome`, `safari`, `firefox`, ... |

### When a platform asks for a login

The script fails with `login_required`. There are two ways forward:

- Save the video from the app (Share, then Save video) and pass the file path. This always works.
- Re-run with `--cookies-from-browser chrome`. This reads the login session from your browser, and Instagram can flag accounts used for automated requests, so use a spare account.

The script never reads browser cookies unless that option is passed.

### Error kinds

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

## Requirements

- Python 3.9 or newer.
- [ffmpeg](https://ffmpeg.org/download.html) on `PATH`.
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) with the `curl-cffi` extra:

  ```bash
  uv tool install "yt-dlp[default,curl-cffi]"
  ```

  If yt-dlp is not installed but [uv](https://docs.astral.sh/uv/) is, the script runs yt-dlp through uv on its own.
- [Deno](https://deno.com), which yt-dlp needs for YouTube.

Keep yt-dlp up to date: platforms change their defences every few weeks, and an old version is the first cause of failures.

## Installing the skill

Copy this folder into `~/.claude/skills/` (personal) or `.claude/skills/` in a project.

## Folder layout

```
reverse-engineer-viral-video/
├── README.md
├── SKILL.md
└── scripts/
    └── fetch_video.py
```

## Note

Downloading other people's videos can be against a platform's terms of service. Use this for studying a video, not for re-uploading it.
