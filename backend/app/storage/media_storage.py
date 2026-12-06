from pathlib import Path
from uuid import UUID

from app.config import settings


class InvalidStoragePathError(ValueError):
    """Недопустимый путь к медиаматериалу."""


def get_media_root() -> Path:
    return settings.media_root.resolve()


def build_storage_path(
    session_id: UUID,
    asset_id: UUID,
    extension: str,
) -> str:
    """Формирует относительный путь к файлу."""

    if extension not in (
        ".jpg",
        ".png",
    ):
        raise InvalidStoragePathError(
            "Unsupported file extension"
        )

    return (
        f"{session_id}/"
        f"{asset_id}{extension}"
    )


def resolve_storage_path(
    root: Path,
    storage_path: str,
) -> Path:
    """
    Получает абсолютный путь и проверяет,
    что он находится внутри хранилища.
    """

    root = root.resolve()

    relative_path = Path(storage_path)

    if relative_path.is_absolute():
        raise InvalidStoragePathError(
            "Absolute storage paths are forbidden"
        )

    path = (
        root / relative_path
    ).resolve()

    if (
        path == root
        or not path.is_relative_to(root)
    ):
        raise InvalidStoragePathError(
            "Path escapes media storage"
        )

    return path


def write_media_file(
    root: Path,
    storage_path: str,
    data: bytes,
) -> Path:
    """Записывает новый файл без перезаписи существующего."""

    path = resolve_storage_path(
        root=root,
        storage_path=storage_path,
    )

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    created = False

    try:
        with path.open("xb") as file:
            created = True

            file.write(data)

    except Exception:
        if created:
            path.unlink(missing_ok=True)

        raise

    return path


def remove_media_file(
    root: Path,
    storage_path: str,
) -> None:
    """Удаляет файл при компенсации неудачной записи."""

    path = resolve_storage_path(
        root=root,
        storage_path=storage_path,
    )

    path.unlink(missing_ok=True)