from dataclasses import dataclass

import cv2
import numpy as np
from scipy import ndimage


class ImageComparisonError(ValueError):
    """Ошибка сравнения изображений."""


@dataclass(frozen=True, slots=True)
class ComparisonResult:
    width: int
    height: int

    region_count: int
    changed_pixels: int
    changed_percent: float

    mae: float
    rmse: float

    visualization: np.ndarray
    mask: np.ndarray


def compare_images(
    reference: np.ndarray,
    current: np.ndarray,
    threshold: int,
    min_area: int,
) -> ComparisonResult:
    """
    Выполняет попиксельное сравнение
    пространственно совмещённых изображений.
    """

    if reference.shape != current.shape:
        raise ImageComparisonError(
            "Размеры изображений должны совпадать."
        )

    if reference.ndim != 3 or reference.shape[2] != 3:
        raise ImageComparisonError(
            "Ожидаются цветные изображения."
        )

    if not 1 <= threshold <= 255:
        raise ImageComparisonError(
            "Некорректный порог различия."
        )

    if min_area < 1:
        raise ImageComparisonError(
            "Минимальная площадь должна быть положительной."
        )

    height, width = current.shape[:2]

    # Абсолютная разность изображений.

    difference = cv2.absdiff(
        reference,
        current,
    )

    # Метрики различия изображений.

    mae = float(
        np.mean(difference)
    )

    diff_float = difference.astype(
        np.float32
    )

    rmse = float(
        np.sqrt(
            np.mean(
                np.square(diff_float),
                dtype=np.float64,
            )
        )
    )

    # Бинаризация изображения разности.

    binary = np.max(
        difference,
        axis=2,
    ) >= threshold

    # Выделение связных областей.

    labels, count = ndimage.label(
        binary,
        structure=np.ones(
            (3, 3),
            dtype=np.uint8,
        ),
    )

    areas = np.bincount(
        labels.ravel(),
        minlength=count + 1,
    )

    accepted = areas >= min_area

    # Исключаем фон.

    accepted[0] = False

    filtered = accepted[labels]

    region_count = int(
        np.count_nonzero(accepted)
    )

    changed_pixels = int(
        np.count_nonzero(filtered)
    )

    changed_percent = (
        changed_pixels
        / (width * height)
        * 100
    )

    # Формирование бинарной маски.

    mask = filtered.astype(
        np.uint8
    ) * 255

    # Визуализация различий.

    overlay = current.copy()

    overlay[filtered] = (0, 100, 255)

    visualization = cv2.addWeighted(
        current,
        0.35,
        overlay,
        0.65,
        0,
    )

    return ComparisonResult(
        width=width,
        height=height,

        region_count=region_count,
        changed_pixels=changed_pixels,
        changed_percent=changed_percent,

        mae=mae,
        rmse=rmse,

        visualization=visualization,
        mask=mask,
    )