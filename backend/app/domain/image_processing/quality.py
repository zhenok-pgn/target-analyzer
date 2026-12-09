import numpy as np

from app.domain.sources.frame import Frame


def mean_brightness_bgr(image: np.ndarray) -> float:
    """Средняя яркость BGR-изображения uint8 по шкале от 0 до 255."""
    blue, green, red = image.mean(axis=(0, 1))
    brightness = 0.114 * blue + 0.587 * green + 0.299 * red
    return round(float(brightness), 1)


def mean_brightness(frame: Frame) -> float:
    """Средняя яркость кадра, полученного от браузера."""
    return mean_brightness_bgr(frame.image)