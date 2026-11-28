"""Normalize contour directions for filling with the non-zero winding rule.

The input is a pen recording containing closed contours. Contours may be
nested to any depth and may be recorded in any order: the outermost contours
are made clockwise, their holes counter-clockwise, islands inside holes
clockwise again, and so on. Components and open contours are passed through
unchanged.

The current implementation assumes that the closed contours do not intersect
or touch one another.
"""

from __future__ import annotations

from typing import Iterable

from fontTools.pens.areaPen import AreaPen
from fontTools.pens.basePen import AbstractPen, PenError
from fontTools.pens.pointInsidePen import PointInsidePen
from fontTools.pens.recordingPen import replayRecording

__all__ = [
    "ContourDirectionPen",
    "NormalizeContourDirectionPen",
    "normalizeContourDirections",
    "normalizeContourDirection",
    "normaliseContourDirections",
    "normaliseContourDirection",
]


RecordedOperation = tuple


def _split_recording(recording: Iterable[RecordedOperation]):
    """Split a segment-pen recording into contour chunks and other commands."""
    chunks = []
    contour = None

    for operation in recording:
        operator = operation[0]
        if contour is None:
            if operator in ("moveTo", "qCurveTo"):
                contour = [operation]
            else:
                chunks.append(("other", [operation]))
        else:
            contour.append(operation)
            if operator in ("closePath", "endPath"):
                chunks.append(("contour", contour))
                contour = None

    if contour is not None:
        chunks.append(("contour", contour))

    return chunks


def _contour_area(contour):
    pen = AreaPen()
    replayRecording(contour, pen)
    return pen.value


def _representative_point(contour):
    """Return a point that lies on the contour.

    We cannot use an arbitrary off-curve control point: it may be outside the
    filled area even when the curve itself is inside another contour.
    """
    for operator, operands in contour:
        if operator == "moveTo":
            return operands[0]
        if operator == "lineTo":
            return operands[0]
        if operator == "curveTo":
            return operands[-1]
        if operator == "qCurveTo":
            if operands[-1] is not None:
                return operands[-1]
            # An all-off-curve TrueType contour has an implied on-curve point
            # halfway between its last and first control points.
            first = operands[0]
            last = operands[-2]
            return ((first[0] + last[0]) / 2, (first[1] + last[1]) / 2)

    raise PenError("contour has no drawing operations")


def _contains(outer_contour, point):
    pen = PointInsidePen(None, point)
    replayRecording(outer_contour, pen)
    return pen.getResult()


def _reverse_contour(contour):
    # Imported lazily to avoid a circular import with reverseContourPen, which
    # re-exports the classes and function defined here.
    from fontTools.pens.reverseContourPen import reversedContour

    # reversedContour modifies its argument, so only give it a copy.
    return list(reversedContour(list(contour)))


def _normalize_recording(recording, clockwise):
    chunks = _split_recording(recording)

    closed_contours = []
    closed_chunk_indices = []
    for index, (kind, operations) in enumerate(chunks):
        if kind == "contour" and operations[-1][0] == "closePath":
            closed_contours.append(operations)
            closed_chunk_indices.append(index)

    if not closed_contours:
        return [operation for _, operations in chunks for operation in operations]

    points = [_representative_point(contour) for contour in closed_contours]
    areas = [_contour_area(contour) for contour in closed_contours]

    nesting_depths = []
    for index, point in enumerate(points):
        depth = sum(
            _contains(other, point)
            for other_index, other in enumerate(closed_contours)
            if other_index != index
        )
        nesting_depths.append(depth)

    normalized_contours = {}
    for index, chunk_index in enumerate(closed_chunk_indices):
        contour = closed_contours[index]
        area = areas[index]
        if area:
            outer_clockwise = clockwise
            want_clockwise = (
                outer_clockwise
                if nesting_depths[index] % 2 == 0
                else not outer_clockwise
            )
            is_clockwise = area < 0
            if is_clockwise != want_clockwise:
                contour = _reverse_contour(contour)
        normalized_contours[chunk_index] = contour

    result = []
    for index, (_, operations) in enumerate(chunks):
        result.extend(normalized_contours.get(index, operations))
    return result


def normalizeContourDirections(
    recording: Iterable[RecordedOperation],
    outPen=None,
    clockwise: bool = True,
):
    """Return a new recording whose nested contours alternate direction.

    The outermost contours are clockwise when ``clockwise`` is true (the
    default), and counter-clockwise otherwise. Holes use the opposite
    direction, islands inside holes use the same direction as the outermost
    contours, and so on. This makes non-zero winding fill preserve holes.

    The original recording is never modified. If ``outPen`` is provided, the
    normalized recording is also replayed to that pen.
    """
    if hasattr(recording, "value"):
        recording = recording.value
    result = _normalize_recording(recording, clockwise)
    if outPen is not None:
        replayRecording(result, outPen)
    return result


class ContourDirectionPen(AbstractPen):
    """A buffered pen that normalizes contour direction when replayed.

    Draw a complete outline into this pen, then use :attr:`value` to retrieve
    the normalized recording or :meth:`replay` to draw it into another pen::

        pen = ContourDirectionPen()
        glyph.draw(pen)
        recording = RecordingPen()
        pen.replay(recording)

    An output pen can also be supplied to the constructor; call
    :meth:`flush` after drawing to replay the normalized recording into it.
    """

    def __init__(self, outPen=None, clockwise: bool = True):
        self._outPen = outPen
        self._recording = []
        self.clockwise = clockwise

    @property
    def value(self):
        """The normalized recording; the input recording is left untouched."""
        return normalizeContourDirections(self._recording, clockwise=self.clockwise)

    def moveTo(self, pt):
        self._recording.append(("moveTo", (pt,)))

    def lineTo(self, pt):
        self._recording.append(("lineTo", (pt,)))

    def curveTo(self, *points):
        self._recording.append(("curveTo", points))

    def qCurveTo(self, *points):
        self._recording.append(("qCurveTo", points))

    def closePath(self):
        self._recording.append(("closePath", ()))

    def endPath(self):
        self._recording.append(("endPath", ()))

    def addComponent(self, glyphName, transformation, **kwargs):
        entry = ("addComponent", (glyphName, transformation))
        if kwargs:
            entry += (kwargs,)
        self._recording.append(entry)

    def addVarComponent(
        self, glyphName, transformation, location, *, resetUnspecifiedAxes=False
    ):
        kwargs = {"resetUnspecifiedAxes": True} if resetUnspecifiedAxes else {}
        self._recording.append(
            ("addVarComponent", (glyphName, transformation, location), kwargs)
        )

    def replay(self, pen):
        replayRecording(self.value, pen)

    draw = replay

    def flush(self, outPen=None):
        pen = self._outPen if outPen is None else outPen
        if pen is None:
            raise PenError("flush() requires an output pen")
        self.replay(pen)

    close = flush

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if exc_type is None:
            self.flush()


# American spelling is the primary API; provide the common British variant too.
NormalizeContourDirectionPen = ContourDirectionPen
normalizeContourDirection = normalizeContourDirections
normaliseContourDirections = normalizeContourDirections
normaliseContourDirection = normalizeContourDirections
