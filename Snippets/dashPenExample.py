"""Visual example for fontTools.pens.dashPen.DashPen.

Builds a few synthetic contours entirely in memory (no font file needed),
converts them into real dashed sub-paths with :class:`DashPen`, and writes a
self-contained SVG showing, for each row: the original outline on the left and
the editable dashed geometry on the right.  The dashed rows are plain path
elements - actual sub-paths, not a stroke-dasharray presentation effect.

Run::

    python Snippets/dashPenExample.py

and open the generated ``dashPenExample.svg`` in a browser or an editor.
"""

import os
import tempfile

from fontTools.pens.dashPen import DashPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen


def _toSvgPath(recording):
    pen = SVGPathPen(None)
    recording.replay(pen)
    return pen.getCommands()


def _drawContours(pen):
    # A closed rounded rectangle mixing lines and cubic Beziers.
    x, y, w, h, r = 0, 0, 220, 110, 25
    pen.moveTo((x + r, y))
    pen.lineTo((x + w - r, y))
    pen.curveTo((x + w, y), (x + w, y), (x + w, y + r))
    pen.lineTo((x + w, y + h - r))
    pen.curveTo((x + w, y + h), (x + w, y + h), (x + w - r, y + h))
    pen.lineTo((x + r, y + h))
    pen.curveTo((x, y + h), (x, y + h), (x, y + h - r))
    pen.lineTo((x, y + r))
    pen.curveTo((x, y), (x, y), (x + r, y))
    pen.closePath()

    # An open quadratic wave.
    pen.moveTo((260, 90))
    pen.qCurveTo((310, 0), (360, 90))
    pen.qCurveTo((410, 180), (460, 90))
    pen.endPath()

    # An open cubic S-curve.
    pen.moveTo((500, 20))
    pen.curveTo((620, 20), (500, 160), (620, 160))
    pen.endPath()


def _buildRow(dashLength, gapLength, phase):
    source = RecordingPen()
    _drawContours(source)

    dashed = RecordingPen()
    source.replay(
        DashPen(dashed, dashLength=dashLength, gapLength=gapLength, phase=phase)
    )
    return _toSvgPath(source), _toSvgPath(dashed)


def main():
    settings = [
        (18, 10, 0, "dash 18 / gap 10 / phase 0"),
        (18, 10, 14, "dash 18 / gap 10 / phase 14"),
        (8, 6, 0, "dash 8 / gap 6 / phase 0"),
    ]
    row_height = 200
    width, height = 1280, row_height * len(settings) + 40

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="white"/>',
    ]
    for i, (dash, gap, phase, label) in enumerate(settings):
        source_path, dashed_path = _buildRow(dash, gap, phase)
        top = 30 + i * row_height
        parts.append(
            f'<text x="20" y="{top - 12}" font-family="sans-serif" '
            f'font-size="16" fill="#333">{label}</text>'
        )
        # Original: thin reference outline.
        parts.append(
            f'<g transform="translate(20,{top})">'
            f'<path d="{source_path}" fill="none" stroke="#bbb" '
            f'stroke-width="1"/></g>'
        )
        # Dashed: independent sub-paths produced by DashPen.
        parts.append(
            f'<g transform="translate(660,{top})">'
            f'<path d="{dashed_path}" fill="none" stroke="#c0392b" '
            f'stroke-width="3" stroke-linecap="round"/></g>'
        )
    parts.append("</svg>")

    output = os.path.join(tempfile.gettempdir(), "dashPenExample.svg")
    with open(output, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    print(f"wrote {output}")


if __name__ == "__main__":
    main()
