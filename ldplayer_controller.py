import os
import time
import subprocess
import cv2
import numpy as np
from PIL import Image

class LDPlayerController:
    def __init__(self, ld_dir=r"D:\LDPlayer\LDPlayer9", resolution=(1920, 1080)):
        self.ld_dir = ld_dir
        self.target_w, self.target_h = resolution
        self.adb_exe = self._find_adb()
        self.ldconsole_exe = os.path.join(ld_dir, "ldconsole.exe")
        self.device_id = None
        self.is_connected = False
        self.mode = "ADB" # "ADB" hoặc "MOUSE"
        self.window_rect = None

    def _find_adb(self):
        # Ưu tiên ADB trong LDPlayer, sau đó đến PATH
        ld_adb = os.path.join(self.ld_dir, "adb.exe")
        if os.path.exists(ld_adb):
            return ld_adb
        return "adb"

    def connect(self):
        """Thử kết nối qua ADB tới LDPlayer 9"""
        ports_to_try = ["127.0.0.1:5555", "127.0.0.1:5554", "emulator-5554"]
        
        # Kiểm tra devices hiện tại
        try:
            res = subprocess.run([self.adb_exe, "devices"], capture_output=True, text=True, timeout=5)
            lines = res.stdout.strip().split("\n")[1:]
            for line in lines:
                parts = line.split()
                if len(parts) >= 2 and parts[1] == "device":
                    self.device_id = parts[0]
                    self.is_connected = True
                    self.mode = "ADB"
                    return True, f"Đã kết nối qua ADB ({self.device_id})"
        except Exception as e:
            pass

        # Thử kết nối tới các cổng thông dụng
        for port in ports_to_try:
            try:
                subprocess.run([self.adb_exe, "connect", port], capture_output=True, text=True, timeout=3)
            except Exception:
                pass

        # Kiểm tra lại sau khi connect
        try:
            res = subprocess.run([self.adb_exe, "devices"], capture_output=True, text=True, timeout=5)
            lines = res.stdout.strip().split("\n")[1:]
            for line in lines:
                parts = line.split()
                if len(parts) >= 2 and parts[1] == "device":
                    self.device_id = parts[0]
                    self.is_connected = True
                    self.mode = "ADB"
                    return True, f"Đã kết nối thành công tới {self.device_id}"
        except Exception as e:
            pass

        self.is_connected = False
        return False, "Chưa bật ADB trong LDPlayer. Vui lòng vào Cài đặt LDPlayer -> Mục khác -> Gỡ lỗi ADB: chọn 'Mở kết nối cục bộ' và lưu lại!"

    def run_adb_cmd(self, cmd_args, timeout=5):
        if not self.device_id:
            return None
        full_cmd = [self.adb_exe, "-s", self.device_id] + cmd_args
        try:
            res = subprocess.run(full_cmd, capture_output=True, text=True, timeout=timeout)
            return res.stdout
        except Exception as e:
            print("ADB error:", e)
            return None

    def capture_top_bar(self, rows=180):
        """Bắt thanh trạng thái trên cùng trực tiếp từ socket ADB trong RAM (siêu nhanh ~40ms)"""
        if not self.is_connected or not self.device_id:
            return None

        import socket
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(1.5)
            s.connect(('127.0.0.1', 5037))

            cmd_dev = f"host:transport:{self.device_id}"
            s.sendall(f"{len(cmd_dev):04x}{cmd_dev}".encode())
            if s.recv(4).decode() != 'OKAY':
                s.close()
                return None

            cmd_cap = "exec:screencap"
            s.sendall(f"{len(cmd_cap):04x}{cmd_cap}".encode())
            if s.recv(4).decode() != 'OKAY':
                s.close()
                return None

            hdr = s.recv(16)
            if len(hdr) < 16:
                s.close()
                return None

            w = int.from_bytes(hdr[0:4], 'little')
            bytes_needed = rows * w * 4
            chunks = []
            bytes_read = 0
            while bytes_read < bytes_needed:
                chunk = s.recv(min(65536, bytes_needed - bytes_read))
                if not chunk:
                    break
                chunks.append(chunk)
                bytes_read += len(chunk)
            s.close()

            if bytes_read >= bytes_needed:
                raw_top = b''.join(chunks)
                arr = np.frombuffer(raw_top, dtype=np.uint8).reshape((rows, w, 4))
                return cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
        except Exception:
            pass
        return None

    def capture_frame(self):
        """Bắt toàn bộ khung hình trực tiếp từ socket ADB trong RAM (siêu nhanh ~40-60ms)"""
        if not self.is_connected or not self.device_id:
            return None

        import socket
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(2.0)
            s.connect(('127.0.0.1', 5037))

            cmd_dev = f"host:transport:{self.device_id}"
            s.sendall(f"{len(cmd_dev):04x}{cmd_dev}".encode())
            if s.recv(4).decode() != 'OKAY':
                s.close()
                return None

            cmd_cap = "exec:screencap"
            s.sendall(f"{len(cmd_cap):04x}{cmd_cap}".encode())
            if s.recv(4).decode() != 'OKAY':
                s.close()
                return None

            hdr = s.recv(16)
            if len(hdr) < 16:
                s.close()
                return None

            w = int.from_bytes(hdr[0:4], 'little')
            h = int.from_bytes(hdr[4:8], 'little')
            bytes_needed = w * h * 4
            chunks = []
            bytes_read = 0
            while bytes_read < bytes_needed:
                chunk = s.recv(min(262144, bytes_needed - bytes_read))
                if not chunk:
                    break
                chunks.append(chunk)
                bytes_read += len(chunk)
            s.close()

            if bytes_read >= bytes_needed:
                raw = b''.join(chunks)
                arr = np.frombuffer(raw, dtype=np.uint8).reshape((h, w, 4))
                return cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
        except Exception:
            pass
        return None

    def capture_screen(self, save_path="current_screen.png"):
        """Chụp màn hình từ LDPlayer qua ADB hoặc màn hình máy tính"""
        if self.is_connected and self.device_id:
            try:
                full_cmd = [self.adb_exe, "-s", self.device_id, "exec-out", "screencap", "-p"]
                proc = subprocess.run(full_cmd, capture_output=True, timeout=5)
                if proc.returncode == 0 and len(proc.stdout) > 1000:
                    with open(save_path, "wb") as f:
                        f.write(proc.stdout)
                    return True, save_path
            except Exception as e:
                print("Lỗi chụp ADB:", e)
        
        # Nếu chưa có ảnh từ ADB, kiểm tra xem có ảnh mẫu không
        if os.path.exists("sample_squad.png"):
            return True, "sample_squad.png"

        return False, "Không thể chụp màn hình. Hãy bật ADB trên LDPlayer."

    def tap(self, norm_x, norm_y):
        """Click vào tọa độ chuẩn hóa (0.0 -> 1.0)"""
        pixel_x = int(norm_x * self.target_w)
        pixel_y = int(norm_y * self.target_h)

        if self.is_connected and self.device_id:
            cmd = ["shell", "input", "tap", str(pixel_x), str(pixel_y)]
            self.run_adb_cmd(cmd)
            return True

        # Fallback bằng chuột máy tính nếu ở chế độ MOUSE
        try:
            import pyautogui
            # Nếu có tọa độ cửa sổ
            if self.window_rect:
                wx, wy, ww, wh = self.window_rect
                real_x = wx + int(norm_x * ww)
                real_y = wy + int(norm_y * wh)
                pyautogui.click(real_x, real_y)
                return True
        except Exception:
            pass

        return False

    def drag_and_drop(self, from_norm, to_norm, duration_ms=1500):
        """Kéo thả cầu thủ từ tọa độ chuẩn hóa này sang tọa độ khác"""
        x1 = int(from_norm[0] * self.target_w)
        y1 = int(from_norm[1] * self.target_h)
        x2 = int(to_norm[0] * self.target_w)
        y2 = int(to_norm[1] * self.target_h)

        if self.is_connected and self.device_id:
            # ADB swipe hoạt động chuẩn xác như thao tác vuốt kéo ngón tay trên màn hình cảm ứng
            cmd = ["shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), str(duration_ms)]
            self.run_adb_cmd(cmd)
            return True

        # Fallback chuột
        try:
            import pyautogui
            if self.window_rect:
                wx, wy, ww, wh = self.window_rect
                rx1 = wx + int(from_norm[0] * ww)
                ry1 = wy + int(from_norm[1] * wh)
                rx2 = wx + int(to_norm[0] * ww)
                ry2 = wy + int(to_norm[1] * wh)
                pyautogui.moveTo(rx1, ry1)
                pyautogui.dragTo(rx2, ry2, duration=duration_ms/1000.0, button='left')
                return True
        except Exception:
            pass

        return False

    def save_formation(self, save_norm=(0.904, 0.905)):
        """Bấm nút LƯU ở góc dưới bên phải"""
        return self.tap(save_norm[0], save_norm[1])
