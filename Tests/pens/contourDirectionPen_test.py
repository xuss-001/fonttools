from collections import Counter

import pytest

from fontTools.pens.areaPen import AreaPen
from fontTools.pens.contourDirectionPen import (
    ContourDirectionPen,
    normalizeContourDirections,
)
from fontTools.pens.pointInsidePen import PointInsidePen
from fontTools.pens.recordingPen import RecordingPen, replayRecording


def _rect(x0, y0, x1, y1, clockwise=False):
    points = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if clockwise:
        points.reverse()
    recording = [("moveTo", (points[0],))]
    recording.extend(("lineTo", (point,)) for point in points[1:])
    recording.append(("closePath", ()))
    return recording


def _areas(recording):
    areas = []
    contour = None
    for operation in recording:
        if contour is None:
            if operation[0] in ("moveTo", "qCurveTo"):
                contour = [operation]
            continue
        contour.append(operation)
        if operation[0] in ("closePath", "endPath"):
            if operation[0] == "closePath":
                pen = AreaPen()
                replayRecording(contour, pen)
                areas.append(pen.value)
            contour = None
    return areas


def _is_inside(recording, point):
    pen = PointInsidePen(None, point)
    replayRecording(recording, pen)
    return pen.getResult()


def _coordinates(recording):
    coordinates = Counter()
    for _, operands in recording:
        for operand in operands:
            if isinstance(operand, tuple) and len(operand) == 2:
                coordinates[operand] += 1
    return coordinates


def test_nested_contours_alternate_direction_and_preserve_holes():
    outer = _rect(0, 0, 100, 100)
    hole = _rect(20, 20, 80, 80)
    island = _rect(40, 40, 60, 60, clockwise=True)
    other_outer = _rect(150, 0, 250, 100, clockwise=True)
    other_hole = _rect(170, 20, 230, 80)

    # Deliberately shuffle contour order and mix their original directions.
    recording = hole + other_outer + island + outer + other_hole

    assert _is_inside(recording, (30, 30))

    normalized = normalizeContourDirections(recording)

    # The output keeps the input order. Even nesting depths are clockwise and
    # odd nesting depths are counter-clockwise.
    assert _areas(normalized) == pytest.approx([3600, -10000, -400, -10000, 3600])

    assert _is_inside(normalized, (10, 10))
    assert not _is_inside(normalized, (30, 30))
    assert _is_inside(normalized, (50, 50))
    assert not _is_inside(normalized, (120, 50))
    assert _is_inside(normalized, (160, 10))
    assert not _is_inside(normalized, (200, 50))


def test_does_not_modify_input_recording():
    recording = _rect(0, 0, 100, 100) + _rect(20, 20, 80, 80)

    normalized = normalizeContourDirections(recording)

    assert recording == _rect(0, 0, 100, 100) + _rect(20, 20, 80, 80)
    assert normalized != recording


def test_preserves_line_and_bezier_segments():
    outer = [
        ("moveTo", ((0, 0),)),
        ("lineTo", ((100, 0),)),
        ("curveTo", ((120, 40), (120, 60), (100, 100))),
        ("lineTo", ((0, 100),)),
        ("closePath", ()),
    ]
    hole = [
        ("moveTo", ((30, 30),)),
        ("curveTo", ((70, 20), (70, 80), (30, 70))),
        ("lineTo", ((30, 30),)),
        ("closePath", ()),
    ]
    recording = hole + outer

    normalized = normalizeContourDirections(recording)

    assert Counter(operation for operation, _ in normalized) == Counter(
        operation for operation, _ in recording
    )
    assert _coordinates(normalized) == _coordinates(recording)
    assert _is_inside(normalized, (10, 50))
    assert not _is_inside(normalized, (50, 50))


def test_all_off_curve_quadratic_contours():
    outer = [
        ("qCurveTo", ((0, 0), (100, 0), (100, 100), (0, 100), None)),
        ("closePath", ()),
    ]
    hole = [
        ("qCurveTo", ((30, 30), (70, 30), (70, 70), (30, 70), None)),
        ("closePath", ()),
    ]

    normalized = normalizeContourDirections(hole + outer)

    assert _is_inside(normalized, (20, 50))
    assert not _is_inside(normalized, (50, 50))
    assert _is_inside(normalized, (50, 10))


def test_components_and_open_contours_are_passed_through():
    component = ("addComponent", ("base", (1, 0, 0, 1, 10, 20)))
    open_contour = [
        ("moveTo", ((0, 0),)),
        ("lineTo", ((10, 10),)),
        ("endPath", ()),
    ]
    recording = _rect(0, 0, 100, 100) + [component] + open_contour
    recording += _rect(20, 20, 80, 80)

    normalized = normalizeContourDirections(recording)

    assert component in normalized
    component_index = normalized.index(component)
    assert (
        normalized[
            component_index + 1 : component_index + 1 + len(open_contour)
        ]
        == open_contour
    )
    assert _areas(normalized) == pytest.approx([-10000, 3600])


def test_contour_direction_pen_records_normalized_outline():
    pen = ContourDirectionPen()
    for operation, operands in _rect(0, 0, 100, 100) + _rect(20, 20, 80, 80):
        getattr(pen, operation)(*operands)

    output = RecordingPen()
    pen.replay(output)

    assert _areas(output.value) == pytest.approx([-10000, 3600])
    assert not _is_inside(output.value, (50, 50))

    replay = RecordingPen()
    pen.flush(replay)
    assert replay.value == output.value


def test_contour_direction_pen_context_manager():
    output = RecordingPen()
    with ContourDirectionPen(output) as pen:
        for operation, operands in _rect(0, 0, 100, 100) + _rect(
            20, 20, 80, 80
        ):
            getattr(pen, operation)(*operands)

    assert _areas(output.value) == pytest.approx([-10000, 3600])


def test_outer_direction_can_be_counter_clockwise():
    recording = _rect(0, 0, 100, 100, clockwise=True) + _rect(
        20, 20, 80, 80, clockwise=True
    )

    normalized = normalizeContourDirections(recording, clockwise=False)

    assert _areas(normalized) == pytest.approx([10000, -3600])
    assert not _is_inside(normalized, (50, 50))


def test_empty_recording():
    assert normalizeContourDirections([]) == []
