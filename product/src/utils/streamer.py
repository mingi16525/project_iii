"""
HTTP MJPEG Video Streamer for Headless/SSH Live View
Cho phép xem trực tiếp luồng camera có nhãn AI từ trình duyệt web.
"""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FrameBuffer:
    def __init__(self):
        self.frame_bytes = None
        self.lock = threading.Lock()
        self.clients = 0

    def add_client(self):
        with self.lock:
            self.clients += 1

    def remove_client(self):
        with self.lock:
            self.clients = max(0, self.clients - 1)

    def update(self, frame_bytes):
        with self.lock:
            self.frame_bytes = frame_bytes

    def get(self):
        with self.lock:
            return self.frame_bytes


frame_buffer = FrameBuffer()


class MJPEGStreamHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ["/", "/stream"]:
            self.send_response(200)
            self.send_header("Age", "0")
            self.send_header("Cache-Control", "no-cache, private")
            self.send_header("Pragma", "no-cache")
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=FRAME")
            self.end_headers()

            frame_buffer.add_client()
            try:
                while True:
                    data = frame_buffer.get()
                    if data is not None:
                        self.wfile.write(b"--FRAME\r\n")
                        self.send_header("Content-Type", "image/jpeg")
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        self.wfile.write(b"\r\n")
                    # Giới hạn ~25 FPS để tiết kiệm CPU và băng thông mạng Wi-Fi
                    threading.Event().wait(0.04)
            except (ConnectionResetError, BrokenPipeError):
                pass
            finally:
                frame_buffer.remove_client()
        else:
            self.send_error(404)
            self.end_headers()

    def log_message(self, format, *args):
        # Tắt in log HTTP request ra màn hình terminal
        return


def start_stream_server(host="0.0.0.0", port=8080):
    """Khởi động MJPEG server đa luồng chạy ngầm ở background thread."""
    server = ThreadingHTTPServer((host, port), MJPEGStreamHandler)
    server.daemon_threads = True
    stream_thread = threading.Thread(target=server.serve_forever, daemon=True)
    stream_thread.start()
    print(f"[Streamer] Server đang lắng nghe tại: http://{host}:{port}/stream")
    return frame_buffer