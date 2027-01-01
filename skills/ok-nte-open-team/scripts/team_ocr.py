"""Local screenshot OCR using the host's existing model, no input actions."""
import contextlib
import json
import sys
from pathlib import Path


def labels(rows):
    words = {}
    for corners, (name, confidence) in rows:
        if confidence >= 0.85 and len(corners) == 4:
            point = [round(sum(axis) / 4) for axis in zip(*corners)]
            words.setdefault("".join(name.split()), []).append(point)
    return words


if __name__ == "__main__":
    with contextlib.redirect_stdout(sys.stderr):
        import cv2
        import numpy as np
        from onnxocr.onnx_paddleocr import ONNXPaddleOcr

        frame = cv2.imdecode(np.frombuffer(Path(sys.argv[1]).read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        model = ONNXPaddleOcr(use_angle_cls=False, use_npu=False, use_openvino=True)
        rows = model.ocr(frame, cls=False)[0]
    print(json.dumps(labels(rows)))
