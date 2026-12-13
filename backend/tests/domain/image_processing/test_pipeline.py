import cv2
import numpy as np
import pytest

from app.domain.image_processing import (
    AlignmentError,
    AnalysisParams,
    ImageAnalysisError,
    ScaleError,
    SheetSpec,
    analyze_target_image,
)


PX_PER_MM = 5.0
SHEET = SheetSpec(
    width_mm=200.0,
    height_mm=140.0,
    aim_x_mm=100.0,
    aim_y_mm=70.0,
)

MARGIN = 50


def make_reference() -> np.ndarray:
    """Чистая мишень: лист 200×140 мм с рамкой, кольцами и разметкой."""

    width = int(SHEET.width_mm * PX_PER_MM) + 2 * MARGIN
    height = int(SHEET.height_mm * PX_PER_MM) + 2 * MARGIN

    image = np.full((height, width, 3), 120, np.uint8)

    left, top = MARGIN, MARGIN
    right = left + int(SHEET.width_mm * PX_PER_MM)
    bottom = top + int(SHEET.height_mm * PX_PER_MM)

    cv2.rectangle(image, (left, top), (right, bottom), (235, 235, 235), -1)
    cv2.rectangle(image, (left, top), (right, bottom), (20, 20, 20), 10)

    cx = left + int(SHEET.aim_x_mm * PX_PER_MM)
    cy = top + int(SHEET.aim_y_mm * PX_PER_MM)

    for radius_mm in (15, 30, 45, 60):
        cv2.circle(
            image,
            (cx, cy),
            int(radius_mm * PX_PER_MM),
            (60, 60, 60),
            3,
        )

    cv2.line(image, (cx - 400, cy), (cx + 400, cy), (90, 90, 90), 2)
    cv2.line(image, (cx, cy - 280), (cx, cy + 280), (90, 90, 90), 2)

    # Детали для ORB.
    rng = np.random.default_rng(1)

    for _ in range(40):
        x = int(rng.integers(left + 30, right - 60))
        y = int(rng.integers(top + 30, bottom - 60))
        w = int(rng.integers(8, 25))
        h = int(rng.integers(8, 25))
        shade = int(rng.integers(40, 200))
        cv2.rectangle(image, (x, y), (x + w, y + h), (shade,) * 3, -1)

    return image


def aim_px() -> tuple[int, int]:
    return (
        MARGIN + int(SHEET.aim_x_mm * PX_PER_MM),
        MARGIN + int(SHEET.aim_y_mm * PX_PER_MM),
    )


def shoot(image: np.ndarray, holes_mm: list[tuple[float, float]]):
    out = image.copy()
    cx, cy = aim_px()

    for x_mm, y_mm in holes_mm:
        center = (
            int(round(cx + x_mm * PX_PER_MM)),
            int(round(cy + y_mm * PX_PER_MM)),
        )
        cv2.circle(out, center, int(4.5 * PX_PER_MM), (25, 25, 25), -1)

    return out


def distort(image: np.ndarray, noise: float = 3.0) -> np.ndarray:
    """Другой ракурс, размер и освещение."""

    height, width = image.shape[:2]

    source = np.float32(
        [[0, 0], [width, 0], [width, height], [0, height]]
    )

    target = np.float32(
        [[25, 12], [width - 18, 30], [width - 30, height - 15], [10, height - 28]]
    )

    matrix = cv2.getPerspectiveTransform(source, target)

    warped = cv2.warpPerspective(
        image,
        matrix,
        (width, height),
        borderValue=(120, 120, 120),
    )

    warped = cv2.convertScaleAbs(warped, alpha=0.92, beta=6)

    rng = np.random.default_rng(7)
    grain = rng.normal(0, noise, warped.shape)

    return np.clip(warped + grain, 0, 255).astype(np.uint8)


HOLES = [(-20.0, -12.0), (15.0, 22.0), (31.0, -25.0), (-8.0, 40.0)]


def match(shots, expected, tolerance_mm):
    """Каждое ожидаемое попадание найдено, лишних нет."""

    assert len(shots) == len(expected)

    for ex, ey in expected:
        nearest = min(
            np.hypot(s.x_mm - ex, s.y_mm - ey) for s in shots
        )
        assert nearest <= tolerance_mm


def test_finds_holes_on_distorted_photo():
    reference = make_reference()
    current = distort(shoot(reference, HOLES))

    result = analyze_target_image(
        reference, current, AnalysisParams(), SHEET
    )

    match(result.shots, HOLES, tolerance_mm=1.5)

    assert result.scale_source == "sheet"
    assert result.alignment_method.startswith("border")
    assert result.mm_per_pixel == pytest.approx(1 / PX_PER_MM, rel=0.05)

    assert result.metrics is not None
    assert result.metrics.shot_count == len(HOLES)

    expected_mean_x = np.mean([h[0] for h in HOLES])
    expected_mean_y = np.mean([h[1] for h in HOLES])

    assert result.metrics.mean_x_mm == pytest.approx(expected_mean_x, abs=1.0)
    assert result.metrics.mean_y_mm == pytest.approx(expected_mean_y, abs=1.0)

    assert result.overlay.shape == (result.height, result.width, 3)
    assert result.mask.shape == (result.height, result.width)


def test_coordinates_are_relative_to_aim_point():
    reference = make_reference()
    current = shoot(reference, [(30.0, 20.0)])

    result = analyze_target_image(
        reference, current, AnalysisParams(), SHEET
    )

    assert len(result.shots) == 1
    assert result.shots[0].x_mm == pytest.approx(30.0, abs=1.0)
    assert result.shots[0].y_mm == pytest.approx(20.0, abs=1.0)


def test_clean_target_has_no_shots():
    reference = make_reference()

    result = analyze_target_image(
        reference, distort(reference), AnalysisParams(), SHEET
    )

    assert result.shots == []
    assert result.metrics is None
    assert result.notes


def test_explicit_scale_without_sheet():
    reference = make_reference()
    current = distort(shoot(reference, HOLES))

    result = analyze_target_image(
        reference,
        current,
        AnalysisParams(mm_per_pixel=1 / PX_PER_MM),
        sheet=None,
    )

    assert result.scale_source == "request"

    # Начало координат — центр рамки листа, он совпадает с прицелом.
    match(result.shots, HOLES, tolerance_mm=1.5)


def test_large_images_are_downscaled_but_scale_is_preserved():
    reference = make_reference()
    current = distort(shoot(reference, HOLES))

    scale = 2.0
    big_reference = cv2.resize(reference, None, fx=scale, fy=scale)
    big_current = cv2.resize(current, None, fx=scale, fy=scale)

    result = analyze_target_image(
        big_reference,
        big_current,
        AnalysisParams(mm_per_pixel=1 / (PX_PER_MM * scale)),
        sheet=None,
    )

    assert max(result.width, result.height) <= 1600
    match(result.shots, HOLES, tolerance_mm=2.0)


def test_scale_required_when_sheet_border_missing():
    flat = np.full((400, 600, 3), 128, np.uint8)

    with pytest.raises(ScaleError):
        analyze_target_image(flat, flat, AnalysisParams(), SHEET)


def test_unrelated_images_raise_alignment_error():
    reference = make_reference()
    unrelated = np.full(reference.shape, 128, np.uint8)

    with pytest.raises(AlignmentError):
        analyze_target_image(
            reference, unrelated, AnalysisParams(), SHEET
        )


def test_rejects_grayscale_input():
    gray = np.zeros((100, 100), np.uint8)

    with pytest.raises(ImageAnalysisError):
        analyze_target_image(gray, gray, AnalysisParams(), SHEET)
