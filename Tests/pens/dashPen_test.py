import math
import unittest

from fontTools.misc.bezierTools import (
    calcCubicArcLength,
    calcQuadraticArcLength,
    splitCubicAtT,
)
from fontTools.pens.dashPen import DashPen, _tAtArcLength
from fontTools.pens.recordingPen import RecordingPen


def _subPaths(value):
    """Group a recorded pen stream into open sub-paths."""
    paths = []
    current = None
    for op, pts in value:
        if op == "moveTo":
            current = [("moveTo", pts)]
        elif op in ("lineTo", "curveTo", "qCurveTo"):
            current.append((op, pts))
        elif op == "endPath":
            paths.append(current)
            current = None
        else:
            raise AssertionError(f"unexpected op {op}")
    assert current is None
    return paths


def _subPathLength(path):
    start = path[0][1][0]
    total = 0.0
    for op, pts in path[1:]:
        if op == "lineTo":
            end = pts[0]
            total += math.hypot(end[0] - start[0], end[1] - start[1])
        elif op == "qCurveTo":
            total += calcQuadraticArcLength(start, pts[0], pts[1])
            end = pts[1]
        else:
            total += calcCubicArcLength(start, pts[0], pts[1], pts[2])
            end = pts[2]
        start = end
    return total


def _drawSquare(pen):
    pen.moveTo((0, 0))
    pen.lineTo((100, 0))
    pen.lineTo((100, 100))
    pen.lineTo((0, 100))
    pen.closePath()


class DashPenTest(unittest.TestCase):
    def test_straightLine(self):
        rec = RecordingPen()
        pen = DashPen(rec, dashLength=30, gapLength=20)
        pen.moveTo((0, 0))
        pen.lineTo((100, 0))
        pen.endPath()

        paths = _subPaths(rec.value)
        self.assertEqual(len(paths), 2)
        self.assertEqual(
            [[op for op, _ in p] for p in paths],
            [["moveTo", "lineTo"], ["moveTo", "lineTo"]],
        )
        self.assertEqual(paths[0][0][1][0], (0, 0))
        self.assertEqual(paths[0][1][1][0], (30.0, 0.0))
        self.assertEqual(paths[1][0][1][0], (50.0, 0.0))
        self.assertEqual(paths[1][1][1][0], (80.0, 0.0))
        for path in paths:
            self.assertAlmostEqual(_subPathLength(path), 30.0)

    def test_phase(self):
        rec = RecordingPen()
        pen = DashPen(rec, dashLength=30, gapLength=20, phase=10)
        pen.moveTo((0, 0))
        pen.lineTo((100, 0))
        pen.endPath()

        lines = [pts[0] for op, pts in rec.value if op == "lineTo"]
        moves = [pts[0] for op, pts in rec.value if op == "moveTo"]
        self.assertEqual(moves, [(0, 0), (40.0, 0.0), (90.0, 0.0)])
        self.assertEqual(lines, [(20.0, 0.0), (70.0, 0.0), (100, 0)])
        # The first and last dash are partial pieces.
        self.assertAlmostEqual(_subPathLength(_subPaths(rec.value)[0]), 20.0)
        self.assertAlmostEqual(_subPathLength(_subPaths(rec.value)[-1]), 10.0)

    def test_negativePhase(self):
        rec_a = RecordingPen()
        DashPen(rec_a, 30, 20, phase=-20)  # equivalent to phase=30 (period 50)
        rec_b = RecordingPen()
        for rec, phase in ((rec_a, -20), (rec_b, 30)):
            pen = DashPen(rec, 30, 20, phase=phase)
            pen.moveTo((0, 0))
            pen.lineTo((100, 0))
            pen.endPath()
        self.assertEqual(rec_a.value, rec_b.value)

    def test_phaseStartsInGap(self):
        rec = RecordingPen()
        pen = DashPen(rec, dashLength=30, gapLength=20, phase=40)
        pen.moveTo((0, 0))
        pen.lineTo((100, 0))
        pen.endPath()
        moves = [pts[0] for op, pts in rec.value if op == "moveTo"]
        self.assertEqual(moves, [(10.0, 0.0), (60.0, 0.0)])

    def test_cubicCurvesStayCurvesAndKeepArcLength(self):
        p0, p1, p2, p3 = (0, 0), (50, 100), (150, 100), (200, 0)
        total = calcCubicArcLength(p0, p1, p2, p3)

        rec = RecordingPen()
        pen = DashPen(rec, dashLength=20, gapLength=10)
        pen.moveTo(p0)
        pen.curveTo(p1, p2, p3)
        pen.endPath()

        paths = _subPaths(rec.value)
        self.assertTrue(all(
            all(op in ("moveTo", "curveTo") for op, _ in p) for p in paths
        ))
        for path in paths[:-1]:
            self.assertAlmostEqual(_subPathLength(path), 20.0, places=6)
        # Nothing extends beyond the original curve.
        self.assertLessEqual(_subPathLength(paths[-1]), 20.0 + 1e-6)
        covered = sum(_subPathLength(p) for p in paths)
        self.assertLess(covered, total)

    def test_quadraticCurvesStayCurvesAndKeepArcLength(self):
        q0, q1, q2 = (0, 0), (100, 200), (200, 0)
        rec = RecordingPen()
        pen = DashPen(rec, dashLength=25, gapLength=15)
        pen.moveTo(q0)
        pen.qCurveTo(q1, q2)
        pen.endPath()

        paths = _subPaths(rec.value)
        self.assertTrue(all(
            all(op in ("moveTo", "qCurveTo") for op, _ in p) for p in paths
        ))
        for path in paths[:-1]:
            self.assertAlmostEqual(_subPathLength(path), 25.0, places=6)

    def test_dashContinuityAcrossSegments(self):
        # dash 60 / gap 30 on a 400-unit square perimeter; several dashes span
        # corners and must be emitted as single multi-segment sub-paths.
        rec = RecordingPen()
        pen = DashPen(rec, dashLength=60, gapLength=30)
        _drawSquare(pen)

        paths = _subPaths(rec.value)
        spanning = [p for p in paths if len(p) > 2]
        self.assertTrue(spanning)
        for path in paths:
            self.assertAlmostEqual(_subPathLength(path), 60.0, places=6)
        # Output sub-paths are always open: dashing never emits closePath.
        self.assertFalse(any(op == "closePath" for op, _ in rec.value))

    def test_closedContourJoinsNaturally(self):
        # Period 90 on a 400 perimeter puts a dash across the s=400 seam;
        # the crossing dash ends at the contour start as one sub-path.
        rec = RecordingPen()
        pen = DashPen(rec, dashLength=60, gapLength=30)
        _drawSquare(pen)

        paths = _subPaths(rec.value)
        seam_dash = paths[-1]
        self.assertEqual(seam_dash[0][1][0], (0.0, 40.0))
        # 40 units up to the join, then 20 more wrapping past it.
        self.assertEqual(seam_dash[-1][1][-1], (20.0, 0.0))
        self.assertAlmostEqual(_subPathLength(seam_dash), 60.0, places=6)

    def test_implicitClosingLine(self):
        rec = RecordingPen()
        pen = DashPen(rec, dashLength=40, gapLength=10)
        pen.moveTo((0, 0))
        pen.lineTo((0, 100))
        pen.closePath()

        paths = _subPaths(rec.value)
        # Two dashes on the way up, two on the implicit closing line down.
        self.assertEqual(len(paths), 4)

    def test_closedCurveWrapsAroundJoin(self):
        # A closed lens made of two cubic Beziers; a dash must be able to
        # wrap across the join while remaining a single curved sub-path.
        rec = RecordingPen()
        pen = DashPen(rec, dashLength=40, gapLength=25)
        pen.moveTo((0, 0))
        pen.curveTo((50, 80), (150, 80), (200, 0))
        pen.curveTo((150, -80), (50, -80), (0, 0))
        pen.closePath()

        self.assertFalse(any(op == "closePath" for op, _ in rec.value))
        paths = _subPaths(rec.value)
        for path in paths[:-1]:
            self.assertAlmostEqual(_subPathLength(path), 40.0, places=5)
        # Every emitted piece is still a curve, never a flattened line.
        self.assertTrue(all(
            all(op in ("moveTo", "curveTo") for op, _ in p) for p in paths
        ))

    def test_patternRestartsPerContour(self):
        rec = RecordingPen()
        pen = DashPen(rec, dashLength=30, gapLength=20)
        pen.moveTo((0, 0))
        pen.lineTo((37, 0))  # leaves pattern mid-gap (position 37 -> gap)
        pen.endPath()
        pen.moveTo((0, 50))
        pen.lineTo((100, 50))  # must restart with a full dash
        pen.endPath()

        paths = _subPaths(rec.value)
        self.assertEqual(paths[1][0][1][0], (0, 50))
        self.assertEqual(paths[1][1][1][0], (30.0, 50.0))

    def test_sourceNotModified(self):
        source = RecordingPen()
        _drawSquare(source)
        before = list(source.value)

        out = RecordingPen()
        source.replay(DashPen(out, dashLength=30, gapLength=20))
        self.assertEqual(source.value, before)
        self.assertNotEqual(out.value, before)

    def test_outputGoesThroughPenMechanism(self):
        # Replaying the dashed output through another pen round-trips.
        rec = RecordingPen()
        pen = DashPen(rec, dashLength=25, gapLength=15)
        pen.moveTo((0, 0))
        pen.curveTo((50, 100), (150, 100), (200, 0))
        pen.endPath()

        replay = RecordingPen()
        rec.replay(replay)
        self.assertEqual(replay.value, rec.value)

    def test_componentsAreDecomposed(self):
        class Glyph:
            def draw(self, pen):
                pen.moveTo((0, 0))
                pen.lineTo((100, 0))
                pen.endPath()

        rec = RecordingPen()
        pen = DashPen(rec, 30, 20, glyphSet={"a": Glyph()})
        pen.addComponent("a", (1, 0, 0, 1, 0, 0))

        paths = _subPaths(rec.value)
        self.assertEqual(len(paths), 2)
        self.assertAlmostEqual(_subPathLength(paths[0]), 30.0)

    def test_invalidParameters(self):
        with self.assertRaises(ValueError):
            DashPen(RecordingPen(), dashLength=0, gapLength=10)
        with self.assertRaises(ValueError):
            DashPen(RecordingPen(), dashLength=10, gapLength=-1)

    def test_tAtArcLength(self):
        cubic = ((0, 0), (50, 100), (150, 100), (200, 0))
        length = calcCubicArcLength(*cubic)
        for fraction in (0.0, 0.25, 0.5, 0.75, 1.0):
            t = _tAtArcLength(cubic, length, fraction * length)
            prefix = calcCubicArcLength(*splitCubicAtT(*cubic, t)[0])
            self.assertAlmostEqual(prefix, fraction * length, places=5)

        line = ((0, 0), (100, 0))
        self.assertEqual(_tAtArcLength(line, 100, 40), 0.4)
        self.assertEqual(_tAtArcLength(line, 100, 0), 0.0)
        self.assertEqual(_tAtArcLength(line, 100, 100), 1.0)


if __name__ == "__main__":
    unittest.main()
