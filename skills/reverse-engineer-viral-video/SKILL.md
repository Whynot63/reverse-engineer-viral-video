---
name: reverse-engineer-viral-video
description: Reverse engineer a short-form video into a scene-by-scene script and a storyboard with a reference frame for every scene. Use when the user sends a YouTube Shorts, Instagram Reels, or TikTok link (or a local video file) and wants its script, a scene or shot breakdown, a storyboard, a transcript, what is said or shown at each moment, or just the video file with its metadata and captions.
license: MIT
compatibility: Needs a shell, Python 3.9+, ffmpeg, network access, and the ability to view image files. yt-dlp and faster-whisper are taken from the environment, or run through uv when uv is installed.
metadata:
  author: Whynot63
  version: "0.5.0"
---

# Reverse Engineer Viral Video

Turn a short-form video into a script, with what is shown, said and written on screen in every scene, and a storyboard that shows each scene with a frame from the video.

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

## 5. Build the storyboard

Describe each row of the script as a panel in `<work dir>/storyboard.json`, then render it:

```bash
python3 scripts/render_storyboard.py <work dir>/storyboard.json
```

Give every panel a `frame`: the path of the frame image from `scenes.json` that shows the scene best. The script puts that frame into the panel as the reference picture. It writes `storyboard.svg` and `storyboard.html` next to the JSON and prints their paths. Give the user the path to `storyboard.html`, or show the SVG if you can display images.

```json
{
  "title": "3 mistakes in short videos",
  "aspect": "9:16",
  "panels": [
    {
      "time": "0:00–0:02",
      "frame": "frames/s01_0000.10.jpg",
      "shot": "close-up",
      "setting": "kitchen",
      "backdrop": "room",
      "subjects": [{"x": "center", "facing": "camera", "hair": "long", "holds": "cup", "action": "points at the camera"}],
      "objects": [
        {"icon": "window", "x": 82, "y": 16, "size": "small"},
        {"icon": "phone", "label": "phone on a tripod", "x": 84, "y": 60, "size": "small", "layer": "front"},
        {"label": "counter", "shape": "bar", "y": 92, "layer": "front"}
      ],
      "overlay": [{"text": "3 MISTAKES", "position": "top"}],
      "camera": "zoom-in",
      "spoken": "You are doing this wrong.",
      "note": "hard zoom on the first word"
    }
  ]
}
```

Only `panels` and each panel's `shot` are required, but a panel with no `frame`, no `subjects` and no `objects` is an empty picture. Use exactly these field names and values; anything else is ignored and reported in `warnings`:

| Field | Values |
| --- | --- |
| `aspect` | the `aspect` from `scenes.json` |
| `frame` | path to a frame image, absolute or relative to the JSON file. It becomes the picture; `backdrop`, `subjects` and `objects` are then not drawn, and `overlay` text is listed under the panel |
| `shot` | `close-up`, `medium`, `wide`: how large people appear |
| `backdrop` | the place, drawn as thin lines behind everything: `room` (wall and floor), `street` (buildings and road), `nature` (hills and sun), `car` (windscreen and dashboard, seen from a seat), `tabletop` (a surface seen from above) |
| `subjects[]` | people. `x`: `left`, `center`, `right`, or a number 0–100 across the frame. `facing`: `camera`, `away`, `left`, `right`. `hair`: `short`, `long`. `pose`: `standing`, `sitting` (drawn in `wide` shots). `holds`: an icon name, or your own drawing as in `draw`, shown in the person's hand. Optional `label` (who it is) and `action` (what they do) |
| `objects[]` | things in the shot. `icon`: a name from the list below, or `draw`: your own drawing of the thing (see below). `label`: a few words under the picture. `x` and `y`: `left`, `center`, `right` and `top`, `middle`, `bottom`, or numbers 0–100 from the top left corner. `size`: `small`, `medium`, `large`. `layer`: `behind` or `front` of the people. With neither `icon` nor `draw`, `shape` (`box`, `round`, or `bar` for a table, counter or floor) is drawn with the `label` inside |
| `overlay[]` | on-screen text. `text`, `position`: `top`, `center`, `bottom` |
| `camera` | `static`, `zoom-in`, `zoom-out`, `pan-left`, `pan-right`, `tilt-up`, `tilt-down`, `handheld`, `follow` |
| `setting`, `time`, `spoken`, `note` | free text shown under the panel |

A panel without a `frame` is drawn from `backdrop`, `subjects` and `objects` instead. Use that only when there is no frame image, or when the user asks for a schematic storyboard. Everything below about icons and drawing applies to such panels.

Icons: `bag`, `bed`, `book`, `bottle`, `box`, `building`, `camera`, `car`, `chair`, `clock`, `clothes`, `cosmetics`, `cup`, `document`, `door`, `glass`, `keyboard`, `lamp`, `laptop`, `microphone`, `mirror`, `money`, `pet`, `phone`, `plant`, `plate`, `screen`, `sofa`, `sun`, `table`, `tablet`, `tree`, `wheel`, `window`.

Your own drawing, `draw`, is a list of SVG path strings on a 100 × 100 grid, with 0,0 at the top left. The script scales it to `size` and draws it with the same lines as the icons, so give only the geometry:

```json
{"draw": ["M10 62 Q8 30 34 28 Q52 10 70 30 Q94 34 90 62 Z", "M34 28 Q40 46 30 62", "M70 30 Q62 46 70 62"], "label": "croissant", "x": 70, "y": 78, "size": "medium"}
```

- Draw the outline someone would recognise the thing by, with 2 to 8 paths that fill most of the grid. Leave out small details.
- A closed path, ending in `Z`, is filled white; an open one is a line. To choose, write `{"d": "M...", "fill": "grey"}` with `none`, `white`, `grey` or `ink`.
- Only path data is accepted: no other SVG elements, colours or styles.

How to fill it:

- One panel per row of the script, in the same order, with the same time and spoken words.
- For a scene with several frames, choose the one where the main action or object is clearest.
- A panel without a `frame` must show the most important things visible in its frames: the people, what they hold or use, and the two to five objects that tell a viewer what the shot is and where it happens. Look at the frames again while you write each panel. Someone who sees only the picture should recognise the shot.
- Place people and objects where they are in the frame. Use numbers for `x` and `y` when several things share the frame, so they do not land on top of each other.
- Use an icon when one shows the thing itself. When none does, draw the thing yourself with `draw`; do not settle for a loosely related icon or a labelled box. Add a `label` when the picture alone may not be recognised.
- Set `backdrop` whenever the place is recognisable.
- A shot with no person, such as a product close-up, a flat lay or a screen recording, has no `subjects`: draw the main thing `large` and add what surrounds it.
- Put `overlay` text where it sits in the video. Text in the `center` covers the middle of the picture, so keep objects clear of it.
- Keep labels short, two or three words, in the language the user is using. Keep `overlay` text exactly as it appears on screen.
- If the result has `warnings`, something was not recognised or a panel came out empty. Fix every warning and render again until there are none.

Do not re-upload or redistribute a downloaded video or its frames.
