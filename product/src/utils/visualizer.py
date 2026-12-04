"""
Visualizer Module for Edge AI Bottle Cap Counter
Vẽ giao diện hiển thị trực quan:
- Bounding Boxes theo màu sắc (màu riêng cho từng loại nắp, màu tím cảnh báo cho 'unknown')
- Vạch đếm ảo ngang và vùng đệm chống rung
- Bảng OSD chính (Total, FPS, Nguồn đầu vào, Trạng thái MQTT)
- Bảng thống kê phân loại số lượng nắp theo từng màu sắc
"""

import cv2
import numpy as np


class Visualizer:
    def __init__(self, line_y=240, buffer_zone=25):
        self.line_y = line_y
        self.buffer_zone = buffer_zone
        self.flash_counter = 0

        self.box_colors = {
            "red": (0, 0, 255),
            "orange": (0, 140, 255),
            "yellow": (0, 220, 240),
            "green": (0, 220, 0),
            "cyan": (220, 220, 0),
            "blue": (255, 100, 0),
            "purple": (200, 40, 140),
            "pink": (180, 105, 255),
            "brown": (40, 75, 130),
            "white": (230, 230, 230),
            "gray": (150, 150, 150),
            "black": (60, 60, 60),
            "multicolor": (0, 165, 255),
            "unknown": (255, 0, 255)
        }

    def get_color_bgr(self, color_name):
        name = str(color_name).lower()
        if name in self.box_colors:
            return self.box_colors[name]
        main_col = name.split('_')[0]
        if main_col in self.box_colors:
            return self.box_colors[main_col]
        return (0, 165, 255)

    def _short_label(self, cls_id, class_labels):
        if class_labels and 0 <= cls_id < len(class_labels):
            raw = str(class_labels[cls_id]).lower()
        else:
            raw = "bottle_cap" if cls_id == 0 else ("pen_cap" if cls_id == 1 else f"cls_{cls_id}")
        if raw in ("bottle_cap", "cap"):
            return "CAP"
        if raw in ("pen_cap", "pen"):
            return "PEN"
        return raw.upper()

    def render(self, frame, detections, tracked_objects, total_caps, fps,
               counts_by_color=None, source_type="WEBCAM", just_counted=False,
               mqtt_connected=False, object_colors=None,
               counts_by_class=None, class_labels=None):
        annotated = frame.copy()
        h, w = annotated.shape[:2]

        if just_counted:
            self.flash_counter = 6

        if object_colors is None:
            object_colors = {}
        if counts_by_color is None:
            counts_by_color = {}

        # 1. Vẽ vùng đệm vạch ảo
        overlay = annotated.copy()
        cv2.rectangle(overlay, (0, self.line_y - self.buffer_zone),
                      (w, self.line_y + self.buffer_zone), (60, 60, 60), -1)
        cv2.addWeighted(overlay, 0.25, annotated, 0.75, 0, annotated)

        # 2. Vẽ đường kẻ vạch ảo
        if self.flash_counter > 0:
            line_color = (0, 255, 0)
            line_thickness = 3
            self.flash_counter -= 1
        else:
            line_color = (0, 0, 255)
            line_thickness = 2

        cv2.line(annotated, (0, self.line_y), (w, self.line_y), line_color, line_thickness)
        cv2.putText(annotated, f"COUNTING LINE (Y={self.line_y})", (15, self.line_y - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, line_color, 1, cv2.LINE_AA)

        # 3. Vẽ Bounding Boxes vật thể kèm nhãn loại & màu
        for box in detections:
            x1, y1, x2, y2 = [int(v) for v in box[:4]]
            cls_id = int(box[5]) if len(box) > 5 else 0
            short_cls = self._short_label(cls_id, class_labels)
            color_label = box[6] if len(box) > 6 else "n/a"
            color_conf = box[7] if len(box) > 7 else 0.0

            draw_color = self.get_color_bgr(color_label)
            cv2.rectangle(annotated, (x1, y1), (x2, y2), draw_color, 2)

            if color_label == "unknown":
                tag = f"{short_cls} | UNKNOWN"
            elif color_label in ("n/a", "cap"):
                tag = short_cls
            else:
                tag = f"{short_cls} | {str(color_label).upper()} {int(color_conf * 100)}%"

            (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
            cv2.rectangle(annotated, (x1, max(15, y1 - 18)), (x1 + tw + 4, max(15, y1)), (20, 20, 20), -1)
            cv2.putText(annotated, tag, (x1 + 2, max(15, y1 - 4)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, draw_color, 1, cv2.LINE_AA)

        # 4. Vẽ tâm vật thể và ID theo dõi
        for obj_id, centroid in tracked_objects.items():
            cx, cy = centroid
            c_info = object_colors.get(obj_id, ("unknown", 0.0))
            c_name = c_info[0] if isinstance(c_info, (list, tuple)) else c_info
            draw_color = self.get_color_bgr(c_name)

            cv2.circle(annotated, (cx, cy), 5, draw_color, -1)
            cv2.putText(annotated, f"ID:{obj_id}", (cx + 8, cy - 8),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, draw_color, 2, cv2.LINE_AA)

        # 5. Bảng OSD chính (Góc trên bên trái)
        osd_h = 138 if counts_by_class else 115
        cv2.rectangle(annotated, (10, 10), (265, osd_h), (20, 20, 20), -1)
        cv2.rectangle(annotated, (10, 10), (265, osd_h), (80, 80, 80), 1)

        cv2.putText(annotated, f"TOTAL: {total_caps}", (20, 42),
                    cv2.FONT_HERSHEY_DUPLEX, 1.0, (0, 255, 255), 2, cv2.LINE_AA)
        cv2.putText(annotated, f"FPS: {fps:.1f} | SRC: {source_type}", (20, 72),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 200, 200), 1, cv2.LINE_AA)

        mqtt_text = "MQTT: ONLINE" if mqtt_connected else "MQTT: OFFLINE"
        mqtt_color = (0, 255, 0) if mqtt_connected else (0, 0, 255)
        cv2.putText(annotated, mqtt_text, (20, 98),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.48, mqtt_color, 1, cv2.LINE_AA)

        if counts_by_class:
            cls_parts = []
            for idx_lbl, (k_cls, v_cls) in enumerate(counts_by_class.items()):
                short_name = "CAP" if k_cls in ("bottle_cap", "cap") else ("PEN" if k_cls in ("pen_cap", "pen") else k_cls.upper())
                cls_parts.append(f"{short_name}:{v_cls}")
            cv2.putText(annotated, " | ".join(cls_parts), (20, 124),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.50, (255, 220, 100), 1, cv2.LINE_AA)

        # 6. Bảng thống kê phân loại màu (Góc trên bên phải)
        if counts_by_color:
            base_colors = ["red", "orange", "yellow", "green", "cyan", "blue",
                           "purple", "pink", "brown", "white", "gray", "black",
                           "multicolor", "unknown"]
            # Luôn hiển thị 3 màu chủ đạo + unknown, các màu còn lại chỉ hiện khi đã đếm được
            display_colors = [c for c in base_colors if counts_by_color.get(c, 0) > 0 or c in ["red", "green", "blue", "unknown"]]
            for c, count in counts_by_color.items():
                if c not in display_colors and count > 0:
                    display_colors.append(c)

            panel_w = 220
            # Giới hạn số dòng để bảng không tràn khỏi khung hình 480px
            if len(display_colors) > 14:
                display_colors = display_colors[:14]
            panel_h = 42 + len(display_colors) * 20
            panel_x = w - panel_w - 10
            cv2.rectangle(annotated, (panel_x, 10), (w - 10, 10 + panel_h), (20, 20, 20), -1)
            cv2.rectangle(annotated, (panel_x, 10), (w - 10, 10 + panel_h), (80, 80, 80), 1)

            cv2.putText(annotated, "COLOR STATS (HSV/AI)", (panel_x + 10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.48, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.line(annotated, (panel_x + 10, 36), (w - 20, 36), (100, 100, 100), 1)

            y_offset = 55
            for c in display_colors:
                cnt = counts_by_color.get(c, 0)
                col = self.get_color_bgr(c)
                name_display = "UNKNOWN" if c == "unknown" else c.upper()
                cv2.putText(annotated, f"{name_display:<10}: {cnt:>2}", (panel_x + 12, y_offset),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.46, col, 1, cv2.LINE_AA)
                y_offset += 20

        return annotated
