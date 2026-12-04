"""
Line Counter Module for Edge AI Bottle Cap Counter
Xử lý logic cắt qua vạch ảo nằm ngang và thống kê phân loại số lượng theo từng màu sắc.
"""

class LineCounter:
    def __init__(self, line_y=240, buffer_zone=25, direction="down",
                 tracked_colors=None, class_labels=None):
        self.line_y = line_y
        self.buffer_zone = buffer_zone
        self.direction = direction.lower()

        self.total_caps = 0
        self.counted_ids = set()           # Lưu các object_id đã được đếm
        self.last_counted_time = 0.0
        self.just_counted_event = False    # Bật True khi có vật thể vừa mới cắt vạch
        self.last_counted_color = "unknown"

        self.class_labels = [str(lbl).lower() for lbl in (class_labels or ["bottle_cap", "pen_cap"])]
        self.counts_by_class = {lbl: 0 for lbl in self.class_labels}
        self.last_counted_class = self.class_labels[0] if self.class_labels else "object"

        # Bảng thống kê số lượng theo từng màu cơ bản
        self.counts_by_color = {
            "red": 0,
            "orange": 0,
            "yellow": 0,
            "green": 0,
            "cyan": 0,
            "blue": 0,
            "purple": 0,
            "pink": 0,
            "brown": 0,
            "white": 0,
            "gray": 0,
            "black": 0,
            "multicolor": 0,
            "unknown": 0
        }
        if tracked_colors:
            for c in tracked_colors:
                if c not in self.counts_by_color:
                    self.counts_by_color[c] = 0

    def update(self, objects_dict, tracker, object_colors=None):
        """
        Kiểm tra danh sách objects đang được theo dõi xem có nắp nào vừa cắt vạch không.
        objects_dict: {object_id: (cx, cy)}
        tracker: Thể hiện của CentroidTracker để lấy lịch sử di chuyển
        object_colors: dict {obj_id: (color_name, confidence)}
        """
        self.just_counted_event = False

        # Dọn dẹp các ID đã biến mất khỏi tracker để tránh tích lũy bộ nhớ
        active_ids = set(objects_dict.keys())
        self.counted_ids = self.counted_ids.intersection(active_ids)

        if object_colors is None:
            object_colors = {}

        for obj_id, current_centroid in objects_dict.items():
            if obj_id in self.counted_ids:
                continue

            trajectory = tracker.get_trajectory(obj_id)
            if len(trajectory) < 2:
                continue

            prev_cx, prev_cy = trajectory[-2]
            curr_cx, curr_cy = current_centroid
            first_pos = tracker.get_first(obj_id) if hasattr(tracker, "get_first") else None
            first_y = first_pos[1] if first_pos is not None else trajectory[0][1]

            # Kiểm tra điều kiện cắt vạch theo hướng quy định.
            # Không đếm nếu vật thể sinh ra đã ở phía sau vạch (first_y >= line_y với "down").
            crossed = False
            if self.direction == "down":
                if (prev_cy <= self.line_y < curr_cy) or (first_y < self.line_y <= curr_cy):
                    crossed = True
            elif self.direction == "up":
                if (prev_cy >= self.line_y > curr_cy) or (first_y > self.line_y >= curr_cy):
                    crossed = True

            if crossed:
                self.total_caps += 1
                self.counted_ids.add(obj_id)
                self.just_counted_event = True

                # Xác định loại vật thể và màu sắc vừa cắt vạch
                cls_id = tracker.get_class(obj_id) if hasattr(tracker, "get_class") else 0
                if 0 <= cls_id < len(self.class_labels):
                    cls_name = self.class_labels[cls_id]
                else:
                    cls_name = f"class_{cls_id}"
                self.last_counted_class = cls_name
                self.counts_by_class[cls_name] = self.counts_by_class.get(cls_name, 0) + 1

                color_info = object_colors.get(obj_id, ("unknown", 0.0))
                color_name = color_info[0] if isinstance(color_info, (list, tuple)) else color_info
                conf_color = color_info[1] if isinstance(color_info, (list, tuple)) and len(color_info) > 1 else 0.0

                self.last_counted_color = color_name
                self.counts_by_color[color_name] = self.counts_by_color.get(color_name, 0) + 1

                if color_name == "unknown":
                    print(f"[LineCounter] >> [{cls_name.upper()}] #{self.total_caps} [MÀU: UNKNOWN COLOR] CẮT VẠCH! (ID: {obj_id})")
                else:
                    print(f"[LineCounter] >> [{cls_name.upper()}] #{self.total_caps} [MÀU: {color_name.upper()} ({int(conf_color*100)}%)] CẮT VẠCH! (ID: {obj_id})")

        return self.total_caps, self.counts_by_color, self.just_counted_event

    def reset(self):
        """Đặt lại bộ đếm về 0."""
        self.total_caps = 0
        self.counted_ids.clear()
        self.just_counted_event = False
        self.last_counted_color = "unknown"
        self.last_counted_class = self.class_labels[0] if self.class_labels else "object"
        for k in self.counts_by_color:
            self.counts_by_color[k] = 0
        for k in self.counts_by_class:
            self.counts_by_class[k] = 0
        print("[LineCounter] Đã đặt lại bộ đếm về 0.")
