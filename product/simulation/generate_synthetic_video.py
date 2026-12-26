"""
Synthetic Video Generator for Bottle Cap Conveyor Simulation
Tự động sinh video mô phỏng băng chuyền và nắp chai trôi qua vạch ảo.
Hỗ trợ tạo nắp chai đủ 12 màu cơ bản đã cấu hình dải HSV
và nắp chai màu lạ (ngoài danh mục) để kiểm thử bộ phân loại màu và Unknown Color.
"""

import os
import cv2
import numpy as np


def generate_simulation_video(output_path="simulation/conveyor_simulation.mp4",
                               num_caps=15, width=640, height=480, fps=25, duration_sec=18,
                               num_pen_caps=0):
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    cap_radius = 28
    speed_y = 3.2
    total_objs = num_caps + num_pen_caps

    # Đảm bảo khoảng cách tối thiểu giữa 2 vật liên tiếp >= 80px để không bị chồng lấn
    min_interval = max(25, int(80 / speed_y))
    # Số frame cần thiết để vật cuối cùng kịp trôi qua vạch đếm (line_y=240)
    min_frames_needed = 40 + max(0, total_objs - 1) * min_interval + int((240 + 80) / speed_y) + 30
    total_frames = max(int(fps * duration_sec), min_frames_needed)
    actual_duration = round(total_frames / fps, 1)

    start_frame_interval = min_interval
    if total_objs > 1:
        available_span = total_frames - int((240 + 80) / speed_y) - 70
        start_frame_interval = max(min_interval, int(available_span / (total_objs - 1)))

    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(output_path, fourcc, fps, (width, height))

    print(f"[Sim Generator] Đang khởi tạo video mô phỏng: {output_path}")
    if num_pen_caps > 0:
        print(f"[Sim Generator] Số lượng chuẩn: {num_caps} nắp chai + {num_pen_caps} nắp bút = {total_objs}")
    else:
        print(f"[Sim Generator] Số nắp chai chuẩn (Ground Truth): {num_caps} nắp")
    print(f"[Sim Generator] Độ phân giải: {width}x{height} | {fps} FPS | Thời lượng: {actual_duration}s ({total_frames} frames)")

    # Danh sách màu nắp chai mô phỏng: phủ đủ 12 màu cơ bản đã cấu hình dải HSV,
    # kèm một màu nằm ngoài danh mục (be/kem) để kiểm thử nhãn Unknown Color.
    cap_specs = [
        {"bgr": (40, 40, 220), "expected": "red"},        # Đỏ
        {"bgr": (20, 130, 245), "expected": "orange"},    # Cam
        {"bgr": (30, 215, 235), "expected": "yellow"},    # Vàng
        {"bgr": (60, 190, 60), "expected": "green"},      # Xanh lá
        {"bgr": (200, 200, 40), "expected": "cyan"},      # Xanh ngọc
        {"bgr": (220, 90, 40), "expected": "blue"},       # Xanh dương
        {"bgr": (170, 50, 130), "expected": "purple"},    # Tím
        {"bgr": (190, 120, 245), "expected": "pink"},     # Hồng
        {"bgr": (35, 65, 110), "expected": "brown"},      # Nâu
        {"bgr": (235, 235, 235), "expected": "white"},    # Trắng
        {"bgr": (130, 130, 130), "expected": "gray"},     # Xám
        {"bgr": (40, 40, 40), "expected": "black"},       # Đen
        {"bgr": (170, 195, 215), "expected": "unknown"},  # Be/kem (MÀU LẠ - ngoài danh mục!)
    ]

    # Tạo danh sách xen kẽ nắp chai và nắp bút (nếu có)
    kinds = ["bottle_cap"] * num_caps
    if num_pen_caps > 0:
        combined = []
        b_rem, p_rem = num_caps, num_pen_caps
        while b_rem > 0 or p_rem > 0:
            if b_rem > 0:
                combined.append("bottle_cap")
                b_rem -= 1
            if p_rem > 0:
                combined.append("pen_cap")
                p_rem -= 1
        kinds = combined

    caps = []
    for i, kind in enumerate(kinds):
        spec = cap_specs[i % len(cap_specs)]
        start_f = 40 + i * start_frame_interval
        start_x = 320 + int(np.sin(i * 1.5) * 60)
        caps.append({
            "id": i + 1,
            "kind": kind,
            "x": start_x,
            "y": -cap_radius * 2,
            "start_frame": start_f,
            "color": spec["bgr"],
            "expected_color": spec["expected"],
            "radius": cap_radius
        })

    conveyor_texture_offset = 0

    for f in range(total_frames):
        # 1. Vẽ nền băng chuyền (Conveyor Belt)
        frame = np.full((height, width, 3), 45, dtype=np.uint8)

        # Mặt băng tải chính giữa (chiều rộng từ 140 đến 500)
        cv2.rectangle(frame, (140, 0), (500, height), (70, 70, 70), -1)
        # Thành dẫn hướng 2 bên (Guide rails)
        cv2.rectangle(frame, (130, 0), (140, height), (120, 120, 120), -1)
        cv2.rectangle(frame, (500, 0), (510, height), (120, 120, 120), -1)

        # Các vạch vân nhám chuyển động trên băng tải để tạo cảm giác di chuyển
        conveyor_texture_offset = (conveyor_texture_offset + int(speed_y)) % 40
        for y_line in range(conveyor_texture_offset, height, 40):
            cv2.line(frame, (140, y_line), (500, y_line), (80, 80, 80), 1)

        # 2. Cập nhật vị trí và vẽ các nắp chai
        for cap in caps:
            if f >= cap["start_frame"]:
                cap["y"] += speed_y

                cx = int(cap["x"])
                cy = int(cap["y"])
                r = cap["radius"]

                if -r <= cy <= height + r:
                    if cap["kind"] == "bottle_cap":
                        # Vẽ bóng đổ mờ
                        cv2.circle(frame, (cx + 3, cy + 3), r, (35, 35, 35), -1)
                        # Vẽ thân nắp chai tròn
                        cv2.circle(frame, (cx, cy), r, cap["color"], -1)
                        # Vẽ viền nắp ngoài
                        cv2.circle(frame, (cx, cy), r, (30, 30, 30), 2)
                        # Vẽ vòng gân tròn bên trong nắp chai
                        cv2.circle(frame, (cx, cy), int(r * 0.65), (20, 20, 20), 1)
                        # Điểm bóng sáng phản quang
                        cv2.circle(frame, (cx - 8, cy - 8), 4, (255, 255, 255), -1)
                    else:
                        # Nắp bút hình chữ nhật thuôn (70x24)
                        pw, ph = 35, 12
                        cv2.rectangle(frame, (cx - pw + 3, cy - ph + 3), (cx + pw + 3, cy + ph + 3), (35, 35, 35), -1)
                        cv2.rectangle(frame, (cx - pw, cy - ph), (cx + pw, cy + ph), cap["color"], -1)
                        cv2.rectangle(frame, (cx - pw, cy - ph), (cx + pw, cy + ph), (30, 30, 30), 2)
                        # Thanh cài nắp bút
                        cv2.rectangle(frame, (cx - 10, cy - ph), (cx + pw - 6, cy - ph + 4), (40, 40, 40), -1)

        # Ghi frame vào video
        out.write(frame)

    out.release()
    print(f"[Sim Generator] Hoàn thành sinh video tại: {output_path}")


if __name__ == "__main__":
    generate_simulation_video()
