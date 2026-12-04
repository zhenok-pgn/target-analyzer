from dataclasses import dataclass

import numpy as np


class InvalidGeometryError(ValueError):
    """Некорректная геометрия калибровки."""


@dataclass(frozen=True, slots=True)
class HomographyResult:
    matrix: np.ndarray
    mm_per_pixel: float
    calibration_error: float


def sheet_corners(
    width_mm: float,
    height_mm: float,
) -> np.ndarray:
    """Возвращает углы листа в миллиметрах."""

    if not (
        np.isfinite(width_mm)
        and np.isfinite(height_mm)
        and width_mm > 0
        and height_mm > 0
    ):
        raise InvalidGeometryError(
            "Invalid sheet dimensions"
        )

    return np.array(
        [
            [0.0, 0.0],
            [width_mm, 0.0],
            [width_mm, height_mm],
            [0.0, height_mm],
        ],
        dtype=np.float64,
    )


def _normalize_points(
    points: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Центрирует и масштабирует координаты."""

    center = points.mean(axis=0)

    shifted = points - center

    scale = np.linalg.norm(
        shifted,
        axis=1,
    ).max()

    if not np.isfinite(scale) or scale <= 0:
        raise InvalidGeometryError(
            "Cannot normalize points"
        )

    transform = np.array(
        [
            [1 / scale, 0, -center[0] / scale],
            [0, 1 / scale, -center[1] / scale],
            [0, 0, 1],
        ],
        dtype=np.float64,
    )

    return shifted / scale, transform


def _validate_quadrilateral(
    points: np.ndarray,
) -> None:
    """
    Проверяет выпуклость четырёхугольника
    и последовательность обхода углов.
    """

    if points.shape != (4, 2):
        raise InvalidGeometryError(
            "Exactly four points are required"
        )

    if not np.isfinite(points).all():
        raise InvalidGeometryError(
            "Coordinates must be finite"
        )

    normalized, _ = _normalize_points(
        points
    )

    edges = (
        np.roll(normalized, -1, axis=0)
        - normalized
    )

    next_edges = np.roll(
        edges,
        -1,
        axis=0,
    )

    cross_products = (
        edges[:, 0] * next_edges[:, 1]
        - edges[:, 1] * next_edges[:, 0]
    )

    if np.any(cross_products <= 1e-8):
        raise InvalidGeometryError(
            "Points must form a convex "
            "clockwise quadrilateral"
        )


def project_points(
    matrix: np.ndarray,
    points: np.ndarray,
) -> np.ndarray:
    """Применяет гомографию к массиву точек."""

    matrix = np.asarray(
        matrix,
        dtype=np.float64,
    )

    points = np.asarray(
        points,
        dtype=np.float64,
    )

    if matrix.shape != (3, 3):
        raise InvalidGeometryError(
            "Homography must be a 3x3 matrix"
        )

    if points.ndim != 2 or points.shape[1] != 2:
        raise InvalidGeometryError(
            "Points must have shape (N, 2)"
        )

    if not (
        np.isfinite(matrix).all()
        and np.isfinite(points).all()
    ):
        raise InvalidGeometryError(
            "Input values must be finite"
        )

    homogeneous = np.column_stack(
        (
            points,
            np.ones(len(points)),
        )
    )

    transformed = homogeneous @ matrix.T

    denominator = transformed[:, 2]

    denominator_scale = (
        np.abs(homogeneous)
        @ np.abs(matrix[2])
    )

    if np.any(
        np.abs(denominator)
        <= 1e-12 * denominator_scale
    ):
        raise InvalidGeometryError(
            "Invalid homogeneous denominator"
        )

    result = (
        transformed[:, :2]
        / denominator[:, None]
    )

    if not np.isfinite(result).all():
        raise InvalidGeometryError(
            "Invalid projected coordinates"
        )

    return result


def reprojection_error(
    matrix: np.ndarray,
    source: np.ndarray,
    destination: np.ndarray,
) -> float:
    """
    Среднеквадратическая остаточная ошибка
    преобразования контрольных точек.
    """

    projected = project_points(
        matrix,
        source,
    )

    residuals = projected - destination

    return float(
        np.sqrt(
            np.mean(
                np.sum(
                    residuals ** 2,
                    axis=1,
                )
            )
        )
    )


def _solve_homography(
    source: np.ndarray,
    destination: np.ndarray,
) -> np.ndarray:
    """Вычисляет матрицу гомографии."""

    source_normalized, source_transform = (
        _normalize_points(source)
    )

    destination_normalized, destination_transform = (
        _normalize_points(destination)
    )

    equations = []
    values = []

    for (u, v), (x, y) in zip(
        source_normalized,
        destination_normalized,
    ):
        equations.append(
            [
                u, v, 1,
                0, 0, 0,
                -x * u, -x * v,
            ]
        )

        equations.append(
            [
                0, 0, 0,
                u, v, 1,
                -y * u, -y * v,
            ]
        )

        values.extend([x, y])

    a = np.asarray(
        equations,
        dtype=np.float64,
    )

    b = np.asarray(
        values,
        dtype=np.float64,
    )

    try:
        condition = np.linalg.cond(a)

        if (
            not np.isfinite(condition)
            or condition > 1e9
        ):
            raise InvalidGeometryError(
                "Ill-conditioned homography"
            )

        solution = np.linalg.solve(
            a,
            b,
        )

        normalized_matrix = np.append(
            solution,
            1.0,
        ).reshape(3, 3)

        matrix = (
            np.linalg.inv(
                destination_transform
            )
            @ normalized_matrix
            @ source_transform
        )

    except np.linalg.LinAlgError as exc:
        raise InvalidGeometryError(
            "Cannot calculate homography"
        ) from exc

    maximum = np.max(np.abs(matrix))

    if not np.isfinite(maximum) or maximum == 0:
        raise InvalidGeometryError(
            "Invalid homography matrix"
        )

    # Обычно нормируем h33 до единицы.
    # При слишком малом h33 используем
    # альтернативную нормировку.
    if abs(matrix[2, 2]) >= maximum / 100000:
        matrix = matrix / matrix[2, 2]

    else:
        matrix = matrix / maximum * 1000

    return matrix


def validate_projection(
    matrix: np.ndarray,
    source: np.ndarray,
) -> None:
    """
    Проверяет отсутствие линии разрыва
    проективного преобразования внутри листа.
    """

    homogeneous = np.column_stack(
        (
            source,
            np.ones(len(source)),
        )
    )

    denominators = (
        homogeneous @ matrix[2]
    )

    if not (
        np.all(denominators > 0)
        or np.all(denominators < 0)
    ):
        raise InvalidGeometryError(
            "Projective singularity inside target"
        )

    project_points(
        matrix,
        source,
    )


def calculate_homography(
    pixel_points: np.ndarray,
    width_mm: float,
    height_mm: float,
) -> HomographyResult:
    """Выполняет калибровку плоского листа."""

    source = np.asarray(
        pixel_points,
        dtype=np.float64,
    )

    _validate_quadrilateral(source)

    destination = sheet_corners(
        width_mm,
        height_mm,
    )

    matrix = _solve_homography(
        source,
        destination,
    )

    validate_projection(
        matrix,
        source,
    )

    pixel_edges = (
        np.roll(source, -1, axis=0)
        - source
    )

    pixel_perimeter = float(
        np.linalg.norm(
            pixel_edges,
            axis=1,
        ).sum()
    )

    physical_perimeter = (
        2 * (width_mm + height_mm)
    )

    mm_per_pixel = (
        physical_perimeter / pixel_perimeter
    )

    error = reprojection_error(
        matrix,
        source,
        destination,
    )

    return HomographyResult(
        matrix=matrix,
        mm_per_pixel=mm_per_pixel,
        calibration_error=error,
    )