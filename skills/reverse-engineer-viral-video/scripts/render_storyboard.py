#!/usr/bin/env python3
"""Draw a storyboard of simple schematic pictures, one panel per scene.

Reads a JSON description of the scenes and draws every panel from a small set
of fixed shapes, so the result looks the same whoever wrote the description.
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
          "shot": "close-up",
          "setting": "kitchen",
          "subjects": [{"x": "center", "facing": "camera", "label": "host",
                        "action": "points at camera"}],
          "objects": [{"label": "phone on tripod", "shape": "box", "x": "right",
                       "y": "middle", "size": "small", "layer": "front"}],
          "overlay": [{"text": "3 MISTAKES", "position": "top"}],
          "camera": "zoom-in",
          "spoken": "You are doing this wrong.",
          "note": "fast cut"
        }
      ]
    }

Only "panels" and each panel's "shot" are required.

    aspect    width:height of the video frame (default 9:16)
    shot      close-up | medium | wide: how large people are drawn
    subjects  people. x: left | center | right. facing: camera | away | left | right
    objects   labelled things. shape: box | round | bar (a table, counter or floor).
              x: left | center | right. y: top | middle | bottom.
              size: small | medium | large. layer: behind | front (of the people)
    overlay   text shown on screen. position: top | center | bottom
    camera    static | zoom-in | zoom-out | pan-left | pan-right | tilt-up |
              tilt-down | handheld | follow

On failure it prints {"ok": false, "error": "bad_input", "message": "..."} and
exits with status 1.

Usage:
    render_storyboard.py <storyboard.json> [--out DIR] [--columns N]

Works on Python 3.9+ with no other dependencies.
"""

import argparse
import html
import json
import os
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


def draw_object(w, h, item, warnings):
    cx = w * pick(X_POS, item.get("x"), "center", warnings, "object x")
    cy = h * pick(Y_POS, item.get("y"), "middle", warnings, "object y")
    shape = item.get("shape", "box")
    label = item.get("label", "")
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
    cx = w * pick(X_POS, item.get("x"), "center", warnings, "subject x")
    cy = h * head_y
    facing = item.get("facing", "camera")
    if facing not in ("camera", "away", "left", "right"):
        warnings.append("Unknown facing %r; used 'camera'." % facing)
        facing = "camera"
    parts = []
    top = cy + r * 1.15
    if shot == "wide":                                  # full figure: torso and legs
        torso_w, torso_h, leg = r * 2.6, r * 4.2, r * 4.6
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%.1f" fill="%s" stroke="%s" stroke-width="2.5"/>'
                     % (cx - torso_w / 2, top, torso_w, torso_h, r * 0.8, FILL, INK))
        for dx in (-0.6, 0.6):
            parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2.5" stroke-linecap="round"/>'
                         % (cx + r * dx, top + torso_h, cx + r * dx, top + torso_h + leg, INK))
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
    note_y = min(body_bottom - 8, top + max(18, r * 0.9))
    if item.get("label"):
        lines = wrap(item["label"], max(60, r * 3.4), 12, 1)
        parts += text_block(cx, note_y, lines, 12, weight="700")
        note_y += 15
    if item.get("action"):
        lines = wrap(item["action"], max(70, r * 3.6), 11, 2)
        parts += text_block(cx, note_y, lines, 11, fill=ACCENT)
    return parts


def draw_overlays(w, h, overlays, warnings):
    parts, used = [], {}
    for overlay in overlays:
        if not isinstance(overlay, dict) or not overlay.get("text"):
            continue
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


def draw_panel(panel, number, w, h, clip_id, warnings):
    shot = panel.get("shot")
    if shot not in SHOTS:
        warnings.append("Panel %d: unknown shot %r; used 'medium'." % (number, shot))
        shot = "medium"
    objects = [o for o in panel.get("objects") or [] if isinstance(o, dict)]
    scene = ['<clipPath id="%s"><rect width="%.1f" height="%.1f" rx="4"/></clipPath>' % (clip_id, w, h),
             '<g clip-path="url(#%s)">' % clip_id,
             '<rect width="%.1f" height="%.1f" fill="%s"/>' % (w, h, PAPER)]
    for item in objects:
        if item.get("layer", "behind") != "front":
            scene += draw_object(w, h, item, warnings)
    for item in panel.get("subjects") or []:
        if isinstance(item, dict):
            scene += draw_person(w, h, shot, item, warnings)
    for item in objects:
        if item.get("layer") == "front":
            scene += draw_object(w, h, item, warnings)
    scene += draw_overlays(w, h, panel.get("overlay") or [], warnings)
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
    parser.add_argument("spec", help="Path to the storyboard JSON")
    parser.add_argument("--out", help="Output directory (default: next to the JSON file)")
    parser.add_argument("--columns", type=int, help="Panels per row (default: 4 for vertical video, 3 otherwise)")
    args = parser.parse_args()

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
    drawn = [draw_panel(panel, i + 1, w, h, "clip%d" % (i + 1), warnings) for i, panel in enumerate(panels)]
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
