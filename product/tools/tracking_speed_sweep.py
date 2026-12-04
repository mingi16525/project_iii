"""
Speed Sweep Simulation Tool (Chạy trên PC, không cần camera/model)
So sánh A/B giới hạn tốc độ giữa LegacyCentroidTracker và Velocity-Predicted CentroidTracker.

Cách dùng:
    python -X utf8 tools/tracking_speed_sweep.py --fps 14.0 --k 1 2 3
"""

import os
import io
import sys
import math
import contextlib
import argparse
import numpy as np

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools.legacy_tracker import LegacyCentroidTracker
from src.core.tracker import CentroidTracker
from src.core.counter import LineCounter


class LegacyLineCounter:
    """Bản sao logic LineCounter cũ để đối chiếu A/B với tracker cũ."""
    def __init__(self, line_y=240, buffer_zone=25):
        self.line_y = line_y
        self.buffer_zone = buffer_zone
        self.total_caps = 0
        self.counted_ids = set()

    def update(self, objects_dict, tracker):
        active_ids = set(objects_dict.keys())
        self.counted_ids = self.counted_ids.intersection(active_ids)

        for obj_id, current_centroid in objects_dict.items():
            if obj_id in self.counted_ids:
                continue
            traj = tracker.get_trajectory(obj_id)
            if len(traj) < 2:
                continue
            prev_cy = traj[-2][1]
            curr_cy = current_centroid[1]
            if prev_cy <= self.line_y and curr_cy > self.line_y:
                self.total_caps += 1
                self.counted_ids.add(obj_id)
        return self.total_caps


def simulate_once(speed_px_s, loop_fps, detect_interval, seed, n_caps=20,
                  spacing=120.0, radius=28.0, line_y=240, noise_std=3.0, drop_prob=0.05):
    rng = np.random.default_rng(seed)
    dt_loop = 1.0 / loop_fps
    cam_fps = 30.0

    # Khởi tạo vị trí ban đầu của N nắp phía trên khung hình (y = -40 - i * spacing)
    y0_list = [-40.0 - i * spacing for i in range(n_caps)]
    total_time = (520.0 - y0_list[-1]) / speed_px_s + 0.5
    n_steps = int(math.ceil(total_time * loop_fps))

    legacy_tr = LegacyCentroidTracker(max_disappeared=10, max_distance=60)
    legacy_cnt = LegacyLineCounter(line_y=line_y, buffer_zone=25)

    max_dis_new = max(2, math.ceil(10 / detect_interval))
    new_tr = CentroidTracker(max_disappeared=max_dis_new, max_distance=60)
    new_cnt = LineCounter(line_y=line_y, buffer_zone=25, direction="down")

    last_dets = []
    for step in range(1, n_steps + 1):
        t = step * dt_loop
        frame_idx = int(round(t * cam_fps))
        is_detect = (step - 1) % detect_interval == 0

        if is_detect:
            dets = []
            for y0 in y0_list:
                y = y0 + speed_px_s * t
                if 0.0 <= y <= 480.0:
                    if rng.random() < drop_prob:
                        continue
                    cx = 320.0 + float(rng.normal(0.0, noise_std))
                    cy = y + float(rng.normal(0.0, noise_std))
                    dets.append([cx - radius, cy - radius, cx + radius, cy + radius, 0.9, 0])
            last_dets = dets

            # Mới: chỉ update ở frame detect
            objs_new = new_tr.update(dets, frame_idx)
            with contextlib.redirect_stdout(io.StringIO()):
                new_cnt.update(objs_new, new_tr, {})

        # Cũ: hành vi giống main cũ, gọi update mọi frame với last_dets
        objs_old = legacy_tr.update(last_dets)
        legacy_cnt.update(objs_old, legacy_tr)

    return legacy_cnt.total_caps, new_cnt.total_caps


def run_sweep(loop_fps, k_list, speeds, n_caps, spacing, seeds):
    for k in k_list:
        print("=" * 72)
        print(f"  QUÉT TỐC ĐỘ: Loop FPS = {loop_fps:.1f} | detect_interval = {k} "
              f"(Detect rate = {loop_fps/k:.2f} Hz) | N={n_caps}, S={spacing:.0f}px")
        print("=" * 72)
        print(f"  {'Tốc độ (px/s)':>14} | {'Cũ (TB %)':>12} | {'Mới (TB %)':>12} | {'Cũ (min/max)':>14} | {'Mới (min/max)':>14}")
        print("-" * 72)

        vmax_old = 0
        vmax_new = 0
        for v in speeds:
            olds, news = [], []
            for s in seeds:
                c_old, c_new = simulate_once(v, loop_fps, k, s, n_caps=n_caps, spacing=spacing)
                olds.append(c_old)
                news.append(c_new)

            acc_old = (sum(olds) / (len(seeds) * n_caps)) * 100.0
            acc_new = (sum(news) / (len(seeds) * n_caps)) * 100.0
            if all(c == n_caps for c in olds):
                vmax_old = v
            if all(c == n_caps for c in news):
                vmax_new = v

            print(f"  {v:14.0f} | {acc_old:11.1f}% | {acc_new:11.1f}% | "
                  f"{min(olds):>5}/{max(olds):<8} | {min(news):>5}/{max(news):<8}")

        ratio = (vmax_new / vmax_old) if vmax_old > 0 else float("inf")
        print("-" * 72)
        print(f"  => v_max (100% đúng ở cả {len(seeds)} seed): Cũ = {vmax_old} px/s | "
              f"Mới = {vmax_new} px/s (tăng {ratio:.2f}x)")
        print()


def main():
    ap = argparse.ArgumentParser(description="Quét tốc độ tracking (so sánh cũ vs mới)")
    ap.add_argument("--fps", type=float, default=14.0, help="FPS vòng lặp thực tế trên bo mạch")
    ap.add_argument("--k", nargs="+", type=int, default=[1, 2, 3], help="Danh sách detect_interval")
    ap.add_argument("--caps", type=int, default=20, help="Số nắp mô phỏng mỗi lần chạy")
    ap.add_argument("--spacing", type=float, default=120.0, help="Khoảng cách giữa các nắp (px)")
    args = ap.parse_args()

    speeds = [100, 200, 300, 400, 500, 600, 750, 900, 1050, 1200, 1400, 1600, 1800, 2000]
    seeds = [101, 202, 303, 404, 505]
    run_sweep(args.fps, args.k, speeds, args.caps, args.spacing, seeds)


if __name__ == "__main__":
    main()
