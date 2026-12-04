"""
Automated Counting Accuracy, Multi-Class & Color Breakdown Test
Kiểm tra độ chính xác của logic đếm tự động với video giả lập có sẵn Ground Truth:
1. Bài test 12 nắp chai phủ đủ 12 màu cơ bản.
2. Bài test hỗn hợp 2 loại vật thể (8 nắp chai + 6 nắp bút = 14 vật thể) + phân loại màu tổng.
"""

import os
import sys
import time

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from simulation.generate_synthetic_video import generate_simulation_video
from src.core.camera import CameraReader
from src.core.detector import ObjectDetector
from src.core.color_analyzer import ColorAnalyzer
from src.core.tracker import CentroidTracker
from src.core.counter import LineCounter


def _run_pipeline_on_video(video_path, class_labels, match_by_class=True):
    source = CameraReader(source_type="video", video_path=video_path, loop_video=False)
    source.open()

    detector = ObjectDetector(model_path="", runtime="auto")
    color_analyzer = ColorAnalyzer(target_colors=None, confidence_threshold=0.70)
    tracker = CentroidTracker(max_disappeared=10, match_by_class=match_by_class)
    counter = LineCounter(line_y=240, buffer_zone=25, class_labels=class_labels)

    frame_count = 0
    t0 = time.time()

    while True:
        ret, frame = source.read_frame()
        if not ret or frame is None:
            break

        frame_count += 1
        raw_detections = detector.detect(frame)

        detections = []
        for box in raw_detections:
            c_name, c_conf = color_analyzer.classify_color(frame, box)
            detections.append(list(box) + [c_name, c_conf])

        tracked_objects = tracker.update(detections, frame_count)

        object_colors = {}
        for obj_id in tracked_objects:
            det_idx = tracker.get_det_index(obj_id)
            if det_idx is not None and det_idx < len(detections):
                det = detections[det_idx]
                object_colors[obj_id] = (det[6], det[7])
            else:
                object_colors[obj_id] = ("unknown", 0.0)

        counter.update(tracked_objects, tracker, object_colors)

    source.release()
    total_time = time.time() - t0
    fps = (frame_count / total_time) if total_time > 0 else 0.0
    return counter, fps


def run_accuracy_test(expected_caps=12):
    test_video_path = "simulation/test_accuracy.mp4"
    print("=" * 65)
    print(f"  BÀI TEST 1: ĐỘ CHÍNH XÁC ĐẾM & 12 MÀU (GT={expected_caps} NẮP CHAI)")
    print("=" * 65)

    generate_simulation_video(
        output_path=test_video_path,
        num_caps=expected_caps,
        duration_sec=12,
        fps=25,
        num_pen_caps=0
    )

    counter, fps = _run_pipeline_on_video(test_video_path, class_labels=["bottle_cap", "pen_cap"])
    counted = counter.total_caps
    error = abs(counted - expected_caps)
    accuracy = (1.0 - (error / expected_caps)) * 100.0

    print("=" * 65)
    print(f"  - Số nắp thực tế (Ground Truth) : {expected_caps}")
    print(f"  - Số nắp hệ thống đếm được     : {counted}")
    print(f"  - Độ chính xác tổng (Accuracy)  : {accuracy:.1f}% | {fps:.1f} FPS")
    for col_name, cnt in counter.counts_by_color.items():
        if cnt > 0:
            print(f"      + {col_name.upper():<10}: {cnt}")
    print("=" * 65)

    if accuracy >= 90.0:
        print("[TEST 1 PASSED] Nhận diện & phân loại 12 màu thành công!\n")
        return True
    print("[TEST 1 FAILED] Sai lệch vượt ngưỡng cho phép!\n")
    return False


def run_multiclass_test(expected_bottle_caps=8, expected_pen_caps=6):
    test_video_path = "simulation/test_multiclass.mp4"
    total_expected = expected_bottle_caps + expected_pen_caps
    print("=" * 65)
    print(f"  BÀI TEST 2: ĐA LỚP ({expected_bottle_caps} NẮP CHAI + {expected_pen_caps} NẮP BÚT = {total_expected})")
    print("=" * 65)

    generate_simulation_video(
        output_path=test_video_path,
        num_caps=expected_bottle_caps,
        duration_sec=14,
        fps=25,
        num_pen_caps=expected_pen_caps
    )

    counter, fps = _run_pipeline_on_video(test_video_path, class_labels=["bottle_cap", "pen_cap"])
    got_bottle = counter.counts_by_class.get("bottle_cap", 0)
    got_pen = counter.counts_by_class.get("pen_cap", 0)
    total_color = sum(counter.counts_by_color.values())

    print("=" * 65)
    print(f"  - Tổng thực tế / đếm được : {total_expected} / {counter.total_caps} ({fps:.1f} FPS)")
    print(f"  - Nắp chai (bottle_cap)   : {expected_bottle_caps} / {got_bottle}")
    print(f"  - Nắp bút  (pen_cap)      : {expected_pen_caps} / {got_pen}")
    print(f"  - Tổng phân loại màu      : {total_color}")
    for col_name, cnt in counter.counts_by_color.items():
        if cnt > 0:
            print(f"      + {col_name.upper():<10}: {cnt}")
    print("=" * 65)

    ok = (
        counter.total_caps == total_expected
        and got_bottle == expected_bottle_caps
        and got_pen == expected_pen_caps
        and total_color == total_expected
    )
    if ok:
        print("[TEST 2 PASSED] Đếm chính xác 100% cả nắp chai và nắp bút + màu tổng!\n")
        return True
    print("[TEST 2 FAILED] Kết quả đa lớp chưa khớp Ground Truth!\n")
    return False


if __name__ == "__main__":
    p1 = run_accuracy_test(expected_caps=12)
    p2 = run_multiclass_test(expected_bottle_caps=8, expected_pen_caps=6)
    sys.exit(0 if (p1 and p2) else 1)
