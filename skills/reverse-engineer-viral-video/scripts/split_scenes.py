#!/usr/bin/env python3
"""Split a video into scenes and save still frames from each one.

Finds the cuts with ffmpeg's scene-change detector, then saves a few frames per
scene as JPEGs: the first frame of every scene, extra frames inside long scenes
(on-screen text changes without a cut), and denser frames in the opening
seconds. Prints one JSON object and also writes it to <out>/scenes.json:

    {"ok": true, "duration": 27.4, "aspect": "432:768", "detection": "cuts", "scene_count": 9,
     "scenes": [{"index": 1, "start": 0.0, "end": 2.1, "duration": 2.1,
                 "frames": [{"time": 0.1, "path": "/abs/frames/s01_0000.10.jpg"}]}]}

"detection" is "cuts" when cuts were found and "single_shot" when the video is
one continuous take.

On failure it prints {"ok": false, "error": "<kind>", "message": "...",
"hint": "..."} and exits with status 1. Error kinds: missing_dependency,
bad_input, ffmpeg_failed.

Usage:
    split_scenes.py <video> [--out DIR] [--threshold 0.3] [--interval 2.0]
                    [--max-frames 40] [--width 768]

Works on Python 3.9+. Needs ffmpeg on PATH.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HOOK_SECONDS = 3.0      # the opening stretch that gets denser sampling
HOOK_STEP = 0.5         # one frame this often inside the hook
MIN_SCENE = 0.4         # shorter scenes are flashes; merge them into the previous one
MIN_GAP = 0.3           # never keep two frames closer than this


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    sys.exit(code)


def fail(kind, message, hint=None, **extra):
    payload = {"ok": False, "error": kind, "message": message}
    if hint:
        payload["hint"] = hint
    payload.update(extra)
    emit(payload, 1)


def run(cmd):
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, errors="replace")
    return proc.returncode, proc.stdout, proc.stderr


def probe_duration(ffmpeg, video):
    """Read the duration from ffmpeg's banner, so ffprobe is not required."""
    _, _, err = run([ffmpeg, "-hide_banner", "-i", video])
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def probe_size(ffmpeg, image):
    """Width and height of a saved frame, which is already rotated for display."""
    _, _, err = run([ffmpeg, "-hide_banner", "-i", image])
    match = re.search(r"Video:.*?\b(\d{2,5})x(\d{2,5})\b", err)
    return (int(match.group(1)), int(match.group(2))) if match else None


def detect_cuts(ffmpeg, video, threshold):
    """Timestamps (seconds) where the picture changes abruptly."""
    code, _, err = run([
        ffmpeg, "-hide_banner", "-nostats", "-i", video,
        "-vf", "select='gt(scene,%s)',showinfo" % threshold,
        "-an", "-f", "null", "-",
    ])
    if code != 0:
        fail("ffmpeg_failed", "ffmpeg could not read the video.",
             "Check that the file is a playable video.",
             details=[ln for ln in err.splitlines() if ln.strip()][-4:])
    return sorted(float(m) for m in re.findall(r"pts_time:\s*([0-9.]+)", err))


def build_scenes(cuts, duration):
    """Turn cut timestamps into [start, end] ranges, dropping flash-length scenes."""
    bounds = [0.0]
    for cut in cuts:
        if cut - bounds[-1] >= MIN_SCENE and duration - cut >= MIN_SCENE:
            bounds.append(cut)
    bounds.append(duration)
    return [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]


def frame_times(scenes, interval, hook_step):
    """Pick the timestamps to capture, as (scene_index, time, kind).

    kind is "start" (first frame of a scene), "interval" (extra frame inside a
    long scene) or "hook" (extra frame in the opening seconds).
    """
    picks = []
    for index, (start, end) in enumerate(scenes):
        length = end - start
        # A hair after the cut, so the frame is not a blend of two shots.
        first = start + min(0.1, length / 2)
        times = [(first, "start")]
        step = first + interval
        while step < end - MIN_GAP:
            times.append((step, "interval"))
            step += interval
        # Denser sampling where this scene overlaps the hook.
        hook = start + hook_step
        while hook < min(end, HOOK_SECONDS) - 0.05:
            times.append((hook, "hook"))
            hook += hook_step
        kept = []
        for t, kind in sorted(times):
            if not kept or t - kept[-1][0] >= MIN_GAP:
                kept.append((t, kind))
        picks += [(index, t, kind) for t, kind in kept]
    return picks


def fit_budget(scenes, interval, max_frames):
    """Thin the sampling until the frame count fits the budget.

    The hook may use at most a third of the budget, so a tight budget still
    covers the whole video instead of only its opening seconds.
    """
    hook_step = HOOK_STEP
    picks = frame_times(scenes, interval, hook_step)
    while len(picks) > max_frames:
        hook_count = sum(1 for p in picks if p[2] == "hook")
        if hook_count > max_frames / 3 and hook_step <= HOOK_SECONDS:
            hook_step *= 2
        elif interval < 600:
            interval *= 1.25
        elif hook_step <= HOOK_SECONDS:
            hook_step *= 2
        else:
            break
        picks = frame_times(scenes, interval, hook_step)
    if len(picks) > max_frames:
        # More scenes than the budget allows: keep scene starts, spread evenly.
        starts = [p for p in picks if p[2] == "start"]
        stride = -(-len(starts) // max_frames)
        picks = starts[::stride]
    return picks, interval


def extract_frame(ffmpeg, video, time, path, width):
    code, _, _ = run([
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-ss", "%.3f" % time, "-i", video, "-frames:v", "1",
        "-vf", "scale='min(%d,iw)':-2" % width, "-q:v", "3", path,
    ])
    return code == 0 and os.path.isfile(path) and os.path.getsize(path) > 0


def main():
    parser = argparse.ArgumentParser(description="Split a video into scenes and save frames.")
    parser.add_argument("video", help="Path to a video file")
    parser.add_argument("--out", help="Output directory (default: a new temp dir)")
    parser.add_argument("--threshold", type=float, default=0.3,
                        help="Scene-change sensitivity, 0-1. Lower finds more cuts (default: 0.3)")
    parser.add_argument("--interval", type=float, default=2.0,
                        help="Seconds between extra frames inside a scene (default: 2.0)")
    parser.add_argument("--max-frames", type=int, default=40,
                        help="Upper limit on saved frames (default: 40)")
    parser.add_argument("--width", type=int, default=768,
                        help="Maximum frame width in pixels (default: 768)")
    args = parser.parse_args()

    video = os.path.abspath(os.path.expanduser(args.video))
    if not os.path.isfile(video):
        fail("bad_input", "No such file: %s" % video)

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        fail("missing_dependency", "Not installed: ffmpeg",
             "Install ffmpeg (`brew install ffmpeg` or https://ffmpeg.org/download.html), "
             "then run again.", missing=["ffmpeg"])

    duration = probe_duration(ffmpeg, video)
    if not duration:
        fail("bad_input", "Could not read the video's duration.",
             "Check that the file is a playable video.")

    out_dir = os.path.abspath(os.path.expanduser(args.out)) if args.out else tempfile.mkdtemp(prefix="rvv-")
    frames_dir = os.path.join(out_dir, "frames")
    os.makedirs(frames_dir, exist_ok=True)

    cuts = detect_cuts(ffmpeg, video, args.threshold)
    ranges = build_scenes(cuts, duration)
    picks, interval = fit_budget(ranges, args.interval, max(1, args.max_frames))

    scenes = [{"index": i + 1, "start": round(s, 2), "end": round(e, 2),
               "duration": round(e - s, 2), "frames": []}
              for i, (s, e) in enumerate(ranges)]
    failed = 0
    for index, time, _ in picks:
        path = os.path.join(frames_dir, "s%02d_%07.2f.jpg" % (index + 1, time))
        if extract_frame(ffmpeg, video, time, path, args.width):
            scenes[index]["frames"].append({"time": round(time, 2), "path": path})
        else:
            failed += 1

    warnings = []
    if failed:
        warnings.append("%d frame(s) could not be extracted." % failed)
    if len(ranges) == 1:
        warnings.append("No cuts found: the video is one continuous take, "
                        "sampled every %.1f s." % interval)
    bare = sum(1 for scene in scenes if not scene["frames"])
    if bare and bare < len(scenes) and not failed:
        warnings.append("%d of %d scenes have no frame because of the frame limit; "
                        "raise --max-frames to cover them." % (bare, len(scenes)))
    if not any(scene["frames"] for scene in scenes):
        fail("ffmpeg_failed", "No frames could be extracted.",
             "Check that the file has a video track.")

    first_frame = next(f["path"] for scene in scenes for f in scene["frames"])
    size = probe_size(ffmpeg, first_frame)

    result = {
        "ok": True, "video": video, "duration": round(duration, 2),
        "aspect": "%d:%d" % size if size else None,
        "detection": "cuts" if len(ranges) > 1 else "single_shot",
        "scene_count": len(scenes),
        "frame_count": sum(len(scene["frames"]) for scene in scenes),
        "scenes": scenes, "frames_dir": frames_dir,
        "scenes_json": os.path.join(out_dir, "scenes.json"), "warnings": warnings,
    }
    with open(result["scenes_json"], "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    emit(result)


if __name__ == "__main__":
    main()
