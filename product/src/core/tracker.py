"""
Velocity-Predicted Centroid Tracker Module for Edge AI Bottle Cap Counter
Theo dõi vật thể có dự đoán vận tốc tuyến tính, gating động theo tốc độ
và khởi tạo vận tốc ưu tiên theo dòng băng chuyền để bắt kịp vật di chuyển nhanh.
"""

from collections import OrderedDict
import numpy as np


class CentroidTracker:
    def __init__(self, max_disappeared=5, max_distance=60, velocity_alpha=0.6,
                 gate_speed_factor=1.0, max_gate=220, match_by_class=True):
        self.next_object_id = 1
        self.objects = OrderedDict()        # object_id -> (int cx, int cy)
        self.tracks = OrderedDict()         # object_id -> dict trạng thái chi tiết
        self.history = OrderedDict()        # object_id -> list of (int cx, int cy)
        self.max_disappeared = max_disappeared
        self.max_distance = float(max_distance)
        self.velocity_alpha = float(velocity_alpha)
        self.gate_speed_factor = float(gate_speed_factor)
        self.max_gate = float(max_gate)
        self.match_by_class = bool(match_by_class)

        # Vận tốc băng chuyền chung (px/frame camera), ước lượng EMA từ các track có hits >= 2
        self.prior_vel = np.array([0.0, 0.0], dtype=float)
        self._has_prior = False
        self._auto_frame_idx = 0

    def register(self, centroid, frame_idx=0, det_index=None, cls_id=0):
        """Đăng ký vật thể mới với vận tốc khởi tạo bằng prior_vel."""
        cx, cy = float(centroid[0]), float(centroid[1])
        pos = np.array([cx, cy], dtype=float)
        vel = self.prior_vel.copy() if self._has_prior else np.array([0.0, 0.0], dtype=float)

        obj_id = self.next_object_id
        self.next_object_id += 1

        int_pt = (int(round(cx)), int(round(cy)))
        self.objects[obj_id] = int_pt
        self.history[obj_id] = [int_pt]
        self.tracks[obj_id] = {
            "pos": pos,
            "vel": vel,
            "last_frame": int(frame_idx),
            "first_pos": (cx, cy),
            "disappeared": 0,
            "hits": 1,
            "det_index": det_index,
            "cls_id": int(cls_id),
        }
        return obj_id

    def deregister(self, object_id):
        """Hủy đăng ký vật thể khi ra khỏi tầm nhìn."""
        self.objects.pop(object_id, None)
        self.tracks.pop(object_id, None)
        self.history.pop(object_id, None)

    def _update_prior_vel(self, vel):
        if not self._has_prior:
            self.prior_vel = vel.copy()
            self._has_prior = True
        else:
            self.prior_vel = 0.3 * vel + 0.7 * self.prior_vel

    def update(self, rects, frame_idx=None):
        """
        Cập nhật tracker tại frame có chạy nhận diện.
        rects: [[x1, y1, x2, y2, ...], ...]
        frame_idx: chỉ số frame camera tăng dần (nếu None sẽ tự tăng 1 mỗi lần gọi).
        """
        if frame_idx is None:
            self._auto_frame_idx += 1
            frame_idx = self._auto_frame_idx
        else:
            frame_idx = int(frame_idx)

        if len(rects) == 0:
            for obj_id in list(self.tracks.keys()):
                tr = self.tracks[obj_id]
                dt = max(1, frame_idx - tr["last_frame"])
                tr["pos"] = tr["pos"] + tr["vel"] * dt
                tr["last_frame"] = frame_idx
                tr["disappeared"] += 1
                tr["det_index"] = None
                self.objects[obj_id] = (int(round(tr["pos"][0])), int(round(tr["pos"][1])))
                if tr["disappeared"] > self.max_disappeared:
                    self.deregister(obj_id)
            return self.objects

        input_centroids = np.zeros((len(rects), 2), dtype=float)
        input_cls = []
        for i, box in enumerate(rects):
            x1, y1, x2, y2 = box[:4]
            input_centroids[i] = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)
            input_cls.append(int(box[5]) if len(box) >= 6 else 0)

        if len(self.tracks) == 0:
            for i in range(len(input_centroids)):
                self.register(input_centroids[i], frame_idx=frame_idx, det_index=i, cls_id=input_cls[i])
            return self.objects

        object_ids = list(self.tracks.keys())
        n_tracks = len(object_ids)
        preds = np.zeros((n_tracks, 2), dtype=float)
        dts = np.ones(n_tracks, dtype=float)
        gates = np.zeros(n_tracks, dtype=float)

        for r, obj_id in enumerate(object_ids):
            tr = self.tracks[obj_id]
            dt = max(1, frame_idx - tr["last_frame"])
            dts[r] = float(dt)
            preds[r] = tr["pos"] + tr["vel"] * dt
            speed = float(np.linalg.norm(tr["vel"]))
            gates[r] = min(self.max_gate, self.max_distance + self.gate_speed_factor * speed * dt)

        # Ma trận khoảng cách Euclidean giữa vị trí dự đoán và tâm detection mới
        D = np.linalg.norm(preds[:, np.newaxis, :] - input_centroids[np.newaxis, :, :], axis=2)

        # Ngăn ghép nhầm khác loại vật thể khi bật match_by_class
        if self.match_by_class:
            for r, obj_id in enumerate(object_ids):
                tr_cls = self.tracks[obj_id]["cls_id"]
                for c, det_cls in enumerate(input_cls):
                    if tr_cls != det_cls:
                        D[r, c] = 1e6

        # Gán tham lam theo cặp có khoảng cách nhỏ nhất tăng dần
        flat_indices = np.argsort(D, axis=None)
        n_cols = D.shape[1]
        used_rows = set()
        used_cols = set()

        for flat_idx in flat_indices:
            row = int(flat_idx // n_cols)
            col = int(flat_idx % n_cols)
            if row in used_rows or col in used_cols:
                continue
            if D[row, col] > gates[row]:
                continue

            obj_id = object_ids[row]
            tr = self.tracks[obj_id]
            meas = input_centroids[col]
            dt = dts[row]

            v_meas = (meas - tr["pos"]) / dt
            if tr["hits"] == 1:
                tr["vel"] = v_meas
            else:
                tr["vel"] = self.velocity_alpha * v_meas + (1.0 - self.velocity_alpha) * tr["vel"]

            tr["pos"] = meas
            tr["last_frame"] = frame_idx
            tr["hits"] += 1
            tr["disappeared"] = 0
            tr["det_index"] = col
            tr["cls_id"] = input_cls[col]

            if tr["hits"] >= 2:
                self._update_prior_vel(tr["vel"])

            int_pt = (int(round(meas[0])), int(round(meas[1])))
            self.objects[obj_id] = int_pt
            self.history[obj_id].append(int_pt)
            if len(self.history[obj_id]) > 15:
                self.history[obj_id].pop(0)

            used_rows.add(row)
            used_cols.add(col)

        unused_rows = set(range(n_tracks)).difference(used_rows)
        unused_cols = set(range(n_cols)).difference(used_cols)

        for row in unused_rows:
            obj_id = object_ids[row]
            tr = self.tracks[obj_id]
            tr["pos"] = preds[row]
            tr["last_frame"] = frame_idx
            tr["disappeared"] += 1
            tr["det_index"] = None
            self.objects[obj_id] = (int(round(preds[row][0])), int(round(preds[row][1])))
            if tr["disappeared"] > self.max_disappeared:
                self.deregister(obj_id)

        for col in unused_cols:
            self.register(input_centroids[col], frame_idx=frame_idx, det_index=col, cls_id=input_cls[col])

        return self.objects

    def predict(self, frame_idx):
        """Trả về vị trí dự đoán ở frame bỏ qua detect mà không làm thay đổi trạng thái track."""
        predicted = OrderedDict()
        for obj_id, tr in self.tracks.items():
            dt = max(0, int(frame_idx) - tr["last_frame"])
            p = tr["pos"] + tr["vel"] * dt
            predicted[obj_id] = (int(round(p[0])), int(round(p[1])))
        return predicted

    def get_trajectory(self, object_id):
        """Lấy danh sách các điểm lịch sử di chuyển của vật thể."""
        return self.history.get(object_id, [])

    def get_first(self, object_id):
        """Lấy tọa độ xuất hiện đầu tiên (x, y) của vật thể."""
        tr = self.tracks.get(object_id)
        return tr["first_pos"] if tr is not None else None

    def get_det_index(self, object_id):
        """Lấy chỉ số detection khớp gần nhất của vật thể (hoặc None nếu đang coast)."""
        tr = self.tracks.get(object_id)
        return tr["det_index"] if tr is not None else None

    def get_class(self, object_id):
        """Lấy class ID của vật thể (mặc định 0 nếu không tìm thấy)."""
        tr = self.tracks.get(object_id)
        return tr["cls_id"] if tr is not None else 0
