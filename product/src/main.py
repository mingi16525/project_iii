"""
Main Application Entrypoint for Edge AI Bottle Cap Counter
Project III - Hệ Thống Edge AI Đếm Nắp Chai Trên Băng Chuyền Mini
Tương thích triển khai bo mạch Arduino Qualcomm Linux & Kiểm thử linh hoạt.
"""

import os
import sys
import math
import time
import signal
import argparse
import yaml
import cv2

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Import các module lõi từ package src
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.core.camera import CameraReader
from src.core.detector import ObjectDetector
from src.core.tracker import CentroidTracker
from src.core.counter import LineCounter
from src.core.color_analyzer import ColorAnalyzer
from src.comms.mqtt_client import MqttPublisher
from src.utils.visualizer import Visualizer
from src.utils.streamer import start_stream_server
from src.utils.profiler import StageProfiler


def load_config(config_path="config/config.yaml"):
    """Nạp file cấu hình YAML."""
    if not os.path.exists(config_path):
        print(f"[Main Warning] Không tìm thấy '{config_path}', sử dụng cấu hình mặc định.")
        return {}
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def main():
    parser = argparse.ArgumentParser(description="Edge AI Counter (ver-1.1: bottle_cap & pen_cap)")
    parser.add_argument("--config", default="config/config.yaml", help="Đường dẫn file cấu hình YAML")
    parser.add_argument("--source", default=None, help="Ghi đè nguồn video: index webcam (0, 1), URL stream, hoặc file video")
    parser.add_argument("--show", action="store_true", help="Bật cửa sổ hiển thị OpenCV trực tiếp (dùng khi test trên PC)")
    parser.add_argument("--no-mqtt", action="store_true", help="Tắt kết nối MQTT khi chạy thử độc lập")
    args = parser.parse_args()

    print("=" * 65)
    print("  EDGE AI BOTTLE CAP & PEN CAP COUNTER - PROJECT III (ver-1.1)")
    print("  Phân loại 2 đối tượng & màu sắc (>=70%) + Unknown Color")
    print("=" * 65)

    # 1. Đọc cấu hình
    cfg = load_config(args.config)

    dev_cfg = cfg.get("device", {})
    cam_cfg = cfg.get("camera", {})
    model_cfg = cfg.get("model", {})
    counter_cfg = cfg.get("counter", {})
    color_cfg = cfg.get("color", {})
    mqtt_cfg = cfg.get("mqtt", {})
    disp_cfg = cfg.get("display", {})
    prof_cfg = cfg.get("profiling", {})
    stream_cfg = cfg.get("stream", {})

    # 2. Xử lý nguồn video đầu vào (Webcam USB / Stream LAN / Video mô phỏng)
    source_type = cam_cfg.get("type", "webcam").lower()
    camera_index = cam_cfg.get("index", 0)
    stream_url = cam_cfg.get("stream_url", "")
    video_file = cam_cfg.get("video_file", "simulation/conveyor_simulation.mp4")

    if args.source is not None:
        src_val = str(args.source).strip()
        if src_val.startswith(("http://", "https://", "rtsp://")):
            source_type = "stream"
            stream_url = src_val
        elif src_val.isdigit():
            source_type = "webcam"
            camera_index = int(src_val)
        elif src_val.startswith("/dev/video"):
            source_type = "webcam"
            camera_index = src_val
        else:
            source_type = "video"
            video_file = src_val

    if source_type == "video" and not os.path.exists(video_file):
        print(f"[Notice] Chưa có file video '{video_file}', tự động sinh video mô phỏng...")
        try:
            from simulation.generate_synthetic_video import generate_simulation_video
            generate_simulation_video(video_file)
        except Exception as e:
            print(f"[Warning] Không thể tự động sinh video: {e}")

    camera = CameraReader(
        source_type=source_type,
        camera_index=camera_index,
        video_path=video_file,
        stream_url=stream_url,
        width=cam_cfg.get("width", 640),
        height=cam_cfg.get("height", 480),
        fps=cam_cfg.get("fps", 15),
        buffer_size=cam_cfg.get("buffer_size", 1),
        loop_video=True,
        threaded=cam_cfg.get("threaded_capture", True),
        fourcc=cam_cfg.get("fourcc", "MJPG")
    )

    detector = ObjectDetector(
        model_path=model_cfg.get("path", "models/yolov8n_cap.tflite"),
        input_size=tuple(model_cfg.get("input_size", [320, 320])),
        confidence_threshold=model_cfg.get("confidence_threshold", 0.50),
        iou_threshold=model_cfg.get("iou_threshold", 0.45),
        runtime=model_cfg.get("runtime", "auto")
    )

    class_labels = [str(lbl).lower() for lbl in model_cfg.get("labels", ["bottle_cap", "pen_cap"])]
    color_target_classes = {str(c).lower() for c in color_cfg.get("target_classes", class_labels)}

    color_analyzer = ColorAnalyzer(
        target_colors=color_cfg.get("trained_colors", ["red", "blue", "green", "yellow", "white"]),
        confidence_threshold=color_cfg.get("confidence_threshold", 0.70)
    )

    detect_interval = max(1, int(model_cfg.get("detect_interval", 1)))
    max_disappeared_detects = max(2, math.ceil(counter_cfg.get("max_disappeared_frames", 10) / detect_interval))
    tracker = CentroidTracker(
        max_disappeared=max_disappeared_detects,
        max_distance=counter_cfg.get("max_track_distance", 60),
        match_by_class=counter_cfg.get("match_by_class", True)
    )

    counter = LineCounter(
        line_y=counter_cfg.get("line_y", 240),
        buffer_zone=counter_cfg.get("buffer_zone", 25),
        direction=counter_cfg.get("direction", "down"),
        tracked_colors=color_cfg.get("trained_colors"),
        class_labels=class_labels
    )

    visualizer = Visualizer(
        line_y=counter_cfg.get("line_y", 240),
        buffer_zone=counter_cfg.get("buffer_zone", 25)
    )

    # 3. Khởi tạo MQTT Publisher
    mqtt_publisher = None
    if mqtt_cfg.get("enabled", True) and not args.no_mqtt:
        mqtt_publisher = MqttPublisher(
            device_id=dev_cfg.get("id", "arduino_lab_node"),
            broker=mqtt_cfg.get("broker", "localhost"),
            port=mqtt_cfg.get("port", 1883),
            topic=mqtt_cfg.get("topic", "lab/conveyor/counter"),
            qos=mqtt_cfg.get("qos", 0)
        )
        mqtt_publisher.start()

    # 4. Mở kết nối Camera / Nguồn dữ liệu
    if not camera.open():
        print(f"[Main Fatal Error] Không thể mở nguồn dữ liệu video ({source_type.upper()}). Thoát chương trình.")
        if mqtt_publisher:
            mqtt_publisher.stop()
        sys.exit(1)



    # Khởi động web streamer cho phép xem qua trình duyệt khi dùng SSH
    stream_enabled = stream_cfg.get("enabled", True)
    stream_port = int(stream_cfg.get("port", 8080))
    stream_max_fps = float(stream_cfg.get("max_fps", 10))
    stream_jpeg_quality = int(stream_cfg.get("jpeg_quality", 70))
    stream_min_interval = (1.0 / stream_max_fps) if stream_max_fps > 0 else 0.0
    last_stream_time = 0.0
    stream_buffer = start_stream_server(host="0.0.0.0", port=stream_port) if stream_enabled else None
    # Đăng ký bắt tín hiệu ngắt an toàn (Ctrl+C)
    running = True

    def signal_handler(sig, frame):
        nonlocal running
        print("\n[Main] Nhận tín hiệu dừng từ người dùng...")
        running = False

    signal.signal(signal.SIGINT, signal_handler)

    print("\n[Main] Hệ thống bắt đầu vận hành! Nhấn 'q' để dừng, 'r' để reset, 'SPACE' để tạm dừng.")
    heartbeat_interval = mqtt_cfg.get("heartbeat_interval", 2.0)
    last_heartbeat_time = time.time()

    frame_count = 0
    frame_idx = 0
    fps_start_time = time.time()
    current_fps = 0.0
    paused = False
    # Giữ nguyên kết quả của lần suy luận gần nhất để dùng lại ở các frame bỏ qua detect
    raw_detections = []
    detections = []
    object_colors = {}

    show_window = True if args.show else disp_cfg.get("show_window", False)
    window_name = disp_cfg.get("window_name", "Edge AI Bottle Cap Counter")
    profiler = StageProfiler(
        enabled=prof_cfg.get("enabled", False),
        report_every=prof_cfg.get("report_every", 150)
    )

    # Tự động chuyển sang Headless mode nếu đang chạy qua SSH hoặc không có màn hình X11/Wayland
    if show_window and sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        print("[Display] Không phát hiện màn hình X11/Wayland (chạy qua SSH). Tự động kích hoạt Headless Mode...")
        show_window = False

    try:
        while running:
            if not paused:
                profiler.begin_frame()
                # Bước 1: Đọc frame từ nguồn
                ret, frame = camera.read_frame()
                if not ret or frame is None:
                    time.sleep(0.01)
                    continue
                profiler.mark("read")

                frame_count += 1
                frame_idx += 1
                if frame_count % 10 == 0:
                    elapsed = time.time() - fps_start_time
                    current_fps = 10.0 / elapsed if elapsed > 0 else 0.0
                    fps_start_time = time.time()

                # Bước 2: Suy luận nhận diện AI (chạy theo chu kỳ detect_interval để tối ưu FPS)
                is_detect_frame = (frame_count - 1) % detect_interval == 0
                if is_detect_frame:
                    raw_detections = detector.detect(frame)
                    if detector.last_timings:
                        for k_t, v_t in detector.last_timings.items():
                            profiler.add(k_t, v_t)
                    else:
                        profiler.mark("detect")

                    # Bước 2b: Phân loại màu sắc cho từng vật thể thuộc target_classes (chỉ ở frame detect)
                    t_c0 = time.perf_counter()
                    detections = []
                    for box in raw_detections:
                        cls_id = int(box[5]) if len(box) >= 6 else 0
                        cls_name = class_labels[cls_id] if 0 <= cls_id < len(class_labels) else f"class_{cls_id}"
                        if cls_name in color_target_classes:
                            c_name, c_conf = color_analyzer.classify_color(frame, box)
                        else:
                            c_name, c_conf = ("n/a", 1.0)
                        detections.append(list(box) + [c_name, c_conf])
                    profiler.add("color", (time.perf_counter() - t_c0) * 1000.0)

                    # Reset mốc profiler trước tracking
                    profiler._last_mark = time.perf_counter()

                    # Bước 3: Cập nhật tracker với frame_idx thực tế
                    tracked_objects = tracker.update(detections, frame_idx)

                    # Ánh xạ màu sắc trực tiếp qua det_index, cache cho các frame bỏ qua detect
                    new_colors = {}
                    for obj_id in tracked_objects:
                        det_idx = tracker.get_det_index(obj_id)
                        if det_idx is not None and det_idx < len(detections):
                            det = detections[det_idx]
                            new_colors[obj_id] = (det[6], det[7])
                        elif obj_id in object_colors:
                            new_colors[obj_id] = object_colors[obj_id]
                        else:
                            new_colors[obj_id] = ("unknown", 0.0)
                    object_colors = new_colors
                    profiler.mark("track")

                    # Bước 4: Kiểm tra logic cắt vạch ảo và thống kê số lượng theo màu
                    total_caps, counts_by_color, just_counted = counter.update(
                        tracked_objects, tracker, object_colors
                    )
                    profiler.mark("count")
                else:
                    # Frame bỏ qua detect: dự đoán vị trí để vẽ mượt, không gọi counter.update
                    tracked_objects = tracker.predict(frame_idx)
                    profiler.mark("track")
                    total_caps = counter.total_caps
                    counts_by_color = counter.counts_by_color
                    just_counted = False
                    profiler.mark("count")

                # Bước 5: Truyền thông MQTT
                now = time.time()
                if mqtt_publisher:
                    if just_counted:
                        mqtt_publisher.publish_count(
                            total_caps, current_fps, status="running",
                            counts_by_color=counts_by_color,
                            counts_by_class=counter.counts_by_class
                        )
                    elif now - last_heartbeat_time >= heartbeat_interval:
                        mqtt_publisher.publish_count(
                            total_caps, current_fps, status="running",
                            counts_by_color=counts_by_color,
                            counts_by_class=counter.counts_by_class
                        )
                        last_heartbeat_time = now
                profiler.mark("mqtt")

                # Bước 6: Hiển thị trực quan (chỉ render/encode khi có client xem stream hoặc bật cửa sổ)
                need_stream = (
                    stream_buffer is not None
                    and stream_buffer.clients > 0
                    and (now - last_stream_time >= stream_min_interval)
                )
                if show_window or need_stream:
                    is_mqtt_online = mqtt_publisher.is_connected if mqtt_publisher else False
                    annotated_frame = visualizer.render(
                        frame, detections, tracked_objects, total_caps,
                        current_fps, counts_by_color=counts_by_color,
                        source_type=source_type.upper(),
                        just_counted=just_counted, mqtt_connected=is_mqtt_online,
                        object_colors=object_colors,
                        counts_by_class=counter.counts_by_class,
                        class_labels=class_labels
                    )
                    profiler.mark("render")

                    if need_stream:
                        ret_enc, jpeg_data = cv2.imencode(
                            '.jpg', annotated_frame, [int(cv2.IMWRITE_JPEG_QUALITY), stream_jpeg_quality]
                        )
                        if ret_enc:
                            stream_buffer.update(jpeg_data.tobytes())
                            last_stream_time = now
                        profiler.mark("encode")

                    if show_window:
                        cv2.imshow(window_name, annotated_frame)
                if not show_window:
                    # Chế độ Headless: in log tóm tắt ra console mỗi 15 frame
                    if frame_count % 15 == 0:
                        cls_summary = " ".join([
                            f"{('BOTTLE' if k in ('bottle_cap', 'cap') else ('PEN' if k in ('pen_cap', 'pen') else k.upper()))}:{v}"
                            for k, v in counter.counts_by_class.items()
                        ])
                        summary = " ".join([f"{k.upper()}:{v}" for k, v in counts_by_color.items() if v > 0])
                        print(f"[STATUS] Count: {total_caps} [{cls_summary}] ({summary}) | FPS: {current_fps:.1f} | Detections: {len(detections)}")
                profiler.end_frame()
            if show_window:
                key = cv2.waitKey(20 if not paused else 50) & 0xFF
                if key == ord('q'):
                    print("[Main] Nhận lệnh thoát từ bàn phím.")
                    break
                elif key == ord('r'):
                    counter.reset()
                    if mqtt_publisher:
                        mqtt_publisher.publish_count(0, current_fps, status="reset")
                elif key == ord(' '):
                    paused = not paused
                    print(f"[Main State] {'TẠM DỪNG' if paused else 'TIẾP TỤC'}")

    except Exception as e:
        print(f"[Main Error] Đã xảy ra ngoại lệ: {e}")

    finally:
        print("\n[Main] Đang dọn dẹp và giải phóng tài nguyên...")
        camera.release()
        if mqtt_publisher:
            mqtt_publisher.stop()
        if show_window:
            cv2.destroyAllWindows()
        print(f"[Main] Kết thúc. Tổng số nắp chai: {counter.total_caps} nắp.")


if __name__ == "__main__":
    main()
