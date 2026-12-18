"""Load local OCR components without reading a scan or calling an API."""
from importlib.metadata import version
import sys

import cv2
import onnxruntime
from rapidocr_onnxruntime import RapidOCR


if __name__ == "__main__":
    engine = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)
    if any(part is None for part in (engine.text_det, engine.text_cls, engine.text_rec)):
        raise RuntimeError("RapidOCR 组件加载不完整")
    print(f"{sys.executable} · Python {sys.version.split()[0]} · OpenCV {cv2.__version__} · "
          f"rapidocr-onnxruntime {version('rapidocr-onnxruntime')} · ONNX Runtime {onnxruntime.__version__} · "
          "检测、分类和识别组件均已加载，未执行识图")
