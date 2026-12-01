import pytest

from app.domain.analytics import ShotPoint, compute_metrics


def test_shot_count():
    points = [
        ShotPoint(1.0, 2.0),
        ShotPoint(3.0, 4.0),
        ShotPoint(5.0, 6.0),
    ]

    metrics = compute_metrics(points)

    assert metrics.shot_count == 3


def test_mean_point():
    points = [
        ShotPoint(0.0, 0.0),
        ShotPoint(10.0, 0.0),
        ShotPoint(0.0, 10.0),
    ]

    metrics = compute_metrics(points)

    assert metrics.mean_x_mm == pytest.approx(10 / 3)
    assert metrics.mean_y_mm == pytest.approx(10 / 3)


def test_standard_deviation():
    points = [
        ShotPoint(0.0, 0.0),
        ShotPoint(2.0, 4.0),
        ShotPoint(4.0, 8.0),
    ]

    metrics = compute_metrics(points)

    assert metrics.std_x_mm == pytest.approx(2.0)
    assert metrics.std_y_mm == pytest.approx(4.0)


def test_displacement_and_azimuth():
    points = [
        ShotPoint(3.0, 4.0),
    ]

    metrics = compute_metrics(points)

    assert metrics.displacement_mm == pytest.approx(5.0)
    assert metrics.azimuth_deg == pytest.approx(53.130102)


def test_negative_azimuth():
    points = [
        ShotPoint(-1.0, -1.0),
    ]

    metrics = compute_metrics(points)

    assert metrics.azimuth_deg == pytest.approx(-135.0)


def test_mean_radius():
    points = [
        ShotPoint(0.0, 0.0),
        ShotPoint(3.0, 4.0),
        ShotPoint(6.0, 8.0),
    ]

    metrics = compute_metrics(points)

    assert metrics.mean_radius_mm == pytest.approx(5.0)


def test_r50():
    points = [
        ShotPoint(1.0, 0.0),
        ShotPoint(3.0, 0.0),
        ShotPoint(5.0, 0.0),
        ShotPoint(7.0, 0.0),
    ]

    metrics = compute_metrics(points)

    assert metrics.r50_mm == pytest.approx(4.0)


def test_extreme_spread():
    points = [
        ShotPoint(0.0, 0.0),
        ShotPoint(4.0, 0.0),
        ShotPoint(0.0, 3.0),
    ]

    metrics = compute_metrics(points)

    assert metrics.extreme_spread_mm == pytest.approx(5.0)


def test_covariance():
    points = [
        ShotPoint(0.0, 0.0),
        ShotPoint(2.0, 4.0),
        ShotPoint(4.0, 8.0),
    ]

    metrics = compute_metrics(points)

    assert metrics.covariance == pytest.approx(
        (4.0, 16.0, 8.0)
    )


def test_single_shot():
    metrics = compute_metrics([
        ShotPoint(3.0, 4.0),
    ])

    assert metrics.shot_count == 1

    assert metrics.mean_x_mm == 3.0
    assert metrics.mean_y_mm == 4.0

    assert metrics.std_x_mm == 0.0
    assert metrics.std_y_mm == 0.0

    assert metrics.extreme_spread_mm == 0.0
    assert metrics.mean_radius_mm == 5.0
    assert metrics.r50_mm == 5.0
    assert metrics.displacement_mm == 5.0

    assert metrics.covariance == (0.0, 0.0, 0.0)


def test_empty_points():
    with pytest.raises(
        ValueError,
        match="At least one point required",
    ):
        compute_metrics([])


@pytest.mark.parametrize(
    "value",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
    ],
)
def test_invalid_coordinates(value):
    with pytest.raises(
        ValueError,
        match="Shot coordinates must be finite",
    ):
        compute_metrics([
            ShotPoint(value, 0.0),
        ])


def test_identical_points():
    points = [
        ShotPoint(3.0, 4.0),
        ShotPoint(3.0, 4.0),
    ]

    metrics = compute_metrics(points)

    assert metrics.extreme_spread_mm == 0.0
    assert metrics.std_x_mm == 0.0
    assert metrics.std_y_mm == 0.0
    assert metrics.covariance == (0.0, 0.0, 0.0)