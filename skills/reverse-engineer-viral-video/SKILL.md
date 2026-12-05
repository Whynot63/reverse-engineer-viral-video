---
name: reverse-engineer-viral-video
description: Download a short-form video from a link so it can be studied. Use when the user sends a YouTube Shorts, Instagram Reels, or TikTok link (or a local video file) and wants the video file, its metadata (caption, views, likes, sound), or its captions.
license: MIT
compatibility: Needs a shell, Python 3.9+, ffmpeg, and network access. yt-dlp is taken from PATH, or run through uv when uv is installed.
metadata:
  author: Whynot63
  version: "0.1.0"
---

# Reverse Engineer Viral Video

Paths below are relative to this skill's directory.

## Download the video

Run the bundled script with the link or file path the user gave:

```bash
python3 scripts/fetch_video.py "<link or path>" --out <work dir>
```

It prints one JSON object. Read it instead of guessing from the exit code.

On success (`"ok": true`) it gives:

- `video`: absolute path to the `.mp4`.
- `info_json`: the full platform metadata; `metadata` holds the useful subset (title, description, uploader, duration, view and like counts, sound).
- `subtitles`: caption files with timestamps, when the platform has them. `subtitles_auto` says whether they are machine-generated.
- `warnings`: things that worked but may limit the result. Relay the ones that matter to the user.

On failure (`"ok": false`) it gives `error`, `message` and `hint`. Tell the user what happened in plain words and follow the hint:

- `missing_dependency`: show the user the install commands from `hint`. Do not install software without asking.
- `login_required`: offer the two options. Saving the video from the app and passing the file always works. Re-running with `--cookies-from-browser <browser>` reads the user's browser login session, so do it only after the user explicitly agrees, and suggest a spare account for Instagram.
- `private`, `geo_blocked`, `not_found`: ask the user for the video file.
- `too_long`: the default limit is 300 seconds. Raise `--max-duration` only if the user confirms the long video is intended.
- `download_failed`: suggest updating yt-dlp, then ask for the video file.

Do not re-upload or redistribute a downloaded video.
