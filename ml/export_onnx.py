import argparse
from pathlib import Path

from ultralytics import YOLO


def main():
    parser = argparse.ArgumentParser(
        description="Экспорт обученной модели YOLO в ONNX."
    )
    parser.add_argument("weights", type=Path, help="Путь к файлу best.pt")
    args = parser.parse_args()

    weights = args.weights.expanduser().resolve()
    if not weights.is_file():
        parser.error(f"Файл весов не найден: {weights}")

    model = YOLO(str(weights))
    onnx_path = model.export(
        format="onnx",
        imgsz=640,
        batch=1,
        dynamic=False,
        simplify=False,
        device="cpu",
    )

    print(f"Модель сохранена: {Path(onnx_path).resolve()}")


if __name__ == "__main__":
    main()