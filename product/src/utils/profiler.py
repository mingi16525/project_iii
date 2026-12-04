"""
Stage Profiler Module for Edge AI Bottle Cap Counter
Đo thời gian thực thi chi tiết của từng khâu trong vòng lặp chính.
"""

import time
from collections import OrderedDict


class StageProfiler:
    """Đo thời gian từng khâu theo frame và in báo cáo định kỳ."""

    def __init__(self, enabled=True, report_every=150):
        self.enabled = bool(enabled)
        self.report_every = max(1, int(report_every))
        self._reset()

    def _reset(self):
        self._frames = 0
        self._window_start = time.perf_counter()
        self._frame_start = 0.0
        self._last_mark = 0.0
        self._totals = OrderedDict()
        self._maxs = {}
        self._counts = {}

    def begin_frame(self):
        if not self.enabled:
            return
        now = time.perf_counter()
        self._frame_start = now
        self._last_mark = now

    def mark(self, name):
        """Ghi nhận thời gian từ mốc trước (hoặc begin_frame) đến hiện tại."""
        if not self.enabled:
            return
        now = time.perf_counter()
        ms = (now - self._last_mark) * 1000.0
        self._last_mark = now
        self.add(name, ms)

    def add(self, name, ms):
        """Cộng dồn thời gian đo từ bên ngoài (ví dụ det_pre/det_infer/det_post)."""
        if not self.enabled:
            return
        self._totals[name] = self._totals.get(name, 0.0) + ms
        if ms > self._maxs.get(name, 0.0):
            self._maxs[name] = ms
        self._counts[name] = self._counts.get(name, 0) + 1

    def end_frame(self):
        """Kết thúc 1 frame; in bảng thống kê nếu đủ report_every frame."""
        if not self.enabled:
            return
        self._frames += 1
        if self._frames >= self.report_every:
            self.report()
            self._reset()

    def report(self):
        if not self.enabled or self._frames == 0:
            return
        elapsed_s = max(1e-6, time.perf_counter() - self._window_start)
        fps = self._frames / elapsed_s
        total_ms_per_frame = sum(self._totals.values()) / self._frames
        denom = total_ms_per_frame if total_ms_per_frame > 0 else 1.0

        print("-" * 74)
        print(f"[PROFILER] {self._frames} frames trong {elapsed_s:.2f}s | FPS thực: {fps:.2f} | Tổng: {total_ms_per_frame:.2f} ms/frame")
        print(f"  {'Stage':<14} | {'ms/frame':>9} | {'ms/call':>9} | {'max ms':>9} | {'% tổng':>7} | {'calls':>6}")
        print("-" * 74)
        for name, tot_ms in self._totals.items():
            calls = self._counts.get(name, 0)
            avg_frame = tot_ms / self._frames
            avg_call = tot_ms / calls if calls > 0 else 0.0
            mx = self._maxs.get(name, 0.0)
            pct = (avg_frame / denom) * 100.0
            print(f"  {name:<14} | {avg_frame:9.2f} | {avg_call:9.2f} | {mx:9.2f} | {pct:6.1f}% | {calls:6d}")
        print("-" * 74)
