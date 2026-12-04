"""
Video Recording Tool trên Bo Mạch Biên
Ghi clip thô từ camera /dev/video0 (640x480 MJPG 30fps) ra file recordings/<name>.avi
để đánh giá tốc độ vật thật mà không làm biến dạng độ trễ do AI.

LƯU Ý: Phải chạy './run.sh stop' trước khi ghi để giải phóng camera!
Ví dụ:
    ./run.sh stop
    python3 tools/record_clip.py --seconds 20 --name slow
"""

import os
import sys
import time
import argparse
import cv2


def main():
    ap = argparse.ArgumentParser(description="Ghi video thô từ camera trên bo mạch")
    ap.add_argument("--camera", default="/dev/video0", help="Đường dẫn thiết bị camera")
    ap.add_argument("--seconds", type=float, default=20.0, help="Thời lượng ghi (giây)")
    ap.add_argument("--name", default="clip", help="Tên file đầu ra (recordings/<name>.avi)")
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--fps", type=int, default=30)
    args = ap.parse_args()

    os.makedirs("recordings", exist_ok=True)
    out_path = os.path.join("recordings", f"{args.name}.avi")

    print("=" * 65)
    print("  CÔNG CỤ GHI CLIP MẪU TỪ CAMERA (/dev/video0)")
    print("  Lưu ý: Đảm bảo đã chạy './run.sh stop' trước khi ghi!")
    print("=" * 65)

    cap = cv2.VideoCapture(args.camera, cv2.CAP_V4L2)
    if not cap.isOpened():
        cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        print(f"[Lỗi] Không mở được camera '{args.camera}'. Hãy kiểm tra './run.sh stop' chưa.")
        sys.exit(1)

    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    cap.set(cv2.CAP_PROP_FPS, args.fps)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    actual_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    actual_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    actual_fps = cap.get(cv2.CAP_PROP_FPS) or args.fps

    # Đọc bỏ vài frame đầu cho ổn định phơi sáng
    for _ in range(5):
        cap.read()

    for s in (3, 2, 1):
        print(f"[Chuẩn bị] Bắt đầu ghi sau {s}s...", flush=True)
        time.sleep(1.0)

    fourcc = cv2.VideoWriter_fourcc(*"MJPG")
    writer = cv2.VideoWriter(out_path, fourcc, actual_fps, (actual_w, actual_h))
    if not writer.isOpened():
        print(f"[Lỗi] Không thể tạo file video: {out_path}")
        cap.release()
        sys.exit(1)

    print(f"[Đang ghi] {out_path} ({actual_w}x{actual_h} @ {actual_fps:.1f} FPS) trong {args.seconds:.1f}s...")
    t_start = time.perf_counter()
    frames = 0
    while (time.perf_counter() - t_start) < args.seconds:
        ret, frame = cap.read()
        if not ret or frame is None:
            continue
        writer.write(frame)
        frames += 1

    elapsed = max(1e-6, time.perf_counter() - t_start)
    writer.release()
    cap.release()
    print(f"[Hoàn tất] Đã lưu {frames} frames trong {elapsed:.2f}s "
          f"(FPS thực: {frames / elapsed:.1f}) -> {out_path}")


if __name__ == "__main__":
    main()
