#!/usr/bin/env python3
"""Get what is said in a video, with timestamps.

Uses a caption file when one is given (the kind fetch_video.py downloads), and
otherwise transcribes the audio locally with faster-whisper. Prints one JSON
object and also writes it to <out>/transcript.json:

    {"ok": true, "source": "whisper", "language": "en",
     "segments": [{"start": 0.0, "end": 2.4, "text": "...", "scene": 1}],
     "text": "the whole transcript as one string"}

"scene" is present when --scenes points at the scenes.json from split_scenes.py:
it is the index of the scene the segment mostly falls in.

On failure it prints {"ok": false, "error": "<kind>", "message": "...",
"hint": "..."} and exits with status 1. Error kinds: missing_dependency,
bad_input, transcription_failed.

Usage:
    transcribe.py <video> [--subtitles FILE.vtt] [--scenes scenes.json]
                  [--out DIR] [--language CODE] [--model small]

Works on Python 3.9+. Captions need nothing extra. Transcription needs ffmpeg
on PATH and faster-whisper, taken from the current Python or run through uv if uv is
installed; the model is downloaded on first use.
"""

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

WHISPER_PACKAGE = "faster-whisper"
RELAUNCH_FLAG = "RVV_TRANSCRIBE_RELAUNCHED"

INSTALL_HINT = (
    "Transcription needs faster-whisper. Install uv (https://docs.astral.sh/uv/) "
    "and run again, or `pip install faster-whisper` into the Python that runs "
    "this script."
)

TIMESTAMP = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})")
CUE_LINE = re.compile(r"^\s*(\S+)\s+-->\s+(\S+)")


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    sys.exit(code)


def fail(kind, message, hint=None, **extra):
    payload = {"ok": False, "error": kind, "message": message}
    if hint:
        payload["hint"] = hint
    payload.update(extra)
    emit(payload, 1)


def to_seconds(stamp):
    match = TIMESTAMP.match(stamp)
    if not match:
        return None
    hours, minutes, seconds, millis = match.groups()
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000.0


def clean_caption(line):
    line = re.sub(r"<[^>]+>", "", line)          # inline timing and style tags
    line = re.sub(r"\{\\[^}]*\}", "", line)      # SSA-style overrides seen in some .srt
    return html.unescape(line).replace("​", "").strip()


def parse_captions(path):
    """Read a .vtt or .srt file into segments.

    YouTube auto captions scroll: every cue repeats the previous line and adds
    a new one, so each line of text is kept only the first time it appears.
    """
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        # Split on truly empty lines only: YouTube pads cues with a line holding
        # a single space, which must not end the cue.
        blocks = re.split(r"\n{2,}", fh.read().replace("\r\n", "\n"))

    segments = []
    previous_lines = set()
    for block in blocks:
        lines = block.split("\n")
        cue_at = next((i for i, ln in enumerate(lines) if CUE_LINE.match(ln)), None)
        if cue_at is None:
            continue
        start_raw, end_raw = CUE_LINE.match(lines[cue_at]).groups()
        start, end = to_seconds(start_raw), to_seconds(end_raw)
        if start is None or end is None:
            continue
        cue_lines = [t for t in (clean_caption(raw) for raw in lines[cue_at + 1:]) if t]
        if not cue_lines:
            continue
        # Lines carried over from the previous cue are the scroll, not new speech.
        fresh = [t for t in cue_lines if t not in previous_lines]
        previous_lines = set(cue_lines)
        if fresh:
            segments.append({"start": round(start, 2), "end": round(end, 2),
                             "text": " ".join(fresh)})

    # A scrolling cue's own end time is too early for the line it introduced:
    # stretch each segment to the start of the next one when that is later.
    for current, following in zip(segments, segments[1:]):
        if current["end"] < following["start"] <= current["end"] + 4:
            current["end"] = following["start"]
    return segments


def have_faster_whisper():
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def relaunch_through_uv():
    """Re-run this script in a uv-managed environment that has faster-whisper."""
    uv = shutil.which("uv")
    if not uv or os.environ.get(RELAUNCH_FLAG):
        return
    env = dict(os.environ, **{RELAUNCH_FLAG: "1"})
    cmd = [uv, "run", "--quiet", "--no-project", "--python", "3.12",
           "--with", WHISPER_PACKAGE, "python", os.path.abspath(__file__)] + sys.argv[1:]
    sys.exit(subprocess.call(cmd, env=env))


def decode_audio(video):
    """Decode the audio track to 16 kHz mono samples with ffmpeg.

    Returns None when ffmpeg is missing, so the caller can let faster-whisper
    try its own decoder.
    """
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    import numpy as np

    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", video,
         "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0 or not proc.stdout:
        return np.zeros(0, dtype=np.float32)   # no audio track: nothing is said
    return np.frombuffer(proc.stdout, dtype=np.float32)


def transcribe_audio(video, model_name, language):
    from faster_whisper import WhisperModel

    audio = decode_audio(video)
    if audio is not None and audio.size == 0:
        return [], language
    model = WhisperModel(model_name, device="auto", compute_type="int8")
    pieces, info = model.transcribe(audio if audio is not None else video, language=language, vad_filter=True,
                                    beam_size=5, condition_on_previous_text=False)
    segments = [{"start": round(p.start, 2), "end": round(p.end, 2), "text": p.text.strip()}
                for p in pieces if p.text.strip()]
    return segments, info.language


def attach_scenes(segments, scenes_path):
    """Tag each segment with the scene that contains its midpoint."""
    with open(scenes_path, encoding="utf-8") as fh:
        scenes = json.load(fh).get("scenes") or []
    if not scenes:
        return
    for segment in segments:
        middle = (segment["start"] + segment["end"]) / 2
        home = next((s for s in scenes if s["start"] <= middle < s["end"]), None)
        if home is None:
            home = min(scenes, key=lambda s: abs((s["start"] + s["end"]) / 2 - middle))
        segment["scene"] = home["index"]


def main():
    parser = argparse.ArgumentParser(description="Get what is said in a video, with timestamps.")
    parser.add_argument("video", help="Path to a video or audio file")
    parser.add_argument("--subtitles", help="Caption file (.vtt or .srt) to use instead of transcribing")
    parser.add_argument("--scenes", help="scenes.json from split_scenes.py, to tag segments with scenes")
    parser.add_argument("--out", help="Output directory (default: a new temp dir)")
    parser.add_argument("--language", help="Spoken language code such as en or ru (default: detect)")
    parser.add_argument("--model", default="small",
                        help="Whisper model: tiny, base, small, medium, large-v3 (default: small)")
    args = parser.parse_args()

    video = os.path.abspath(os.path.expanduser(args.video))
    if not os.path.isfile(video):
        fail("bad_input", "No such file: %s" % video)
    for label, path in (("--subtitles", args.subtitles), ("--scenes", args.scenes)):
        if path and not os.path.isfile(os.path.expanduser(path)):
            fail("bad_input", "%s: no such file: %s" % (label, path))

    warnings = []
    segments, source, language = [], None, args.language

    if args.subtitles:
        segments = parse_captions(os.path.expanduser(args.subtitles))
        source = "captions"
        if not segments:
            warnings.append("The caption file had no usable text; transcribing the audio instead.")

    if not segments:
        if not have_faster_whisper():
            relaunch_through_uv()
            fail("missing_dependency", "Not installed: faster-whisper", INSTALL_HINT,
                 missing=["faster-whisper"])
        try:
            segments, language = transcribe_audio(video, args.model, args.language)
        except Exception as exc:  # decoding and model errors come in many types
            fail("transcription_failed", "Could not transcribe the audio: %s" % exc,
                 "Check that the file has an audio track and that ffmpeg is installed. "
                 "A network connection is needed the first time, to download the model.")
        source = "whisper"
        if not segments:
            warnings.append("No speech found: the video has no audio track, or only music and sound effects.")

    if args.scenes:
        attach_scenes(segments, os.path.expanduser(args.scenes))

    out_dir = os.path.abspath(os.path.expanduser(args.out)) if args.out else tempfile.mkdtemp(prefix="rvv-")
    os.makedirs(out_dir, exist_ok=True)
    result = {
        "ok": True, "video": video, "source": source, "language": language,
        "segment_count": len(segments), "segments": segments,
        "text": " ".join(s["text"] for s in segments),
        "transcript_json": os.path.join(out_dir, "transcript.json"), "warnings": warnings,
    }
    with open(result["transcript_json"], "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    emit(result)


if __name__ == "__main__":
    main()
