from app.domain.sources.frame import Frame


def mean_brightness(frame: Frame) -> float:
    """Средняя яркость декодированного BGR-кадра по шкале от 0 до 255."""
    blue, green, red = frame.image.mean(axis=(0, 1))
    brightness = 0.114 * blue + 0.587 * green + 0.299 * red
    return round(float(brightness), 1)