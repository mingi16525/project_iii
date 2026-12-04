"""
Replay Evaluation Tool
Phát lại clip đã ghi với stride s = 1..6 (mô phỏng vật di chuyển nhanh gấp s lần),
chạy detector + tracker + counter giống main.py và thống kê sai số đếm + tốc độ thực tế.

Ví dụ:
    python3 tools/replay_eval.py --video recordings/slow.avi --expected 10 --strides 1 2 3 4 5 6
"""

import os
import io
import sys
import math
import time
import contextlib
import argparse
import yaml
import cv2
import numpy as np

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.core.detector import ObjectDetector
from src.core.tracker import CentroidTracker
from src.core.counter import LineCounter


def load_config(config_path="config/config.yaml"):
    if not os.path.exists(config_path):
        return {}
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def eval_stride(frames, stride, detector, cfg):
    model_cfg = cfg.get("model", {})
    counter_cfg = cfg.get("counter", {})

    detect_interval = max(1, int(model_cfg.get("detect_interval", 2)))
    max_dis = max(2, math.ceil(counter_cfg.get("max_disappeared_frames", 10) / detect_interval))
    tracker = CentroidTracker(
        max_disappeared=max_dis,
        max_distance=counter_cfg.get("max_track_distance", 60)
    )
    counter = LineCounter(
        line_y=counter_cfg.get("line_y", 240),
        buffer_zone=counter_cfg.get("buffer_zone", 25),
        direction=counter_cfg.get("direction", "down"),
    )

    sampled = frames[::stride]
    box_widths = []
    speeds_px_cam = []

    frame_idx = 0
    for step_idx, frame in enumerate(sampled, start=1):
        frame_idx += stride
        is_detect = (step_idx - 1) % detect_interval == 0
        if not is_detect:
            tracker.predict(frame_idx)
            continue

        dets = detector.detect(frame)
        for b in dets:
            bw = b[2] - b[0]
            if bw > 5:
                box_widths.append(bw)

        objs = tracker.update(dets, frame_idx)
        for obj_id, tr in tracker.tracks.items():
            if tr["hits"] >= 2:
                sp = float(np.linalg.norm(tr["vel"]))
                if sp > 0.1:
                    speeds_px_cam.append(sp)

        with contextlib.redirect_stdout(io.StringIO()):
            counter.update(objs, tracker, {})

    return counter.total_caps, box_widths, speeds_px_cam


def main():
    ap = argparse.ArgumentParser(description="Đánh giá đếm và tốc độ trên clip đã ghi với stride")
    ap.add_argument("--video", required=True, help="Đường dẫn file video .avi/.mp4")
    ap.add_argument("--expected", type=int, default=0, help="Số nắp thực tế đi qua (Ground Truth)")
    ap.add_argument("--strides", nargs="+", type=int, default=[1, 2, 3, 4, 5, 6])
    ap.add_argument("--cap-cm", type=float, default=3.0, help="Đường kính nắp chai giả định (cm)")
    ap.add_argument("--config", default="config/config.yaml")
    args = ap.parse_args()

    if not os.path.exists(args.video):
        print(f"[Lỗi] Không tìm thấy file video: {args.video}")
        sys.exit(1)

    cfg = load_config(args.config)
    model_cfg = cfg.get("model", {})
    detector = ObjectDetector(
        model_path=model_cfg.get("path", "models/yolov8n_cap.onnx"),
        input_size=tuple(model_cfg.get("input_size", [224, 224])),
        confidence_threshold=model_cfg.get("confidence_threshold", 0.50),
        iou_threshold=model_cfg.get("iou_threshold", 0.45),
        runtime=model_cfg.get("runtime", "auto"),
    )

    cap = cv2.VideoCapture(args.video)
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frames = []
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        frames.append(frame)
    cap.release()

    if not frames:
        print("[Lỗi] Video không có khung hình nào.")
        sys.exit(1)

    print("=" * 76)
    print(f"  REPLAY EVAL: {args.video} | {len(frames)} frames @ {src_fps:.1f} FPS | Expected = {args.expected}")
    print("=" * 76)
    print(f"  {'Stride':>6} | {'Đếm':>5} | {'Sai số':>8} | {'TB px/s':>10} | {'TB cm/s':>10} | {'Median box (px)':>15}")
    print("-" * 76)

    for s in args.strides:
        cnt, widths, sp_cam = eval_stride(frames, s, detector, cfg)
        med_w = float(np.median(widths)) if widths else 0.0
        avg_px_s = (float(np.mean(sp_cam)) * src_fps) if sp_cam else 0.0
        avg_cm_s = (avg_px_s * (args.cap_cm / med_w)) if med_w > 0 else 0.0
        err_str = f"{cnt - args.expected:+d}" if args.expected > 0 else "N/A"
        print(f"  {s:>5}x | {cnt:>5} | {err_str:>8} | {avg_px_s:>10.1f} | {avg_cm_s:>10.1f} | {med_w:>15.1f}")
    print("-" * 76)


if __name__ == "__main__":
    main()
