import argparse
import sys
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
from onnx import TensorProto, helper


def check_runtime() -> None:
    """Проверяет вычисление на CPU с заранее известным результатом."""
    # Один кадр, три канала, два пикселя по каждой стороне.
    image_input = helper.make_tensor_value_info(
        "image",
        TensorProto.FLOAT,
        [1, 3, 2, 2],
    )
    means_output = helper.make_tensor_value_info(
        "channel_means",
        TensorProto.FLOAT,
        [1, 3],
    )

    # Для каждого канала вычисляем среднее по высоте и ширине.
    operation = helper.make_node(
        "ReduceMean",
        inputs=["image"],
        outputs=["channel_means"],
        axes=[2, 3],
        keepdims=0,
    )
    graph = helper.make_graph(
        [operation],
        "channel_mean_test",
        [image_input],
        [means_output],
    )
    model = helper.make_model(
        graph,
        opset_imports=[helper.make_opsetid("", 13)],
        ir_version=8,
    )
    onnx.checker.check_model(model)

    session = ort.InferenceSession(
        model.SerializeToString(),
        providers=["CPUExecutionProvider"],
    )

    image = np.array(
        [[
            [[0, 2], [4, 6]],
            [[10, 12], [14, 16]],
            [[20, 22], [24, 26]],
        ]],
        dtype=np.float32,
    )
    result = session.run(["channel_means"], {"image": image})[0]
    expected = np.array([[3, 13, 23]], dtype=np.float32)
    np.testing.assert_array_equal(result, expected)

    print("Тест вычисления на CPU пройден.")
    print(f"Средние значения каналов: {result.tolist()}")


def inspect_model(path: Path) -> None:
    """Загружает экспортированную модель и выводит описание её тензоров."""
    if not path.is_file():
        raise FileNotFoundError(f"Файл модели не найден: {path}")

    if path.suffix.lower() != ".onnx":
        raise ValueError(f"Ожидается экспорт в формате .onnx: {path.name}")

    session = ort.InferenceSession(
        str(path),
        providers=["CPUExecutionProvider"],
    )

    print(f"Файл: {path.resolve()}")
    print(f"Провайдеры этой сессии: {', '.join(session.get_providers())}")

    print("\nВходы:")
    for item in session.get_inputs():
        print(f"  {item.name}: {item.type}, shape={item.shape}")

    print("\nВыходы:")
    for item in session.get_outputs():
        print(f"  {item.name}: {item.type}, shape={item.shape}")

    # При наличии этих полей можно сверить параметры экспорта.
    metadata = session.get_modelmeta().custom_metadata_map
    for key in ("task", "imgsz", "batch", "args"):
        if key in metadata:
            print(f"{key}: {metadata[key]}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Проверка ONNX Runtime и просмотр входов и выходов модели.",
    )
    parser.add_argument(
        "model",
        nargs="?",
        type=Path,
        help="Путь к экспортированному файлу .onnx",
    )
    args = parser.parse_args()

    print(f"ONNX Runtime: {ort.__version__}")

    try:
        if args.model is None:
            check_runtime()
        else:
            inspect_model(args.model)
    except Exception as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())