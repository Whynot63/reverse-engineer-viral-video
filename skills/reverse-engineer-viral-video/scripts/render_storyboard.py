#!/usr/bin/env python3
"""Draw a storyboard, one panel per scene.

Reads a JSON description of the scenes. A panel with a "frame" shows that
video frame as the reference picture. A panel without one is drawn from a
small set of fixed shapes, icons and backdrops.
Writes <out>/storyboard.svg and <out>/storyboard.html and prints one JSON
object:

    {"ok": true, "svg": "/abs/storyboard.svg", "html": "/abs/storyboard.html",
     "panel_count": 6, "warnings": []}

The description:

    {
      "title": "Me at the zoo",
      "aspect": "9:16",
      "panels": [
        {
          "scene": 1,
          "time": "0:00-0:02",
          "frame": "frames/s01_0000.10.jpg",
          "shot": "close-up",
          "setting": "kitchen",
          "backdrop": "room",
          "subjects": [{"x": "center", "facing": "camera", "label": "host",
                        "hair": "long", "holds": "phone",
                        "action": "points at camera"}],
          "objects": [{"icon": "lamp", "label": "ring light", "x": "right",
                       "y": "middle", "size": "small", "layer": "behind"}],
          "overlay": [{"text": "3 MISTAKES", "position": "top"}],
          "camera": "zoom-in",
          "spoken": "You are doing this wrong.",
          "note": "fast cut"
        }
      ]
    }

Only "panels" and each panel's "shot" are required.

    aspect    width:height of the video frame (default 9:16)
    frame     path to a frame image, absolute or relative to the JSON file.
              It becomes the picture, and backdrop, subjects and objects
              are then not drawn. It is shrunk when ffmpeg is on PATH.
    shot      close-up | medium | wide: how large people are drawn
    backdrop  room | street | nature | car | tabletop: the lines behind the scene
    subjects  people. x: left | center | right, or a number 0-100.
              facing: camera | away | left | right. hair: short | long.
              pose: standing | sitting (wide shots). holds: an icon name
              or a list of paths like "draw"
    objects   the things that matter. icon: one of the names printed by
              --list-icons. draw: your own picture of the thing, a list of SVG
              path strings on a 100 x 100 grid, e.g. ["M20 80 L50 20 L80 80 Z"],
              or {"d": "...", "fill": "none" | "white" | "grey" | "ink"} to set
              the fill; closed paths are white, open ones are lines.
              With neither, shape: box | round | bar (a table, counter or
              floor) is drawn with the label inside.
              x: left | center | right, y: top | middle | bottom, or numbers
              0-100 from the top left corner.
              size: small | medium | large. layer: behind | front (of the people)
    overlay   text shown on screen. position: top | center | bottom
    camera    static | zoom-in | zoom-out | pan-left | pan-right | tilt-up |
              tilt-down | handheld | follow

On failure it prints {"ok": false, "error": "bad_input", "message": "..."} and
exits with status 1.

Usage:
    render_storyboard.py <storyboard.json> [--out DIR] [--columns N]
    render_storyboard.py --list-icons

Works on Python 3.9+ with no other dependencies.
"""

import argparse
import html
import json
import os
import base64
import re
import shutil
import subprocess
import sys

INK = "#1f2933"
PAPER = "#ffffff"
SOFT = "#7b8794"
FILL = "#e4e7eb"
ACCENT = "#d64545"
FONT = "Helvetica, Arial, sans-serif"

PANEL_W = 270.0
GAP = 28.0
MARGIN = 32.0

SHOTS = {  # head radius as a share of the frame's short side, head centre y
    "close-up": (0.30, 0.42),
    "medium": (0.15, 0.36),
    "wide": (0.055, 0.42),
}
X_POS = {"left": 0.25, "center": 0.5, "right": 0.75}
Y_POS = {"top": 0.2, "middle": 0.5, "bottom": 0.8}
OBJECT_W = {"small": 0.24, "medium": 0.38, "large": 0.62}
ICON_W = {"small": 0.27, "medium": 0.42, "large": 0.66}
BACKDROPS = ("room", "street", "nature", "car", "tabletop")

FRAME_W = 540          # pixel width of an embedded frame, twice the panel width
FRAME_TYPES = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp"}

PANEL_KEYS = {"frame", "scene", "time", "shot", "setting", "backdrop", "subjects", "objects",
              "overlay", "camera", "spoken", "note"}
SUBJECT_KEYS = {"x", "facing", "label", "action", "hair", "pose", "holds"}
OBJECT_KEYS = {"icon", "draw", "label", "shape", "x", "y", "size", "layer"}
OVERLAY_KEYS = {"text", "position"}

# Line icons, each drawn in a 100 x 100 box. {F} is the grey fill, {I} the ink.
_N = 'fill="none"'
ICONS = {
    "phone": '<rect x="30" y="6" width="40" height="88" rx="7"/><rect x="35" y="16" width="30" height="62" fill="{F}"/>'
             '<circle cx="50" cy="86" r="2.5" fill="{I}"/>',
    "tablet": '<rect x="16" y="8" width="68" height="84" rx="6"/><rect x="23" y="15" width="54" height="66" fill="{F}"/>',
    "laptop": '<rect x="18" y="18" width="64" height="46" rx="4"/><rect x="24" y="24" width="52" height="34" fill="{F}"/>'
              '<path d="M8 80 L18 64 H82 L92 80 Z"/>',
    "screen": '<rect x="8" y="14" width="84" height="56" rx="4"/><rect x="15" y="21" width="70" height="42" fill="{F}"/>'
              '<path d="M50 70 V86 M32 86 H68" ' + _N + '/>',
    "keyboard": '<rect x="6" y="32" width="88" height="36" rx="4"/>'
                '<path d="M14 43 H86 M14 51 H86" ' + _N + ' stroke-dasharray="6 4"/><path d="M30 60 H70" ' + _N + '/>',
    "camera": '<path d="M34 28 L40 16 H60 L66 28"/><rect x="10" y="28" width="80" height="52" rx="6"/>'
              '<circle cx="50" cy="54" r="17"/><circle cx="50" cy="54" r="8" fill="{F}"/>',
    "microphone": '<rect x="38" y="6" width="24" height="48" rx="12" fill="{F}"/>'
                  '<path d="M28 42 Q28 68 50 68 Q72 68 72 42 M50 68 V90 M36 90 H64" ' + _N + '/>',
    "cup": '<path d="M70 40 H78 Q88 40 88 52 Q88 64 78 64 H70" ' + _N + '/>'
           '<path d="M22 30 H70 V70 Q70 86 56 86 H36 Q22 86 22 70 Z"/>'
           '<path d="M36 20 Q32 14 36 8 M54 20 Q50 14 54 8" ' + _N + '/>',
    "glass": '<path d="M28 28 H72 L66 92 H34 Z"/><path d="M31 52 H69 L66 92 H34 Z" fill="{F}"/>'
             '<path d="M24 28 H76 M56 28 L64 6" ' + _N + '/>',
    "bottle": '<path d="M42 6 H58 V24 Q70 32 70 46 V88 Q70 94 64 94 H36 Q30 94 30 88 V46 Q30 32 42 24 Z"/>'
              '<rect x="30" y="52" width="40" height="20" fill="{F}"/>',
    "plate": '<ellipse cx="50" cy="56" rx="44" ry="28"/><ellipse cx="50" cy="54" rx="28" ry="16" fill="{F}"/>',
    "bag": '<path d="M34 38 Q34 10 50 10 Q66 10 66 38" ' + _N + '/><path d="M20 38 H80 L88 92 H12 Z"/>',
    "book": '<path d="M50 24 Q30 14 10 20 V80 Q30 74 50 84 Q70 74 90 80 V20 Q70 14 50 24 Z"/>'
            '<path d="M50 24 V84" ' + _N + '/>',
    "document": '<path d="M24 6 H62 L78 22 V94 H24 Z"/>'
                '<path d="M62 6 V22 H78 M34 40 H68 M34 54 H68 M34 68 H58" ' + _N + '/>',
    "box": '<path d="M50 10 L88 28 V72 L50 90 L12 72 V28 Z"/><path d="M12 28 L50 46 L88 28 M50 46 V90" ' + _N + '/>',
    "money": '<rect x="8" y="28" width="84" height="44" rx="4"/><circle cx="50" cy="50" r="12" fill="{F}"/>',
    "car": '<path d="M8 68 V52 Q8 46 16 44 L26 28 Q28 24 34 24 H66 Q72 24 74 28 L84 44 Q92 46 92 52 V68 Z"/>'
           '<path d="M20 44 H80 M50 25 V44" ' + _N + '/>'
           '<circle cx="28" cy="70" r="10" fill="{F}"/><circle cx="72" cy="70" r="10" fill="{F}"/>',
    "wheel": '<circle cx="50" cy="50" r="40"/><circle cx="50" cy="50" r="11" fill="{F}"/>'
             '<path d="M10 50 H39 M61 50 H90 M50 61 V90" ' + _N + '/>',
    "table": '<rect x="6" y="36" width="88" height="10" rx="2" fill="{F}"/><path d="M16 46 V90 M84 46 V90" ' + _N + '/>',
    "chair": '<rect x="28" y="8" width="10" height="48" rx="3" fill="{F}"/>'
             '<rect x="28" y="50" width="46" height="10" rx="3" fill="{F}"/><path d="M33 60 V92 M69 60 V92" ' + _N + '/>',
    "sofa": '<rect x="16" y="26" width="68" height="34" rx="8"/><rect x="22" y="56" width="56" height="22" rx="4"/>'
            '<rect x="6" y="44" width="18" height="36" rx="7" fill="{F}"/>'
            '<rect x="76" y="44" width="18" height="36" rx="7" fill="{F}"/>',
    "bed": '<rect x="6" y="56" width="88" height="18" rx="3" fill="{F}"/><rect x="12" y="42" width="26" height="14" rx="5"/>'
           '<path d="M6 30 V86 M94 52 V86" ' + _N + '/>',
    "window": '<rect x="14" y="10" width="72" height="80" rx="3" fill="{F}"/><path d="M50 10 V90 M14 50 H86" ' + _N + '/>',
    "door": '<rect x="26" y="6" width="48" height="88" rx="2"/><circle cx="64" cy="52" r="3" fill="{I}"/>',
    "mirror": '<ellipse cx="50" cy="42" rx="28" ry="36" fill="{F}"/>'
              '<path d="M50 78 V94 M34 94 H66 M38 30 L50 18" ' + _N + '/>',
    "lamp": '<path d="M34 10 H66 L78 46 H22 Z" fill="{F}"/><path d="M50 46 V88 M34 90 H66" ' + _N + '/>',
    "plant": '<path d="M50 62 V40" ' + _N + '/><path d="M50 46 Q28 42 26 20 Q48 24 50 46 Z" fill="{F}"/>'
             '<path d="M50 40 Q70 34 74 12 Q54 16 50 40 Z" fill="{F}"/><path d="M32 62 H68 L63 92 H37 Z"/>',
    "tree": '<rect x="45" y="58" width="10" height="36" fill="{F}"/><circle cx="50" cy="36" r="29"/>',
    "building": '<rect x="22" y="8" width="56" height="86"/><rect x="43" y="74" width="14" height="20" fill="{F}"/>'
                '<path d="M33 24 H45 M55 24 H67 M33 40 H45 M55 40 H67 M33 56 H45 M55 56 H67" ' + _N + '/>',
    "sun": '<circle cx="50" cy="50" r="18" fill="{F}"/>'
           '<path d="M50 12 V22 M50 78 V88 M12 50 H22 M78 50 H88 M23 23 L30 30 M70 70 L77 77 M23 77 L30 70 M70 30 L77 23" '
           + _N + '/>',
    "cosmetics": '<path d="M22 46 V28 L34 20 V46 Z" fill="{F}"/><rect x="18" y="46" width="20" height="44" rx="2"/>'
                 '<rect x="50" y="52" width="36" height="38" rx="5"/><rect x="48" y="40" width="40" height="12" rx="3" fill="{F}"/>',
    "clothes": '<path d="M36 12 Q50 24 64 12 L90 28 L80 46 L70 40 V90 H30 V40 L20 46 L10 28 Z"/>',
    "clock": '<circle cx="50" cy="50" r="38"/><path d="M50 26 V50 L66 60" ' + _N + '/>',
    "pet": '<path d="M22 40 L18 12 L40 26 Q50 22 60 26 L82 12 L78 40 Q86 56 78 72 Q66 90 50 90 Q34 90 22 72 Q14 56 22 40 Z"/>'
           '<circle cx="38" cy="52" r="3" fill="{I}"/><circle cx="62" cy="52" r="3" fill="{I}"/>'
           '<path d="M45 64 L50 69 L55 64" ' + _N + '/>',
}
OVERLAY_Y = {"top": 0.1, "center": 0.5, "bottom": 0.86}
CAMERA = {
    "zoom-in": "ZOOM IN", "zoom-out": "ZOOM OUT", "pan-left": "← PAN",
    "pan-right": "PAN →", "tilt-up": "↑ TILT", "tilt-down": "↓ TILT",
    "handheld": "HANDHELD", "follow": "FOLLOW",
}


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    sys.exit(code)


def fail(message):
    emit({"ok": False, "error": "bad_input", "message": message}, 1)


def esc(value):
    return html.escape(str(value), quote=True)


def wrap(text, width, size, max_lines):
    """Break text into lines that fit `width` pixels at font `size` (estimated)."""
    limit = max(4, int(width / (size * 0.56)))
    lines, current = [], ""
    for word in str(text).split():
        while len(word) > limit:                      # a single over-long word
            if current:
                lines.append(current)
                current = ""
            lines.append(word[:limit])
            word = word[limit:]
        candidate = (current + " " + word).strip()
        if len(candidate) <= limit:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:max(1, limit - 1)].rstrip() + "…"
    return lines


def text(x, y, value, size=12, anchor="middle", fill=INK, weight="400", style="normal"):
    return ('<text x="%.1f" y="%.1f" font-size="%d" text-anchor="%s" fill="%s" font-weight="%s" '
            'font-style="%s" font-family="%s">%s</text>'
            % (x, y, size, anchor, fill, weight, style, FONT, esc(value)))


def text_block(x, y, lines, size, **style):
    return [text(x, y + i * size * 1.25, line, size, **style) for i, line in enumerate(lines)]


def pick(mapping, value, default, warnings, what):
    if value in mapping:
        return mapping[value]
    if value is not None:
        warnings.append("Unknown %s %r; used %r." % (what, value, default))
    return mapping[default]


def coord(mapping, value, default, warnings, what):
    """A position: one of the mapping's words, or a number from 0 to 100."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return max(0.0, min(100.0, float(value))) / 100.0
    return pick(mapping, value, default, warnings, what)


def check_keys(item, allowed, what, warnings):
    for key in item:
        if key not in allowed:
            warnings.append("%s: unknown field %r was ignored; allowed fields: %s."
                            % (what, key, ", ".join(sorted(allowed))))


PATH_RE = re.compile(r"^[MmLlHhVvCcSsQqTtAaZz0-9eE\s,.+-]+$")
DRAW_FILLS = {"none": "none", "white": PAPER, "grey": FILL, "gray": FILL, "ink": INK}


def custom_body(paths, warnings):
    """Turn the agent's own drawing, a list of SVG path strings, into icon markup."""
    if not isinstance(paths, list):
        warnings.append("\"draw\" must be a list of SVG path strings; got %r." % (paths,))
        return None
    body = []
    for entry in paths[:40]:
        d, fill = entry, None
        if isinstance(entry, dict):
            d, fill = entry.get("d"), entry.get("fill")
        if not isinstance(d, str) or not d.strip() or len(d) > 2000 or not PATH_RE.match(d) \
                or d.strip()[0] not in "Mm":
            warnings.append("A \"draw\" path was skipped: it must be SVG path data starting with M, got %r."
                            % (entry if len(str(entry)) < 80 else str(entry)[:77] + "..."))
            continue
        if fill is not None and fill not in DRAW_FILLS:
            warnings.append("Unknown fill %r in \"draw\"; allowed: none, white, grey, ink." % (fill,))
            fill = None
        if fill is None:
            fill = "white" if d.strip()[-1] in "Zz" else "none"
        body.append('<path d="%s" fill="%s"/>' % (esc(d.strip()), DRAW_FILLS[fill]))
    return "".join(body) or None


def draw_icon(name, cx, cy, size, body=None):
    k = size / 100.0
    if body is None:
        body = ICONS[name].replace("{F}", FILL).replace("{I}", INK)
    return ('<g transform="translate(%.1f %.1f) scale(%.4f)" fill="%s" stroke="%s" stroke-width="%.2f" '
            'stroke-linejoin="round" stroke-linecap="round">%s</g>'
            % (cx - size / 2, cy - size / 2, k, PAPER, INK, 2.5 / k, body))


def halo_text(x, y, lines, size, **style):
    """Text with a paper-coloured outline, readable on top of the drawing."""
    return [part.replace("<text ", '<text stroke="%s" stroke-width="3.5" stroke-linejoin="round" '
                                   'paint-order="stroke" ' % PAPER, 1)
            for part in text_block(x, y, lines, size, **style)]


def load_frame(path, base_dir, number, warnings):
    """Return a video frame as a data URI, shrunk with ffmpeg when it is installed."""
    full = os.path.expanduser(str(path))
    if not os.path.isabs(full):
        full = os.path.join(base_dir, full)
    kind = FRAME_TYPES.get(os.path.splitext(full)[1].lower())
    if not os.path.isfile(full) or kind is None:
        warnings.append("Panel %d: frame is not an existing .jpg, .png or .webp file: %s." % (number, full))
        return None
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        proc = subprocess.run([ffmpeg, "-v", "error", "-i", full, "-vf", "scale='min(%d,iw)':-2" % FRAME_W,
                               "-frames:v", "1", "-q:v", "5", "-f", "image2pipe", "-vcodec", "mjpeg", "-"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if proc.returncode == 0 and proc.stdout:
            return "data:image/jpeg;base64," + base64.b64encode(proc.stdout).decode("ascii")
    with open(full, "rb") as fh:                        # no ffmpeg: embed the file as it is
        return "data:image/%s;base64,%s" % (kind, base64.b64encode(fh.read()).decode("ascii"))


def draw_backdrop(w, h, kind):
    line = 'fill="none" stroke="%s" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"' % SOFT
    if kind == "room":                                  # back wall, floor and a corner
        fy = h * 0.74
        return ['<rect x="0" y="%.1f" width="%.1f" height="%.1f" fill="#f3f4f6"/>' % (fy, w, h - fy),
                '<path d="M0 %.1f H%.1f M%.1f 0 V%.1f L0 %.1f" %s/>' % (fy, w, w * 0.16, fy, h * 0.9, line)]
    if kind == "street":                                # skyline, pavement, road markings
        hy = h * 0.6
        skyline = "M0 %.1f" % hy
        x = 0.0
        for width, height in ((0.18, 0.2), (0.14, 0.32), (0.2, 0.15), (0.16, 0.38), (0.14, 0.24), (0.18, 0.3)):
            skyline += " V%.1f H%.1f V%.1f" % (hy - h * height, x + w * width, hy)
            x += w * width
        return ['<rect x="0" y="%.1f" width="%.1f" height="%.1f" fill="#f3f4f6"/>' % (hy, w, h - hy),
                '<path d="%s" %s/>' % (skyline, line),
                '<path d="M0 %.1f H%.1f" %s/>' % (hy, w, line),
                '<path d="M%.1f %.1f V%.1f" %s stroke-dasharray="14 12"/>' % (w / 2, hy + h * 0.08, h, line)]
    if kind == "nature":                                # hills and a sun
        hy = h * 0.62
        return ['<path d="M0 %.1f Q%.1f %.1f %.1f %.1f T%.1f %.1f V%.1f H0 Z" fill="#f3f4f6" stroke="%s" stroke-width="1.5"/>'
                % (hy, w * 0.25, hy - h * 0.12, w * 0.5, hy, w, hy - h * 0.03, h, SOFT),
                '<circle cx="%.1f" cy="%.1f" r="%.1f" %s/>' % (w * 0.8, h * 0.14, min(w, h) * 0.06, line)]
    if kind == "car":                                   # windscreen and dashboard, seen from a seat
        dy = h * 0.66
        return ['<path d="M%.1f %.1f L%.1f %.1f H%.1f L%.1f %.1f Z" fill="#f3f4f6" stroke="%s" stroke-width="1.5" stroke-linejoin="round"/>'
                % (w * 0.04, dy, w * 0.16, h * 0.14, w * 0.84, w * 0.96, dy, SOFT),
                '<path d="M0 %.1f Q%.1f %.1f %.1f %.1f" %s/>' % (dy + h * 0.05, w / 2, dy - h * 0.03, w, dy + h * 0.05, line)]
    if kind == "tabletop":                              # a surface seen from above
        m = min(w, h) * 0.07
        return ['<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="10" fill="#f3f4f6" stroke="%s" stroke-width="1.5"/>'
                % (m, m, w - 2 * m, h - 2 * m, SOFT)]
    return []


def draw_object(w, h, item, warnings):
    cx = w * coord(X_POS, item.get("x"), "center", warnings, "object x")
    cy = h * coord(Y_POS, item.get("y"), "middle", warnings, "object y")
    shape = item.get("shape", "box")
    label = item.get("label", "")
    icon = item.get("icon")
    body = custom_body(item["draw"], warnings) if item.get("draw") is not None else None
    if icon is not None and icon not in ICONS:
        if body is None:
            warnings.append("Unknown icon %r; drew a labelled box. Use one of the icons or draw it "
                            "yourself with \"draw\". Icons: %s." % (icon, ", ".join(sorted(ICONS))))
            if not label:
                label = str(icon)
        icon = None
    if icon or body:
        size = w * pick(ICON_W, item.get("size"), "medium", warnings, "object size")
        parts = [draw_icon(icon, cx, cy, size, body)]
        if label:
            lines = wrap(label, max(size, 90), 11, 2)
            parts += halo_text(cx, min(cy + size / 2 + 13, h - 6 - (len(lines) - 1) * 14), lines, 11, weight="700")
        return parts
    if not label:
        warnings.append("An object has neither \"icon\" nor \"label\" and was not drawn.")
        return []
    if shape == "bar":
        bar_h = h * 0.1
        parts = ['<rect x="0" y="%.1f" width="%.1f" height="%.1f" fill="%s" stroke="%s" stroke-width="2"/>'
                 % (cy - bar_h / 2, w, bar_h, FILL, INK)]
        if label:
            parts.append(text(w / 2, cy + 4, label, 12))
        return parts
    ow = w * pick(OBJECT_W, item.get("size"), "medium", warnings, "object size")
    lines = wrap(label, ow - 10, 12, 3)
    oh = max(ow * 0.62, len(lines) * 15 + 14)
    if shape == "round":
        parts = ['<ellipse cx="%.1f" cy="%.1f" rx="%.1f" ry="%.1f" fill="%s" stroke="%s" stroke-width="2.5"/>'
                 % (cx, cy, ow / 2, oh / 2, PAPER, INK)]
    else:
        if shape != "box":
            warnings.append("Unknown object shape %r; used 'box'." % shape)
        parts = ['<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="6" fill="%s" stroke="%s" stroke-width="2.5"/>'
                 % (cx - ow / 2, cy - oh / 2, ow, oh, PAPER, INK)]
    parts += text_block(cx, cy + 4 - (len(lines) - 1) * 7.5, lines, 12)
    return parts


def draw_person(w, h, shot, item, warnings):
    scale, head_y = SHOTS[shot]
    r = min(w, h) * scale
    cx = w * coord(X_POS, item.get("x"), "center", warnings, "subject x")
    cy = h * head_y
    facing = item.get("facing", "camera")
    if facing not in ("camera", "away", "left", "right"):
        warnings.append("Unknown facing %r; used 'camera'." % facing)
        facing = "camera"
    hair = item.get("hair")
    if hair not in (None, "short", "long"):
        warnings.append("Unknown hair %r; drew none." % hair)
        hair = None
    pose = item.get("pose", "standing")
    if pose not in ("standing", "sitting"):
        warnings.append("Unknown pose %r; used 'standing'." % pose)
        pose = "standing"
    holds, held_body = item.get("holds"), None
    if isinstance(holds, list):
        held_body = custom_body(holds, warnings)
        holds = "custom" if held_body else None
    elif holds is not None and holds not in ICONS:
        warnings.append("Unknown icon %r in \"holds\"; nothing was drawn. Use one of the icons "
                        "or a list of paths. Icons: %s." % (holds, ", ".join(sorted(ICONS))))
        holds = None
    parts = []
    text_x = cx
    top = cy + r * 1.15
    if hair == "long":                                  # behind the head, down to the shoulders
        parts.append('<path d="M%.1f %.1f Q%.1f %.1f %.1f %.1f Q%.1f %.1f %.1f %.1f L%.1f %.1f Z" fill="%s" stroke="%s" '
                     'stroke-width="2.5" stroke-linejoin="round"/>'
                     % (cx - r * 1.25, cy + r * 1.75, cx - r * 1.5, cy - r * 1.25, cx, cy - r * 1.25,
                        cx + r * 1.5, cy - r * 1.25, cx + r * 1.25, cy + r * 1.75, cx - r * 1.25, cy + r * 1.75, INK, INK))
    if shot == "wide":                                  # full figure: torso and legs
        torso_w, torso_h, leg = r * 2.6, r * 4.2, r * 4.6
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%.1f" fill="%s" stroke="%s" stroke-width="2.5"/>'
                     % (cx - torso_w / 2, top, torso_w, torso_h, r * 0.8, FILL, INK))
        knee = (-1 if facing == "left" else 1) * r * 2.4 if pose == "sitting" else 0.0
        for dx in (-0.6, 0.6):
            parts.append('<path d="M%.1f %.1f H%.1f V%.1f" fill="none" stroke="%s" stroke-width="2.5" '
                         'stroke-linecap="round" stroke-linejoin="round"/>'
                         % (cx + r * dx, top + torso_h, cx + r * dx + knee,
                            top + torso_h + (leg * 0.55 if knee else leg), INK))
        body_bottom = top + torso_h
    else:                                               # shoulders running off the frame
        half = r * 2.0
        parts.append(
            '<path d="M%.1f %.1f L%.1f %.1f Q%.1f %.1f %.1f %.1f L%.1f %.1f Q%.1f %.1f %.1f %.1f L%.1f %.1f Z" '
            'fill="%s" stroke="%s" stroke-width="2.5" stroke-linejoin="round"/>'
            % (cx - half, h + 6, cx - half, top + r * 0.9, cx - half, top, cx - r * 0.5, top,
               cx + r * 0.5, top, cx + half, top, cx + half, top + r * 0.9, cx + half, h + 6, FILL, INK))
        body_bottom = h
    parts.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s" stroke="%s" stroke-width="2.5"/>'
                 % (cx, cy, r, INK if facing == "away" else PAPER, INK))
    if hair and facing != "away":                       # a cap of hair over the top of the head
        parts.append('<path d="M%.1f %.1f A%.1f %.1f 0 0 1 %.1f %.1f Q%.1f %.1f %.1f %.1f Z" fill="%s" stroke="%s" '
                     'stroke-width="2.5" stroke-linejoin="round"/>'
                     % (cx - r * 0.95, cy - r * 0.3, r, r, cx + r * 0.95, cy - r * 0.3,
                        cx, cy - r * 0.85, cx - r * 0.95, cy - r * 0.3, INK, INK))
    if facing == "camera":
        for dx in (-0.35, 0.35):
            parts.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s"/>' % (cx + r * dx, cy - r * 0.1, max(1.2, r * 0.08), INK))
        parts.append('<path d="M%.1f %.1f Q%.1f %.1f %.1f %.1f" fill="none" stroke="%s" stroke-width="2.5" stroke-linecap="round"/>'
                     % (cx - r * 0.3, cy + r * 0.4, cx, cy + r * 0.65, cx + r * 0.3, cy + r * 0.4, INK))
    elif facing in ("left", "right"):
        side = -1 if facing == "left" else 1
        parts.append('<path d="M%.1f %.1f L%.1f %.1f L%.1f %.1f Z" fill="%s" stroke="%s" stroke-width="2.5" stroke-linejoin="round"/>'
                     % (cx + side * r * 0.92, cy - r * 0.18, cx + side * r * 1.3, cy + r * 0.12,
                        cx + side * r * 0.92, cy + r * 0.3, PAPER, INK))
        parts.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s"/>' % (cx + side * r * 0.45, cy - r * 0.15, max(1.2, r * 0.08), INK))
    if holds:                                           # an arm and the thing in the hand
        side = -1 if (facing == "left" or (facing != "right" and cx > w * 0.6)) else 1
        if shot == "wide":
            size = r * 2.6
            hx, hy = cx + side * r * 2.9, top + r * 1.7
            sx, sy = cx + side * r * 1.3, top + r * 0.9
        else:
            size = min(r * 1.5, w * 0.34)
            hx, hy = cx + side * min(r * 1.5, w * 0.3), min(top + r * 1.3, h - size / 2 - 6)
            sx, sy = cx + side * r * 1.9, min(top + r * 2.6, h + 6)
        parts.append('<path d="M%.1f %.1f L%.1f %.1f" fill="none" stroke="%s" stroke-width="%.1f" stroke-linecap="round"/>'
                     % (sx, sy, hx, hy + size * 0.3, INK, max(2.5, r * 0.16)))
        parts.append(draw_icon(holds, hx, hy, size, held_body))
        if shot != "wide":
            text_x = cx - side * r * 0.7                # keep the words clear of the hand
    note_y = min(body_bottom - 8, top + max(18, r * 0.9))
    if item.get("label"):
        lines = wrap(item["label"], max(60, r * 3.4), 12, 1)
        parts += halo_text(text_x, note_y, lines, 12, weight="700")
        note_y += 15
    if item.get("action"):
        lines = wrap(item["action"], max(70, r * 3.6), 11, 2)
        parts += halo_text(text_x, note_y, lines, 11, fill=ACCENT)
    return parts


def draw_overlays(w, h, overlays, warnings):
    parts, used = [], {}
    for overlay in overlays:
        if not isinstance(overlay, dict) or not overlay.get("text"):
            warnings.append("An overlay without \"text\" was skipped.")
            continue
        check_keys(overlay, OVERLAY_KEYS, "Overlay", warnings)
        position = overlay.get("position", "bottom")
        y = h * pick(OVERLAY_Y, position, "bottom", warnings, "overlay position")
        lines = wrap(overlay["text"], w * 0.8, 14, 3)
        box_h = len(lines) * 17.5 + 10
        box_w = min(w * 0.9, max(len(line) for line in lines) * 14 * 0.6 + 22)
        top = y - box_h / 2 + used.get(position, 0)
        top = max(4, min(h - box_h - 4, top))
        used[position] = used.get(position, 0) + box_h + 4
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="5" fill="%s"/>'
                     % ((w - box_w) / 2, top, box_w, box_h, INK))
        parts += text_block(w / 2, top + 19, lines, 14, fill=PAPER, weight="700")
    return parts


def draw_panel(panel, number, w, h, clip_id, warnings, base_dir="."):
    shot = panel.get("shot")
    if shot not in SHOTS:
        warnings.append("Panel %d: unknown shot %r; used 'medium'." % (number, shot))
        shot = "medium"
    check_keys(panel, PANEL_KEYS, "Panel %d" % number, warnings)
    objects, subjects = [], []
    for key, keys, found in (("objects", OBJECT_KEYS, objects), ("subjects", SUBJECT_KEYS, subjects)):
        for item in panel.get(key) or []:
            if not isinstance(item, dict):
                warnings.append("Panel %d: every entry of \"%s\" must be an object like {...}; %r was skipped."
                                % (number, key, item))
                continue
            check_keys(item, keys, "Panel %d %s" % (number, key), warnings)
            found.append(item)
    traced = load_frame(panel["frame"], base_dir, number, warnings) if panel.get("frame") else None
    if traced:
        objects, subjects = [], []
    elif not objects and not subjects:
        warnings.append("Panel %d shows no people and no objects: the picture is empty. "
                        "Add the main things visible in the frame." % number)
    scene = ['<clipPath id="%s"><rect width="%.1f" height="%.1f" rx="4"/></clipPath>' % (clip_id, w, h),
             '<g clip-path="url(#%s)">' % clip_id,
             '<rect width="%.1f" height="%.1f" fill="%s"/>' % (w, h, PAPER)]
    backdrop = panel.get("backdrop")
    if backdrop is not None and backdrop not in BACKDROPS:
        warnings.append("Panel %d: unknown backdrop %r; drew none. Backdrops: %s."
                        % (number, backdrop, ", ".join(BACKDROPS)))
    if traced:
        scene.append('<image href="%s" x="0" y="0" width="%.1f" height="%.1f" preserveAspectRatio="xMidYMid slice"/>'
                     % (traced, w, h))
    else:
        scene += draw_backdrop(w, h, backdrop)
    for item in objects:
        if item.get("layer", "behind") != "front":
            scene += draw_object(w, h, item, warnings)
    for item in subjects:
        scene += draw_person(w, h, shot, item, warnings)
    for item in objects:
        if item.get("layer") == "front":
            scene += draw_object(w, h, item, warnings)
    overlays = panel.get("overlay") or []
    if not traced:                                      # a real frame already shows its text
        scene += draw_overlays(w, h, overlays, warnings)
    scene.append("</g>")
    scene.append('<rect x="0" y="0" width="%.1f" height="%.1f" rx="4" fill="none" stroke="%s" stroke-width="2.5"/>' % (w, h, INK))

    # Caption under the frame: number and time, tags, spoken words, note.
    y = h + 22
    heading = "%d" % number
    if panel.get("time"):
        heading += "  \u00b7  %s" % panel["time"]
    scene.append(text(0, y, heading, 14, anchor="start", weight="700"))

    y += 10
    x = 0.0
    badge = shot.upper()
    badge_w = len(badge) * 7.2 + 14
    scene.append('<rect x="0" y="%.1f" width="%.1f" height="19" rx="4" fill="%s"/>' % (y, badge_w, ACCENT))
    scene.append(text(7, y + 13.5, badge, 11, anchor="start", fill=PAPER, weight="700"))
    x += badge_w + 6
    camera = panel.get("camera")
    if camera and camera != "static":
        tag = CAMERA.get(camera, str(camera).upper())
        tag_w = len(tag) * 7.2 + 14
        scene.append('<rect x="%.1f" y="%.1f" width="%.1f" height="18" rx="4" fill="%s" stroke="%s" stroke-width="1.5"/>'
                     % (x + 0.75, y + 0.5, tag_w, PAPER, INK))
        scene.append(text(x + 0.75 + tag_w / 2, y + 13.5, tag, 11, weight="700"))
        x += tag_w + 8
    if panel.get("setting"):
        scene.append(text(x, y + 13.5, wrap(panel["setting"], max(40, w - x), 12, 1)[0], 12,
                          anchor="start", fill=SOFT, style="italic"))
    y += 37

    shown = [str(o["text"]) for o in overlays if isinstance(o, dict) and o.get("text")] if traced else []
    if shown:
        lines = wrap("TEXT: " + " / ".join(shown), w, 11, 3)
        scene += text_block(0, y, lines, 11, anchor="start", weight="700")
        y += len(lines) * 14 + 4
    if panel.get("spoken"):
        lines = wrap("\u201c%s\u201d" % panel["spoken"], w, 12, 4)
        scene += text_block(0, y, lines, 12, anchor="start")
        y += len(lines) * 15 + 4
    if panel.get("note"):
        lines = wrap(panel["note"], w, 11, 2)
        scene += text_block(0, y, lines, 11, anchor="start", fill=SOFT, style="italic")
        y += len(lines) * 14
    return scene, y - h


def parse_aspect(value):
    try:
        width, height = str(value).replace("x", ":").split(":")
        ratio = float(width) / float(height)
        if 0.3 <= ratio <= 3.5:
            return ratio
    except (ValueError, ZeroDivisionError):
        pass
    fail("aspect must look like \"9:16\" or \"1080x1920\", got %r." % (value,))


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  :root { --bg: #eef1f5; }
  @media (prefers-color-scheme: dark) { :root { --bg: #1b1f24; } }
  body { margin: 0; padding: 16px; background: var(--bg); }
  svg { display: block; width: 100%; max-width: __WIDTH__px; height: auto; margin: 0 auto; border-radius: 8px; }
</style></head><body>
__SVG__
</body></html>
"""


def main():
    parser = argparse.ArgumentParser(description="Draw a storyboard from a JSON scene description.")
    parser.add_argument("spec", nargs="?", help="Path to the storyboard JSON")
    parser.add_argument("--out", help="Output directory (default: next to the JSON file)")
    parser.add_argument("--columns", type=int, help="Panels per row (default: 4 for vertical video, 3 otherwise)")
    parser.add_argument("--list-icons", action="store_true", help="Print the icon and backdrop names and exit")
    args = parser.parse_args()

    if args.list_icons:
        emit({"ok": True, "icons": sorted(ICONS), "backdrops": list(BACKDROPS)})
    if not args.spec:
        fail("Pass the path to the storyboard JSON.")
    spec_path = os.path.abspath(os.path.expanduser(args.spec))
    if not os.path.isfile(spec_path):
        fail("No such file: %s" % spec_path)
    try:
        with open(spec_path, encoding="utf-8") as fh:
            spec = json.load(fh)
    except ValueError as exc:
        fail("The file is not valid JSON: %s" % exc)
    panels = spec.get("panels") if isinstance(spec, dict) else None
    if not isinstance(panels, list) or not panels:
        fail("The description needs a non-empty \"panels\" list.")
    for number, panel in enumerate(panels, 1):
        if not isinstance(panel, dict):
            fail("Panel %d must be an object." % number)

    ratio = parse_aspect(spec.get("aspect", "9:16"))
    w, h = PANEL_W, PANEL_W / ratio
    columns = args.columns or (4 if ratio < 1 else 3)
    columns = max(1, min(columns, len(panels)))
    rows = -(-len(panels) // columns)
    title = str(spec.get("title") or "Storyboard")
    header = 58.0
    total_w = MARGIN * 2 + columns * w + (columns - 1) * GAP

    warnings = []
    drawn = [draw_panel(panel, i + 1, w, h, "clip%d" % (i + 1), warnings, os.path.dirname(spec_path))
             for i, panel in enumerate(panels)]
    row_heights = [h + max(caption for _, caption in drawn[r * columns:(r + 1) * columns])
                   for r in range(rows)]
    total_h = MARGIN + header + sum(row_heights) + (rows - 1) * GAP + MARGIN - 8

    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %.0f %.0f" width="%.0f" height="%.0f">'
           % (total_w, total_h, total_w, total_h),
           '<rect width="%.0f" height="%.0f" fill="%s"/>' % (total_w, total_h, "#f7f8fa"),
           text(MARGIN, MARGIN + 22, wrap(title, total_w - 2 * MARGIN, 22, 1)[0], 22, anchor="start", weight="700")]
    for index, (parts, _) in enumerate(drawn):
        row = index // columns
        x = MARGIN + (index % columns) * (w + GAP)
        y = MARGIN + header + sum(row_heights[:row]) + row * GAP
        svg.append('<g transform="translate(%.1f %.1f)">' % (x, y))
        svg += parts
        svg.append("</g>")
    svg.append("</svg>")
    svg_text = "\n".join(svg)

    out_dir = os.path.abspath(os.path.expanduser(args.out)) if args.out else os.path.dirname(spec_path)
    os.makedirs(out_dir, exist_ok=True)
    svg_path = os.path.join(out_dir, "storyboard.svg")
    html_path = os.path.join(out_dir, "storyboard.html")
    with open(svg_path, "w", encoding="utf-8") as fh:
        fh.write(svg_text + "\n")
    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(PAGE.replace("__TITLE__", esc(title)).replace("__WIDTH__", "%.0f" % total_w)
                 .replace("__SVG__", svg_text))

    seen = []
    for warning in warnings:
        if warning not in seen:
            seen.append(warning)
    emit({"ok": True, "svg": svg_path, "html": html_path, "panel_count": len(panels),
          "columns": columns, "warnings": seen})


if __name__ == "__main__":
    main()
