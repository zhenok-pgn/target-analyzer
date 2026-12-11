import argparse
import os
from getpass import getpass
from pathlib import Path

import torch
from roboflow import Roboflow
from ultralytics import YOLO

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[1]
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}


def dataset_is_ready(dataset_dir: Path) -> bool:
    """Базовая проверка локального экспорта Object Detection из Roboflow."""
    data_yaml = dataset_dir / "data.yaml"
    if not data_yaml.is_file() or data_yaml.stat().st_size == 0:
        return False

    for split in ("train", "valid"):
        images_dir = dataset_dir / split / "images"
        if not images_dir.is_dir():
            return False

        has_images = any(
            path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
            for path in images_dir.iterdir()
        )
        if not has_images:
            return False

    return True


def prepare_dataset(workspace: str, project_name: str, version: int) -> Path:
    dataset_dir = (
        PROJECT_ROOT / "data" / "datasets"
        / workspace / project_name / f"v{version}"
    )
    data_yaml = dataset_dir / "data.yaml"

    if dataset_is_ready(dataset_dir):
        print(f"Используется локальный датасет: {dataset_dir}")
        return data_yaml

    print(f"Загружаем датасет из Roboflow в {dataset_dir}")
    api_key = os.getenv("ROBOFLOW_API_KEY") or getpass("API-ключ Roboflow: ")
    rf = Roboflow(api_key=api_key)
    project = rf.workspace(workspace).project(project_name)
    project.version(version).download(
        "yolo26",
        location=str(dataset_dir),
        overwrite=True,
    )

    if not dataset_is_ready(dataset_dir):
        raise RuntimeError(
            f"Проверь экспорт в {dataset_dir}: ожидаются data.yaml "
            "и изображения в train/images и valid/images."
        )

    return data_yaml


def main():
    parser = argparse.ArgumentParser(
        description="Дообучение YOLO26n на датасете Object Detection из Roboflow."
    )
    parser.add_argument("--workspace", required=True, help="Workspace из URL Roboflow")
    parser.add_argument("--project", required=True, help="Проект из URL Roboflow")
    parser.add_argument("--version", required=True, type=int, help="Версия датасета")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--batch", type=int, default=8)
    args = parser.parse_args()

    if not torch.cuda.is_available():
        raise SystemExit("PyTorch не видит CUDA. Проверь окружение .venvml.")

    print(f"Обучение на GPU: {torch.cuda.get_device_name(0)}")
    data_yaml = prepare_dataset(args.workspace, args.project, args.version)

    model = YOLO("yolo26s.pt")
    model.train(
        data=str(data_yaml),
        device=0,
        epochs=args.epochs,
        imgsz=640,
        batch=args.batch,
        workers=1,
        project=str(PROJECT_ROOT / "ml" / "runs"),
        name=f"{args.project}_v{args.version}_yolo26s",
    )

    print(f"Лучшие веса: {model.trainer.best}")


if __name__ == "__main__":
    main()