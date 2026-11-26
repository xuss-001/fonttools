"""Convert contours into dashed paths made of real, editable sub-paths.

Unlike a mere stroke style (which only changes how an *unmodified* outline is
displayed), :class:`DashPen` rebuilds the geometry: it walks each contour by
arc length and emits separate sub-paths for the "on" portions of a dash
pattern.  The resulting paths can be replayed through any other pen, edited or
exported just like ordinary outlines.  Both straight lines and quadratic /
cubic Bezier curves are supported, and curved pieces are kept as curves
(split at the arc-length boundaries rather than flattened).

Example::

    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.pens.dashPen import DashPen

    rec = RecordingPen()
    dashPen = DashPen(rec, dashLength=40, gapLength=20)
    glyph.draw(dashPen)
    # rec now contains one open sub-path per dash.
"""

from __future__ import annotations

import math

from fontTools.misc.bezierTools import (
    calcCubicArcLength,
    calcQuadraticArcLength,
    splitCubicAtT,
    splitQuadraticAtT,
)
from fontTools.pens.basePen import BasePen

__all__ = ["DashPen"]


def _lineLength(p0, p1):
    return math.hypot(p1[0] - p0[0], p1[1] - p0[1])


def _tAtArcLength(segment, length, distance, tolerance=0.005):
    """Return the parameter t at which ``distance`` units of arc length have
    been travelled along ``segment``.

    ``segment`` is a tuple of points: two points for a line, three for a
    quadratic Bezier or four for a cubic Bezier.  ``length`` is the total arc
    length of the segment.  The result is found with Newton's method, falling
    back to bracketed bisection, so the requested distance is measured along
    the actual geometry rather than assumed to scale linearly with t.
    """
    if distance <= 0.0:
        return 0.0
    if distance >= length:
        return 1.0

    n = len(segment)
    if n == 2:
        return distance / length

    lo, hi = 0.0, 1.0
    t = distance / length  # good initial guess for nearly uniform curves
    for _ in range(32):
        if n == 3:
            p0, p1, p2 = segment
            prefix = splitQuadraticAtT(p0, p1, p2, t)[0]
            arc = calcQuadraticArcLength(*prefix)
            dx = 2 * ((1 - t) * (p1[0] - p0[0]) + t * (p2[0] - p1[0]))
            dy = 2 * ((1 - t) * (p1[1] - p0[1]) + t * (p2[1] - p1[1]))
        else:
            p0, p1, p2, p3 = segment
            prefix = splitCubicAtT(p0, p1, p2, p3, t)[0]
            arc = calcCubicArcLength(*prefix, tolerance=tolerance)
            mt = 1.0 - t
            dx = (
                3 * mt * mt * (p1[0] - p0[0])
                + 6 * mt * t * (p2[0] - p1[0])
                + 3 * t * t * (p3[0] - p2[0])
            )
            dy = (
                3 * mt * mt * (p1[1] - p0[1])
                + 6 * mt * t * (p2[1] - p1[1])
                + 3 * t * t * (p3[1] - p2[1])
            )

        residual = arc - distance
        if abs(residual) <= 1e-9:
            return t
        if residual < 0.0:
            lo = t
        else:
            hi = t
        speed = math.hypot(dx, dy)
        newton_t = t - residual / speed if speed > 1e-9 else None
        if newton_t is not None and lo < newton_t < hi:
            t = newton_t
        else:
            t = 0.5 * (lo + hi)
    return t


def _splitSegment(segment, t):
    """Split a segment (line / quadratic / cubic) at t and return the two
    resulting sub-segments."""
    n = len(segment)
    if n == 2:
        p0, p1 = segment
        mid = (p0[0] + t * (p1[0] - p0[0]), p0[1] + t * (p1[1] - p0[1]))
        return ((p0, mid), (mid, p1))
    if n == 3:
        return splitQuadraticAtT(*segment, t)
    return splitCubicAtT(*segment, t)


class DashPen(BasePen):
    """Pen that turns solid contours into dashed contours.

    The pen consumes an ordinary outline (lines, quadratic and cubic Beziers)
    and writes a new outline to ``outPen`` in which every "on" portion of the
    dash pattern becomes its own open sub-path, while the "off" (gap) portions
    are dropped.  Dashing is driven by the actual arc length, so dashes stay
    evenly spaced even on curves, and curved pieces are emitted as curves
    rather than flattened polylines.

    The dash pattern is continuous along each contour: the pattern position is
    carried from one segment to the next, and for closed contours across the
    closing join, so a dash that straddles a segment boundary (or the
    start/end join) is emitted as one uninterrupted sub-path.

    Args:
        outPen: Pen receiving the dashed sub-paths.
        dashLength: Length (in the contour's coordinate units) of each solid
            dash. Must be greater than zero.
        gapLength: Length of each gap between dashes. Must be greater than zero.
        phase: Starting offset of the dash pattern, measured from the start of
            each contour. At distance ``phase`` (and every
            ``dashLength + gapLength`` thereafter) a new dash begins. Negative
            values are accepted and normalized modulo the pattern period.
        glyphSet: Optional glyph set used to decompose components, as in
            :class:`~fontTools.pens.basePen.BasePen`.
        tolerance: Precision of cubic arc-length calculations.

    The source outline is never modified: the pen only writes to ``outPen``.
    """

    def __init__(
        self,
        outPen,
        dashLength,
        gapLength,
        phase=0,
        glyphSet=None,
        tolerance=0.005,
    ):
        super().__init__(glyphSet)
        if dashLength <= 0:
            raise ValueError("dashLength must be greater than zero")
        if gapLength <= 0:
            raise ValueError("gapLength must be greater than zero")
        self._outPen = outPen
        self.dashLength = float(dashLength)
        self.gapLength = float(gapLength)
        self.period = self.dashLength + self.gapLength
        self.tolerance = tolerance
        self.phase = float(phase) % self.period
        # Position within the repeating pattern, kept in [0, period).
        self._patternPos = self.phase
        self._dashActive = False
        self._contourStart = None
        self._contourSegments = []

    def moveTo(self, pt):
        self._endDash()
        self._contourStart = pt
        self._contourSegments = []
        # Each contour starts its own, uninterrupted dash pattern.
        self._patternPos = self.phase
        super().moveTo(pt)

    def _moveTo(self, pt):
        pass

    def _lineTo(self, pt):
        segment = (self._getCurrentPoint(), pt)
        self._contourSegments.append(segment)
        self._dashSegment(segment)

    def _curveToOne(self, pt1, pt2, pt3):
        segment = (self._getCurrentPoint(), pt1, pt2, pt3)
        self._contourSegments.append(segment)
        self._dashSegment(segment)

    def _qCurveToOne(self, pt1, pt2):
        segment = (self._getCurrentPoint(), pt1, pt2)
        self._contourSegments.append(segment)
        self._dashSegment(segment)

    def _closePath(self):
        current = self._getCurrentPoint()
        if current is not None and current != self._contourStart:
            # Implicit closing line, mirroring BasePen._closePath.
            segment = (current, self._contourStart)
            self._contourSegments.append(segment)
            self._dashSegment(segment)
        if self._dashActive:
            # A dash may still be open at the join: continue it from the
            # contour start until the pattern reaches its next gap, so the
            # dash wraps naturally around the seam.
            self._wrapDashAroundJoin()
        self._endDash()

    def _wrapDashAroundJoin(self):
        remaining = self.dashLength - self._patternPos
        if remaining <= 0.0:
            return
        # Replay the contour's segments from the start, consuming only as much
        # arc length as the open dash still needs.
        for segment in self._contourSegments:
            if remaining <= 1e-9:
                break
            length = self._segmentLength(segment)
            if length <= 0.0:
                continue
            if length <= remaining:
                piece = segment
                consumed = length
            else:
                t = _tAtArcLength(
                    segment, length, remaining, tolerance=self.tolerance
                )
                piece, _ = _splitSegment(segment, t)
                consumed = remaining
            self._emit(piece, True)
            remaining -= consumed
            self._patternPos = (self._patternPos + consumed) % self.period

    def _endPath(self):
        self._endDash()

    def _segmentLength(self, segment):
        n = len(segment)
        if n == 2:
            return _lineLength(segment[0], segment[1])
        if n == 3:
            return calcQuadraticArcLength(*segment)
        return calcCubicArcLength(*segment, tolerance=self.tolerance)

    def _dashSegment(self, segment):
        length = self._segmentLength(segment)
        if length <= 0.0:
            return

        rest = segment
        remaining = length
        while remaining > 1e-9:
            on = self._patternPos < self.dashLength
            if on:
                run = self.dashLength - self._patternPos
            else:
                run = self.period - self._patternPos

            if run >= remaining:
                piece = rest
                rest = None
                self._patternPos = (self._patternPos + remaining) % self.period
            else:
                rest_length = self._segmentLength(rest)
                t = _tAtArcLength(
                    rest, rest_length, run, tolerance=self.tolerance
                )
                piece, rest = _splitSegment(rest, t)
                self._patternPos = (self._patternPos + run) % self.period

            self._emit(piece, on)
            if rest is None:
                break
            remaining = self._segmentLength(rest)

    def _emit(self, piece, on):
        if not on:
            self._endDash()
            return
        if not self._dashActive:
            self._outPen.moveTo(piece[0])
            self._dashActive = True

        n = len(piece)
        if n == 2:
            self._outPen.lineTo(piece[1])
        elif n == 3:
            self._outPen.qCurveTo(piece[1], piece[2])
        else:
            self._outPen.curveTo(piece[1], piece[2], piece[3])

    def _endDash(self):
        if self._dashActive:
            self._outPen.endPath()
            self._dashActive = False
