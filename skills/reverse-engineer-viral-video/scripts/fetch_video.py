#!/usr/bin/env python3
"""Download a short-form video.

Takes a YouTube Shorts, Instagram Reels or TikTok link (or a local video file)
and prints one JSON object to stdout describing what was fetched:

    {"ok": true, "platform": "...", "video": "/path.mp4", "info_json": "...",
     "subtitles": [...], "metadata": {...}, "warnings": [...]}

On failure it prints {"ok": false, "error": "<kind>", "message": "...",
"hint": "..."} and exits with status 1. Error kinds: missing_dependency,
unsupported_url, login_required, private, geo_blocked, too_long, not_found,
download_failed.

Browser cookies are never read unless --cookies-from-browser is passed.

Usage:
    fetch_video.py <url-or-file> [--out DIR] [--max-duration SEC]
                   [--cookies-from-browser BROWSER]

Works on Python 3.9+. Links need ffmpeg on PATH and yt-dlp, which is taken
from PATH, from the current Python, or run through uv if uv is installed.
"""

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlparse

PLATFORM_DOMAINS = {
    "youtube": ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    "instagram": ("instagram.com", "instagr.am"),
    "tiktok": ("tiktok.com",),
}

# Platforms that reject requests which do not look like a real browser.
NEEDS_IMPERSONATION = ("instagram", "tiktok")

VIDEO_EXTENSIONS = (".mp4", ".mov", ".m4v", ".webm", ".mkv")

YTDLP_PACKAGE = "yt-dlp[default,curl-cffi]"

INSTALL_HINT = (
    "Install the missing tools, then run again. "
    "yt-dlp: `uv tool install '%s'` (or pipx; the curl-cffi extra is what makes "
    "TikTok and Instagram work). "
    "ffmpeg: `brew install ffmpeg` or https://ffmpeg.org/download.html. "
    "Deno, needed for YouTube: `brew install deno` or https://deno.com." % YTDLP_PACKAGE
)

MANUAL_HINT = (
    "Save the video from the app (Share -> Save video) and pass the file "
    "path instead of the link."
)


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    sys.exit(code)


def fail(kind, message, hint=None, **extra):
    payload = {"ok": False, "error": kind, "message": message}
    if hint:
        payload["hint"] = hint
    payload.update(extra)
    emit(payload, 1)


def detect_platform(url):
    host = (urlparse(url).hostname or "").lower()
    for platform, domains in PLATFORM_DOMAINS.items():
        if any(host == d or host.endswith("." + d) for d in domains):
            return platform
    return None


def find_ytdlp():
    """Return the command prefix for yt-dlp, or None if it is not installed."""
    exe = shutil.which("yt-dlp")
    if exe:
        return [exe]
    try:
        import yt_dlp  # noqa: F401
        return [sys.executable, "-m", "yt_dlp"]
    except ImportError:
        pass
    uv = shutil.which("uv")
    if uv:
        return [uv, "tool", "run", "--quiet", "--from", YTDLP_PACKAGE, "yt-dlp"]
    return None


def run(cmd):
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return proc.returncode, proc.stdout, proc.stderr


def classify_error(stderr):
    """Map yt-dlp's stderr to an error kind and a hint for the user."""
    text = stderr.lower()
    rules = [
        (
            ("login required", "rate-limit reached", "login page", "sign in to confirm",
             "requested content is not available", "use --cookies"),
            "login_required",
            "The platform asked for a login. Either re-run with "
            "--cookies-from-browser <chrome|safari|firefox> (ask the user first: "
            "this reads their browser session; a spare account is safer), or: "
            + MANUAL_HINT,
        ),
        (("private video", "this video is private", "private account"), "private",
         "The video is private. " + MANUAL_HINT),
        (("not available in your country", "geo restrict", "geo-restrict"), "geo_blocked",
         "The video is blocked in this region. " + MANUAL_HINT),
        (("does not pass filter",), "too_long",
         "The video is longer than --max-duration. This skill is for short-form "
         "video; raise --max-duration if this is intended."),
        (("unsupported url",), "unsupported_url",
         "Pass a direct link to one video (Short, Reel or TikTok), not a profile or feed."),
        (("video unavailable", "http error 404", "removed", "does not exist"), "not_found",
         "The video was deleted or the link is wrong."),
    ]
    for needles, kind, hint in rules:
        if any(n in text for n in needles):
            return kind, hint
    return (
        "download_failed",
        "Update yt-dlp (the most common cause) and try again. If it still fails: "
        + MANUAL_HINT,
    )


def last_error_lines(stderr, limit=5):
    lines = [ln.strip() for ln in stderr.splitlines() if ln.strip()]
    errors = [ln for ln in lines if ln.startswith("ERROR")]
    return (errors or lines)[-limit:]


def collect_warnings(stderr):
    warnings = []
    text = stderr.lower()
    if "no supported javascript runtime" in text:
        warnings.append(
            "No JavaScript runtime found; YouTube formats may be limited. "
            "Install Deno: `brew install deno`."
        )
    if "impersonat" in text and "not available" in text:
        warnings.append(
            "Browser impersonation is unavailable (curl_cffi missing); TikTok and "
            "Instagram are likely to fail. Install `yt-dlp[default,curl-cffi]`."
        )
    return warnings


def pick_subtitle_langs(info):
    """Choose which caption tracks to download: creator-made first, else the
    auto captions in the video's original language. Never all of them: YouTube
    lists 100+ machine translations and rate-limits bulk requests."""
    manual = [k for k in (info.get("subtitles") or {}) if k != "live_chat"]
    if manual:
        return manual[:2], False
    auto = list((info.get("automatic_captions") or {}).keys())
    original = [k for k in auto if k.endswith("-orig")]
    if original:
        return original[:1], True
    lang = info.get("language")
    if lang and lang in auto:
        return [lang], True
    if "en" in auto:
        return ["en"], True
    return [], True


def summarize(info):
    """The most useful fields, pulled out of the full info.json."""
    keys = (
        "id", "title", "description", "uploader", "uploader_id", "channel",
        "duration", "view_count", "like_count", "comment_count", "repost_count",
        "upload_date", "timestamp", "webpage_url", "width", "height", "fps",
        "language", "track", "artist", "tags",
    )
    return {k: info[k] for k in keys if info.get(k) not in (None, "", [])}


def fetch_local(path, out_dir):
    path = os.path.abspath(os.path.expanduser(path))
    if not path.lower().endswith(VIDEO_EXTENSIONS):
        fail("unsupported_url", "Not a video file: %s" % path,
             "Supported: %s" % ", ".join(VIDEO_EXTENSIONS))
    metadata = {"title": os.path.basename(path)}
    warnings = []
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        code, out, _ = run([ffprobe, "-v", "error", "-show_entries",
                            "format=duration:stream=width,height,codec_type",
                            "-of", "json", path])
        if code == 0:
            probe = json.loads(out)
            duration = (probe.get("format") or {}).get("duration")
            if duration:
                metadata["duration"] = round(float(duration), 2)
            for stream in probe.get("streams", []):
                if stream.get("codec_type") == "video":
                    metadata["width"] = stream.get("width")
                    metadata["height"] = stream.get("height")
                    break
    else:
        warnings.append("ffprobe not found; duration unknown. Install ffmpeg.")
    warnings.append(
        "Local file: no platform metadata (views, likes, caption, sound). "
        "Ask the user for these if they matter."
    )
    emit({
        "ok": True, "platform": "local", "source": path, "video": path,
        "info_json": None, "subtitles": [], "subtitles_auto": False,
        "metadata": metadata, "out_dir": out_dir, "warnings": warnings,
    })


def fetch_url(url, out_dir, max_duration, cookies_browser):
    platform = detect_platform(url)
    if platform is None:
        fail("unsupported_url", "Unrecognised link: %s" % url,
             "Supported: YouTube Shorts, Instagram Reels, TikTok, or a local video file.")

    ytdlp = find_ytdlp()
    missing = [name for name, found in (("yt-dlp", ytdlp), ("ffmpeg", shutil.which("ffmpeg")))
               if not found]
    if missing:
        fail("missing_dependency", "Not installed: %s" % ", ".join(missing),
             INSTALL_HINT, missing=missing)

    base = ytdlp + ["--no-playlist", "--no-progress", "--no-update"]
    if cookies_browser:
        base += ["--cookies-from-browser", cookies_browser]

    download = base + [
        "-S", "res:720,vcodec:h264",          # prefer 720p H.264: small and plays everywhere
        "--merge-output-format", "mp4",
        "--match-filter", "duration<=?%d" % max_duration,
        "--write-info-json",
        "-o", os.path.join(out_dir, "%(extractor_key)s_%(id)s.%(ext)s"),
        "--print", "after_move:filepath",
        url,
    ]

    warnings = []
    impersonate = ["--impersonate", "chrome"] if platform in NEEDS_IMPERSONATION else []
    code, out, err = run(download[:-1] + impersonate + [url])
    if code != 0 and impersonate and "impersonat" in err.lower() and "not available" in err.lower():
        # curl_cffi is not installed: try once as a plain client before giving up.
        warnings += collect_warnings(err)
        code, out, err = run(download)
    warnings += [w for w in collect_warnings(err) if w not in warnings]

    video = next((ln.strip() for ln in reversed(out.splitlines())
                  if ln.strip() and os.path.isfile(ln.strip())), None)
    if video is None:
        kind, hint = classify_error(err)
        if cookies_browser and kind == "login_required":
            hint = ("Still blocked with cookies: the browser session may be logged "
                    "out or expired. " + MANUAL_HINT)
        fail(kind, "Could not download from %s." % platform, hint,
             platform=platform, details=last_error_lines(err), warnings=warnings)

    stem = os.path.splitext(video)[0]
    info_path = stem + ".info.json"
    info = {}
    if os.path.isfile(info_path):
        with open(info_path, encoding="utf-8") as fh:
            info = json.load(fh)
    else:
        info_path = None

    # Captions: a second, download-free request, only where captions exist.
    subtitles, subs_auto = [], False
    langs, subs_auto = pick_subtitle_langs(info)
    if langs:
        sub_cmd = base + [
            "--skip-download", "--write-subs", "--sub-format", "vtt/best",
            "--sub-langs", ",".join(re.escape(l) for l in langs),
            "-o", os.path.join(out_dir, "%(extractor_key)s_%(id)s.%(ext)s"),
        ]
        if subs_auto:
            sub_cmd.append("--write-auto-subs")
        run(sub_cmd + impersonate + [url])
        subtitles = sorted(p for p in glob.glob(glob.escape(stem) + ".*")
                           if p.endswith((".vtt", ".srt", ".ttml", ".json3", ".srv3")))
    if not subtitles:
        subs_auto = False
        warnings.append("No captions available for this video.")

    emit({
        "ok": True, "platform": platform, "source": url, "video": video,
        "info_json": info_path, "subtitles": subtitles, "subtitles_auto": subs_auto,
        "metadata": summarize(info), "out_dir": out_dir, "warnings": warnings,
    })


def main():
    parser = argparse.ArgumentParser(description="Download a short-form video.")
    parser.add_argument("source", help="Video link or path to a local video file")
    parser.add_argument("--out", help="Directory for downloaded files (default: a new temp dir)")
    parser.add_argument("--max-duration", type=int, default=300,
                        help="Refuse videos longer than this many seconds (default: 300)")
    parser.add_argument("--cookies-from-browser", metavar="BROWSER",
                        help="Read login cookies from this browser (chrome, safari, firefox, ...). "
                             "Only with the user's explicit consent.")
    args = parser.parse_args()

    out_dir = os.path.abspath(os.path.expanduser(args.out)) if args.out else tempfile.mkdtemp(prefix="rvv-")
    os.makedirs(out_dir, exist_ok=True)

    source = args.source.strip()
    if os.path.isfile(os.path.expanduser(source)):
        fetch_local(source, out_dir)
    elif re.match(r"^https?://", source, re.I):
        fetch_url(source, out_dir, args.max_duration, args.cookies_from_browser)
    elif detect_platform("https://" + source):
        fetch_url("https://" + source, out_dir, args.max_duration, args.cookies_from_browser)
    else:
        fail("unsupported_url", "Neither a link nor an existing file: %s" % source,
             "Pass a YouTube Shorts, Instagram Reels or TikTok link, or a path to a video file.")


if __name__ == "__main__":
    main()
