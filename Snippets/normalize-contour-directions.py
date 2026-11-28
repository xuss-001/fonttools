#!/usr/bin/env python3
"""Show the effect of normalizeContourDirections on non-zero winding fill.

The generated SVG contains the same shuffled contours twice: once with their
original directions and once after normalization. Both panels use the default
non-zero fill rule. Run with:

    python Snippets/normalize-contour-directions.py before-after.svg
"""

import argparse

from fontTools.pens.contourDirectionPen import normalizeContourDirections
from fontTools.pens.recordingPen import replayRecording
from fontTools.pens.svgPathPen import SVGPathPen


KAPPA = 0.5522847498307936


def _rect(x0, y0, x1, y1, clockwise=False):
    points = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if clockwise:
        points.reverse()
    recording = [("moveTo", (points[0],))]
    recording.extend(("lineTo", (point,)) for point in points[1:])
    recording.append(("closePath", ()))
    return recording


def _ellipse(cx, cy, rx, ry, clockwise=False):
    right = (cx + rx, cy)
    top = (cx, cy + ry)
    left = (cx - rx, cy)
    bottom = (cx, cy - ry)
    recording = [
        ("moveTo", (right,)),
        (
            "curveTo",
            (
                (cx + rx, cy + ry * KAPPA),
                (cx + rx * KAPPA, cy + ry),
                top,
            ),
        ),
        (
            "curveTo",
            (
                (cx - rx * KAPPA, cy + ry),
                (cx - rx, cy + ry * KAPPA),
                left,
            ),
        ),
        (
            "curveTo",
            (
                (cx - rx, cy - ry * KAPPA),
                (cx - rx * KAPPA, cy - ry),
                bottom,
            ),
        ),
        (
            "curveTo",
            (
                (cx + rx * KAPPA, cy - ry),
                (cx + rx, cy - ry * KAPPA),
                right,
            ),
        ),
        ("closePath", ()),
    ]
    if clockwise:
        from fontTools.pens.reverseContourPen import reversedContour

        return list(reversedContour(recording))
    return recording


def _path(recording):
    pen = SVGPathPen(None, precision=2)
    replayRecording(recording, pen)
    return pen.getCommands()


def _panel(title, subtitle, recording, x, y, hairline):
    return f"""
  <g transform="translate({x} {y})">
    <text class="title" x="0" y="-24">{title}</text>
    <text class="subtitle" x="0" y="-7">{subtitle}</text>
    <rect class="board" x="0" y="0" width="340" height="220"/>
    <path class="ink" d="{_path(recording)}"/>
    <g class="hairline">{hairline}</g>
  </g>"""


def make_svg():
    outer_one = [
        ("moveTo", ((20, 25),)),
        ("lineTo", ((175, 25),)),
        ("curveTo", ((195, 25), (205, 45), (205, 65))),
        ("lineTo", ((205, 155),)),
        ("curveTo", ((205, 178), (193, 200), (170, 200))),
        ("lineTo", ((20, 200),)),
        ("lineTo", ((20, 25),)),
        ("closePath", ()),
    ]
    hole_one = _ellipse(105, 112, 53, 62)
    island_one = _ellipse(105, 112, 22, 25)
    outer_two = _rect(230, 45, 320, 175)
    hole_two = _rect(250, 72, 300, 148)

    # Deliberately shuffle contour order; all contours start counter-clockwise.
    recording = hole_one + outer_two + island_one + outer_one + hole_two
    normalized = normalizeContourDirections(recording)

    hairlines = "\n      ".join(
        f'<path d="{_path(contour)}"/>'
        for contour in (outer_one, hole_one, island_one, outer_two, hole_two)
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 300">
  <style>
    .board {{ fill: #f5f2ea; stroke: #d7d1c3; }}
    .ink {{ fill: #19231f; fill-rule: nonzero; }}
    .hairline path {{ fill: none; stroke: #f5f2ea; stroke-width: 0.8; }}
    .title {{ font: 600 15px sans-serif; fill: #19231f; }}
    .subtitle {{ font: 12px sans-serif; fill: #66746d; }}
    .note {{ font: 12px sans-serif; fill: #66746d; }}
  </style>
  <rect width="760" height="300" fill="white"/>
  <text class="title" x="20" y="30">Contour direction normalization</text>
  <text class="note" x="20" y="50">Same contours, same non-zero fill rule</text>
{_panel(
    "Before",
    "same winding: holes and islands are filled",
    recording,
    20,
    90,
    hairlines,
)}
{_panel(
    "After",
    "alternating winding: holes are preserved",
    normalized,
    400,
    90,
    hairlines,
)}
</svg>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output",
        nargs="?",
        default="normalize-contour-directions.svg",
        help="output SVG path (default: %(default)s)",
    )
    args = parser.parse_args()
    with open(args.output, "w", encoding="utf-8") as output:
        output.write(make_svg())


if __name__ == "__main__":
    main()
