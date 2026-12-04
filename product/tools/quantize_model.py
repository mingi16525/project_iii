"""
Static INT8 Quantization (QDQ) cho mô hình YOLOv8n ONNX.
Chạy trên PC từ thư mục product/:
    python -X utf8 tools/quantize_model.py
"""

import os
import glob
import argparse
import cv2
import numpy as np
import onnxruntime as ort
from onnxruntime.quantization import (
    CalibrationDataReader,
    QuantFormat,
    QuantType,
    quantize_static,
)
from onnxruntime.quantization.shape_inference import quant_pre_process


class YoloCalibrationReader(CalibrationDataReader):
    def __init__(self, image_dir, input_name, imgsz=224, max_images=100):
        self.input_name = input_name
        self.imgsz = imgsz
        exts = ("*.jpg", "*.jpeg", "*.png", "*.bmp")
        paths = []
        for ext in exts:
            paths.extend(glob.glob(os.path.join(image_dir, ext)))
        self.paths = sorted(paths)[:max_images]
        self._iter = iter(self.paths)

    def get_next(self):
        path = next(self._iter, None)
        if path is None:
            return None
        frame = cv2.imread(path)
        if frame is None:
            return self.get_next()
        blob = cv2.dnn.blobFromImage(
            frame, 1.0 / 255.0, (self.imgsz, self.imgsz), swapRB=True, crop=False
        )
        return {self.input_name: blob}

    def rewind(self):
        self._iter = iter(self.paths)


def main():
    ap = argparse.ArgumentParser(description="Quantize YOLOv8n ONNX sang INT8 QDQ")
    ap.add_argument("--model", default="models/yolov8n_cap.onnx")
    ap.add_argument("--output", default="models/yolov8n_cap_int8.onnx")
    ap.add_argument("--calib-dir", default="../product_gd1/training/dataset/images/train")
    ap.add_argument("--imgsz", type=int, default=224)
    ap.add_argument("--max-images", type=int, default=100)
    args = ap.parse_args()

    sess = ort.InferenceSession(args.model, providers=["CPUExecutionProvider"])
    input_name = sess.get_inputs()[0].name

    prep_path = args.model.replace(".onnx", "_prep.onnx")
    print(f"[Quantize] Tiền xử lý shape inference: {args.model} -> {prep_path}")
    quant_pre_process(args.model, prep_path)

    reader = YoloCalibrationReader(args.calib_dir, input_name, imgsz=args.imgsz, max_images=args.max_images)
    print(f"[Quantize] Calibrating trên {len(reader.paths)} ảnh từ {args.calib_dir}...")

    quantize_static(
        model_input=prep_path,
        model_output=args.output,
        calibration_data_reader=reader,
        quant_format=QuantFormat.QDQ,
        per_channel=True,
        weight_type=QuantType.QInt8,
        activation_type=QuantType.QUInt8,
    )

    if os.path.exists(prep_path):
        os.remove(prep_path)

    size_fp32 = os.path.getsize(args.model) / (1024 * 1024)
    size_int8 = os.path.getsize(args.output) / (1024 * 1024)
    print(f"[Quantize] Hoàn tất: {args.output} ({size_int8:.2f} MB so với FP32 {size_fp32:.2f} MB)")


if __name__ == "__main__":
    main()
