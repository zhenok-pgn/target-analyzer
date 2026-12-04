import numpy as np
import pytest

from app.domain.calibration import (
    InvalidGeometryError,
    calculate_homography,
    project_points,
)


def test_rectangular_calibration():

    points = np.array(
        [
            [100, 100],
            [500, 100],
            [500, 500],
            [100, 500],
        ],
        dtype=np.float64,
    )

    result = calculate_homography(
        pixel_points=points,
        width_mm=200,
        height_mm=200,
    )

    expected_matrix = np.array(
        [
            [0.5, 0, -50],
            [0, 0.5, -50],
            [0, 0, 1],
        ]
    )

    np.testing.assert_allclose(
        result.matrix,
        expected_matrix,
        atol=1e-8,
    )

    assert result.mm_per_pixel == pytest.approx(
        0.5
    )

    assert result.calibration_error == pytest.approx(
        0,
        abs=1e-8,
    )


def test_perspective_calibration():

    points = np.array(
        [
            [100, 100],
            [500, 100],
            [400, 500],
            [200, 500],
        ],
        dtype=np.float64,
    )

    result = calculate_homography(
        pixel_points=points,
        width_mm=200,
        height_mm=200,
    )

    projected = project_points(
        result.matrix,
        points,
    )

    expected = np.array(
        [
            [0, 0],
            [200, 0],
            [200, 200],
            [0, 200],
        ],
        dtype=np.float64,
    )

    np.testing.assert_allclose(
        projected,
        expected,
        atol=1e-8,
    )


def test_project_points():

    matrix = np.array(
        [
            [2, 0, 10],
            [0, 2, 20],
            [0, 0, 1],
        ],
        dtype=np.float64,
    )

    points = np.array(
        [
            [0, 0],
            [5, 10],
        ],
        dtype=np.float64,
    )

    result = project_points(
        matrix,
        points,
    )

    np.testing.assert_allclose(
        result,
        [
            [10, 20],
            [20, 40],
        ],
    )


@pytest.mark.parametrize(
    "points",
    [
        [
            [0, 0],
            [100, 0],
            [100, 0],
            [0, 100],
        ],
        [
            [0, 0],
            [100, 0],
            [200, 0],
            [300, 0],
        ],
        [
            [0, 0],
            [100, 100],
            [100, 0],
            [0, 100],
        ],
        [
            [0, 0],
            [0, 100],
            [100, 100],
            [100, 0],
        ],
    ],
)
def test_invalid_quadrilateral(points):

    with pytest.raises(InvalidGeometryError):
        calculate_homography(
            pixel_points=np.asarray(
                points,
                dtype=np.float64,
            ),
            width_mm=200,
            height_mm=200,
        )


def test_invalid_dimensions():

    points = np.array(
        [
            [0, 0],
            [100, 0],
            [100, 100],
            [0, 100],
        ],
        dtype=np.float64,
    )

    with pytest.raises(InvalidGeometryError):
        calculate_homography(
            pixel_points=points,
            width_mm=0,
            height_mm=200,
        )


def test_invalid_projection_denominator():

    matrix = np.array(
        [
            [1, 0, 0],
            [0, 1, 0],
            [1, 0, 1],
        ],
        dtype=np.float64,
    )

    points = np.array(
        [
            [-1, 0],
        ],
        dtype=np.float64,
    )

    with pytest.raises(InvalidGeometryError):
        project_points(
            matrix,
            points,
        )


def test_non_finite_coordinates():

    points = np.array(
        [
            [0, 0],
            [100, 0],
            [100, np.nan],
            [0, 100],
        ],
        dtype=np.float64,
    )

    with pytest.raises(InvalidGeometryError):
        calculate_homography(
            pixel_points=points,
            width_mm=200,
            height_mm=200,
        )