---
name: reverse-engineer-viral-video
description: Reverse engineer a short-form video into a scene-by-scene script and a storyboard of simple pictures. Use when the user sends a YouTube Shorts, Instagram Reels, or TikTok link (or a local video file) and wants its script, a scene or shot breakdown, a storyboard, a transcript, what is said or shown at each moment, or just the video file with its metadata and captions.
license: MIT
compatibility: Needs a shell, Python 3.9+, ffmpeg, network access, and the ability to view image files. yt-dlp and faster-whisper are taken from the environment, or run through uv when uv is installed.
metadata:
  author: Whynot63
  version: "0.3.0"
---

# Reverse Engineer Viral Video

Turn a short-form video into a script, with what is shown, said and written on screen in every scene, and a storyboard that draws each scene as a simple picture.

Paths below are relative to this skill's directory. Every script prints one JSON object; read it instead of guessing from the exit code. On failure the JSON has `"ok": false` with `error`, `message` and `hint`: tell the user what happened in plain words and follow the hint. Do not install software without asking.

Use one work directory for all steps, for example `./rvv-work/<video id>`.

## 1. Download the video

```bash
python3 scripts/fetch_video.py "<link or path>" --out <work dir>
```

The download can take a minute or more. Wait for the script to finish and read its JSON before doing anything else; if your shell call times out, check on the same run again instead of starting over. Do not open the link in a browser or describe the video from its web page: every later step works on the downloaded file.

On success it gives:

- `video`: absolute path to the `.mp4`.
- `metadata`: title, description, uploader, duration, view and like counts, sound. `info_json` has the full platform metadata.
- `subtitles`: caption files with timestamps, when the platform has them. `subtitles_auto` says whether they are machine-generated.
- `warnings`: things that worked but may limit the result. Relay the ones that matter.

Errors that need a decision from the user:

- `login_required`, `private`, `geo_blocked`, `not_found`: ask the user to save the video from the app and pass the file.
- `too_long`: the default limit is 300 seconds. Raise `--max-duration` only if the user confirms the long video is intended.
- `download_failed`: suggest updating yt-dlp, then ask for the video file.

## 2. Split it into scenes

```bash
python3 scripts/split_scenes.py "<video>" --out <work dir>
```

It finds the cuts and saves still frames. The result, also written to `scenes.json`, gives the frame's `aspect` and lists `scenes`, each with `index`, `start`, `end` and `frames` (`time` and `path` of each JPEG). Every scene gets its first frame; long scenes get one more every 2 seconds, and the first 3 seconds are sampled every half second.

- `detection` is `single_shot` when there are no cuts. That is normal for a talking-head video; the frames then track what changes inside the one take.
- If obvious cuts were missed, re-run with a lower `--threshold` (default `0.3`, try `0.2`). If one shot was split into many scenes by camera motion or flashes, raise it (try `0.4`).

## 3. Get the words

```bash
python3 scripts/transcribe.py "<video>" --scenes <work dir>/scenes.json --out <work dir>
```

If step 1 returned a caption file, add `--subtitles <that file>`; otherwise the audio is transcribed locally. The first transcription downloads a speech model, which can take a few minutes. The result, also written to `transcript.json`, lists `segments` with `start`, `end`, `text` and the `scene` each one falls in.

- Pass `--language <code>` when the detected `language` is wrong.
- Machine captions and transcripts contain mistakes. Fix obvious ones from context, and from the on-screen text when the video has burned-in captions.
- An empty `segments` list means nobody speaks. The script then rests on the visuals and on-screen text alone.

## 4. Write the script

View every frame image from `scenes.json`. Then write one row per scene, in order:

| # | Time | Visual | Spoken | On-screen text |
| --- | --- | --- | --- | --- |
| 1 | 0:00–0:02 | Close-up, woman looks into the camera, kitchen behind her | "You are doing this wrong." | "3 MISTAKES" in large white type, centre |

- **Time**: the scene's `start` and `end`.
- **Visual**: what the frames show. Shot size (close-up, medium, wide), who or what is in frame, the action, the setting, and camera movement or a visible change between the scene's frames.
- **Spoken**: the transcript segments tagged with this scene, word for word, in the video's language. Write "—" when nothing is said.
- **On-screen text**: every caption, title or sticker readable in the frames, with where it sits. Write "—" when there is none.

Rules:

- Describe only what the frames and the transcript show. Frames are samples, so do not invent action between them; when something is unclear, say so.
- Split a long scene into several rows when the frames show a clear change inside it, such as a new on-screen text or a new action.
- Keep quoted speech and on-screen text in the original language. Write the Visual column in the language the user is using.

Put a short header above the table: title, author, platform, duration, and views and likes when known. After the table, list anything that could not be determined, such as a missing transcript or frames too dark to read.

## 5. Draw the storyboard

Describe each row of the script as a panel in `<work dir>/storyboard.json`, then render it:

```bash
python3 scripts/render_storyboard.py <work dir>/storyboard.json
```

It writes `storyboard.svg` and `storyboard.html` next to the JSON and prints their paths. Give the user the path to `storyboard.html`, or show the SVG if you can display images.

```json
{
  "title": "3 mistakes in short videos",
  "aspect": "9:16",
  "panels": [
    {
      "time": "0:00–0:02",
      "shot": "close-up",
      "setting": "kitchen",
      "subjects": [{"x": "center", "facing": "camera", "action": "points at the camera"}],
      "objects": [{"label": "phone on a tripod", "shape": "box", "x": "right", "y": "middle", "size": "small", "layer": "front"}],
      "overlay": [{"text": "3 MISTAKES", "position": "top"}],
      "camera": "zoom-in",
      "spoken": "You are doing this wrong.",
      "note": "hard zoom on the first word"
    }
  ]
}
```

Only `panels` and each panel's `shot` are required. Use exactly these values:

| Field | Values |
| --- | --- |
| `aspect` | the `aspect` from `scenes.json` |
| `shot` | `close-up`, `medium`, `wide`: how large people appear |
| `subjects[]` | people. `x`: `left`, `center`, `right`. `facing`: `camera`, `away`, `left`, `right`. Optional `label` (who it is) and `action` (what they do) |
| `objects[]` | things that matter in the shot. `label`, `shape`: `box`, `round`, or `bar` for a table, counter or floor. `x`: `left`, `center`, `right`. `y`: `top`, `middle`, `bottom`. `size`: `small`, `medium`, `large`. `layer`: `behind` or `front` of the people |
| `overlay[]` | on-screen text. `text`, `position`: `top`, `center`, `bottom` |
| `camera` | `static`, `zoom-in`, `zoom-out`, `pan-left`, `pan-right`, `tilt-up`, `tilt-down`, `handheld`, `follow` |
| `setting`, `time`, `spoken`, `note` | free text shown under the panel |

How to fill it:

- One panel per row of the script, in the same order, with the same time and spoken words.
- Place people and objects where they are in the frame. A panel is a diagram of the shot, so include only the few things someone would need in order to restage it: at most three or four objects.
- A shot with no person, such as a product close-up or a screen recording, has no `subjects`: describe it with one `large` object.
- Keep labels short, two or three words, in the language the user is using. Keep `overlay` text exactly as it appears on screen.
- If the result has `warnings`, a value was not recognised and a default was drawn instead. Fix the value and render again.

Do not re-upload or redistribute a downloaded video or its frames.
