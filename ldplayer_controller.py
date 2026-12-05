import os
import sys
import shutil
import socket
import time
import subprocess
import cv2
import numpy as np
from PIL import Image

_CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


class LDPlayerController:
    def __init__(self, ld_dir=None, resolution=(1920, 1080)):
        self.ld_dir = self._find_ld_dir(ld_dir)
        self.target_w, self.target_h = resolution
        self.adb_exe = self._find_adb()
        self.ldconsole_exe = os.path.join(self.ld_dir, "ldconsole.exe") if self.ld_dir else ""
        self.device_id = None
        self.is_connected = False
        self.mode = "ADB"  # "ADB" hoặc "MOUSE"
        self.window_rect = None
        self.last_error = ""

    def _run_cmd(self, cmd, timeout=5, text=True):
        """Chạy lệnh subprocess ẩn hoàn toàn cửa sổ CMD trên Windows (kể cả khi build .exe)."""
        startupinfo = None
        if sys.platform == "win32":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = subprocess.SW_HIDE
        return subprocess.run(
            cmd,
            capture_output=True,
            text=text,
            timeout=timeout,
            creationflags=_CREATE_NO_WINDOW,
            startupinfo=startupinfo,
        )

    def _find_ld_dir(self, preferred_dir=None):
        """Tự động dò thư mục cài đặt LDPlayer trên máy người dùng."""
        candidates = []
        if preferred_dir:
            candidates.append(preferred_dir)

        # 1. Dò từ tiến trình LDPlayer đang chạy (dnplayer.exe / Ld9BoxHeadless.exe)
        if sys.platform == "win32":
            try:
                ps_cmd = (
                    "Get-Process -Name dnplayer,Ld9BoxHeadless -ErrorAction SilentlyContinue "
                    "| Select-Object -ExpandProperty Path"
                )
                res = self._run_cmd(["powershell", "-NoProfile", "-Command", ps_cmd], timeout=3)
                if res.returncode == 0 and res.stdout:
                    for line in res.stdout.splitlines():
                        p = line.strip()
                        if p and os.path.exists(p):
                            candidates.append(os.path.dirname(p))
            except Exception:
                pass

            # 2. Dò từ Windows Registry
            try:
                import winreg
                reg_paths = [
                    (winreg.HKEY_CURRENT_USER, r"Software\leidian\LDPlayer9"),
                    (winreg.HKEY_CURRENT_USER, r"Software\leidian\LDPlayer"),
                    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\leidian\LDPlayer9"),
                    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\leidian\LDPlayer9"),
                ]
                for root, subkey in reg_paths:
                    try:
                        with winreg.OpenKey(root, subkey) as key:
                            for val_name in ("InstallDir", "InstallPath", "Path"):
                                try:
                                    val, _ = winreg.QueryValueEx(key, val_name)
                                    if val and os.path.isdir(val):
                                        candidates.append(val)
                                except FileNotFoundError:
                                    pass
                    except OSError:
                        pass
            except Exception:
                pass

        # 3. Dò các đường dẫn phổ biến trên nhiều ổ đĩa
        sub_dirs = [
            r"LDPlayer\LDPlayer9",
            r"LDPlayer9",
            r"LDPlayer\LDPlayer4.0",
            r"Program Files\LDPlayer\LDPlayer9",
            r"XuanZhi\LDPlayer9",
            r"ChangZhi\LDPlayer9",
        ]
        for drive in ("C:", "D:", "E:", "F:", "G:"):
            for sub in sub_dirs:
                candidates.append(os.path.join(drive + os.sep, sub))

        for path in candidates:
            if path and os.path.isdir(path) and os.path.exists(os.path.join(path, "adb.exe")):
                return path
        return preferred_dir or r"D:\LDPlayer\LDPlayer9"

    def _find_adb(self):
        """Ưu tiên ADB trong LDPlayer, sau đó đến adb trong PATH."""
        if self.ld_dir:
            ld_adb = os.path.join(self.ld_dir, "adb.exe")
            if os.path.exists(ld_adb):
                return ld_adb
        sys_adb = shutil.which("adb")
        if sys_adb:
            return sys_adb
        return "adb"

    def _ensure_adb_server(self):
        """Đảm bảo ADB server đang lắng nghe trên 127.0.0.1:5037."""
        try:
            with socket.create_connection(("127.0.0.1", 5037), timeout=0.5):
                return True
        except OSError:
            pass
        try:
            self._run_cmd([self.adb_exe, "start-server"], timeout=6)
            return True
        except Exception as e:
            self.last_error = f"Không thể khởi chạy ADB ({self.adb_exe}): {e}"
            return False

    def _update_resolution(self):
        """Cập nhật độ phân giải thực tế của LDPlayer để tap/drag chính xác."""
        out = self.run_adb_cmd(["shell", "wm", "size"], timeout=3)
        if not out:
            return
        # Ưu tiên Physical size vì adb input tap trên LDPlayer dùng hệ tọa độ vật lý
        chosen_line = None
        for line in out.splitlines():
            if "Physical size:" in line and "x" in line:
                chosen_line = line
                break
        if not chosen_line:
            for line in out.splitlines():
                if ":" in line and "x" in line:
                    chosen_line = line
                    break
        if chosen_line:
            try:
                size_part = chosen_line.split(":")[-1].strip()
                w_str, h_str = size_part.split("x")
                w, h = int(w_str), int(h_str)
                if w > 0 and h > 0:
                    self.target_w = max(w, h) if self.target_w >= self.target_h else w
                    self.target_h = min(w, h) if self.target_w >= self.target_h else h
            except Exception:
                pass

    def _find_online_device(self):
        res = self._run_cmd([self.adb_exe, "devices"], timeout=5)
        lines = res.stdout.strip().splitlines()[1:]
        for line in lines:
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                return parts[0]
        return None

    def connect(self):
        """Thử kết nối qua ADB tới LDPlayer 9."""
        # Re-detect ADB nếu trước đó chưa tìm thấy file
        if not os.path.exists(self.adb_exe) and shutil.which(self.adb_exe) is None:
            self.ld_dir = self._find_ld_dir(self.ld_dir)
            self.adb_exe = self._find_adb()

        if not self._ensure_adb_server():
            self.is_connected = False
            return False, (
                "Không tìm thấy adb.exe của LDPlayer. Hãy mở LDPlayer trước hoặc cài đặt ADB!"
            )

        # Kiểm tra devices hiện tại
        try:
            dev = self._find_online_device()
            if dev:
                self.device_id = dev
                self.is_connected = True
                self.mode = "ADB"
                self._update_resolution()
                return True, f"Đã kết nối qua ADB ({self.device_id})"
        except Exception as e:
            self.last_error = str(e)

        # Thử kết nối tới các cổng LDPlayer thông dụng (nhiều tab: 5555, 5557, 5559...)
        ports_to_try = [
            "127.0.0.1:5555",
            "127.0.0.1:5554",
            "127.0.0.1:5557",
            "127.0.0.1:5559",
            "127.0.0.1:5561",
            "emulator-5554",
            "emulator-5556",
        ]
        for port in ports_to_try:
            try:
                self._run_cmd([self.adb_exe, "connect", port], timeout=2)
            except Exception:
                pass

        # Kiểm tra lại sau khi connect
        try:
            dev = self._find_online_device()
            if dev:
                self.device_id = dev
                self.is_connected = True
                self.mode = "ADB"
                self._update_resolution()
                return True, f"Đã kết nối thành công tới {self.device_id}"
        except Exception as e:
            self.last_error = str(e)

        self.is_connected = False
        return False, (
            "Chưa bật ADB trong LDPlayer hoặc LDPlayer chưa chạy. "
            "Vào Cài đặt LDPlayer -> Mục khác -> Gỡ lỗi ADB: chọn 'Mở kết nối cục bộ' và khởi động lại LDPlayer!"
        )

    def run_adb_cmd(self, cmd_args, timeout=5):
        if not self.device_id:
            return None
        full_cmd = [self.adb_exe, "-s", self.device_id] + cmd_args
        try:
            res = self._run_cmd(full_cmd, timeout=timeout, text=True)
            return res.stdout
        except Exception as e:
            self.last_error = str(e)
            return None

    @staticmethod
    def _recv_exact(sock, num_bytes):
        """Đọc chính xác num_bytes từ TCP socket."""
        chunks = []
        received = 0
        while received < num_bytes:
            chunk = sock.recv(num_bytes - received)
            if not chunk:
                return None
            chunks.append(chunk)
            received += len(chunk)
        return b"".join(chunks)

    def _adb_socket_screencap(self, rows=None, timeout=2.0):
        """Đọc raw RGBA từ ADB socket 127.0.0.1:5037 (siêu nhanh trong RAM)."""
        if not self.is_connected or not self.device_id:
            return None

        s = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(timeout)
            s.connect(("127.0.0.1", 5037))

            cmd_dev = f"host:transport:{self.device_id}"
            s.sendall(f"{len(cmd_dev):04x}{cmd_dev}".encode())
            status = self._recv_exact(s, 4)
            if status != b"OKAY":
                return None

            cmd_cap = "exec:screencap"
            s.sendall(f"{len(cmd_cap):04x}{cmd_cap}".encode())
            status = self._recv_exact(s, 4)
            if status != b"OKAY":
                return None

            hdr12 = self._recv_exact(s, 12)
            if not hdr12:
                return None

            w = int.from_bytes(hdr12[0:4], "little")
            h = int.from_bytes(hdr12[4:8], "little")
            fmt = int.from_bytes(hdr12[8:12], "little")

            if w <= 0 or h <= 0 or w > 8192 or h > 8192:
                return None

            # Android 8+ (LDPlayer 9) có header 16 bytes (thêm 4 bytes colorspace).
            # Đọc thêm 4 bytes thứ 13..16 nếu hợp lệ.
            extra4 = self._recv_exact(s, 4)
            if extra4 is None:
                return None

            target_rows = min(rows, h) if rows else h
            bytes_needed = target_rows * w * 4
            chunks = []
            bytes_read = 0
            chunk_size = 65536 if rows else 262144
            while bytes_read < bytes_needed:
                chunk = s.recv(min(chunk_size, bytes_needed - bytes_read))
                if not chunk:
                    break
                chunks.append(chunk)
                bytes_read += len(chunk)

            if bytes_read >= bytes_needed:
                self.target_w = w
                if not rows:
                    self.target_h = h
                raw = b"".join(chunks)[:bytes_needed]
                arr = np.frombuffer(raw, dtype=np.uint8).reshape((target_rows, w, 4))
                # Format 1 = RGBA_8888 (chuẩn Android screencap)
                if fmt == 5:  # BGRA_8888 hiếm gặp
                    return cv2.cvtColor(arr, cv2.COLOR_BGRA2BGR)
                return cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
        except Exception as e:
            self.last_error = str(e)
        finally:
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass
        return None

    def _capture_via_adb_exec_out(self):
        """Chụp màn hình qua `adb exec-out screencap -p` và decode trực tiếp trong RAM."""
        if not self.is_connected or not self.device_id:
            return None
        try:
            full_cmd = [self.adb_exe, "-s", self.device_id, "exec-out", "screencap", "-p"]
            proc = self._run_cmd(full_cmd, timeout=6, text=False)
            if proc.returncode != 0 or not proc.stdout or len(proc.stdout) < 1000:
                return None

            data = proc.stdout
            # Khắc phục trường hợp một số bản ADB Windows chuyển \n thành \r\n
            if not data.startswith(b"\x89PNG\r\n\x1a\n") and data.startswith(b"\x89PNG\r\r\n"):
                data = data.replace(b"\r\n", b"\n")

            arr = np.frombuffer(data, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is not None:
                return img

            # Thử lại với replace \r\n -> \n nếu imdecode thất bại
            arr2 = np.frombuffer(data.replace(b"\r\n", b"\n"), dtype=np.uint8)
            return cv2.imdecode(arr2, cv2.IMREAD_COLOR)
        except Exception as e:
            self.last_error = str(e)
            return None

    def _capture_via_adb_pull(self, save_path):
        """Chụp vào bộ nhớ trong LDPlayer rồi pull về máy (tương thích mọi phiên bản ADB)."""
        if not self.is_connected or not self.device_id:
            return None
        remote_path = "/sdcard/__fcm_capture.png"
        try:
            r1 = self._run_cmd([self.adb_exe, "-s", self.device_id, "shell", "screencap", "-p", remote_path], timeout=6)
            if r1.returncode != 0:
                return None
            r2 = self._run_cmd([self.adb_exe, "-s", self.device_id, "pull", remote_path, save_path], timeout=6)
            self._run_cmd([self.adb_exe, "-s", self.device_id, "shell", "rm", "-f", remote_path], timeout=3)
            if r2.returncode == 0 and os.path.exists(save_path):
                img = cv2.imread(save_path)
                if img is not None:
                    return img
        except Exception as e:
            self.last_error = str(e)
        return None

    def _find_ldplayer_hwnd(self):
        """Tìm handle cửa sổ LDPlayer trên Windows để chụp fallback khi chưa có ADB."""
        if sys.platform != "win32":
            return None
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _enum_cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            cls_buf = ctypes.create_unicode_buffer(256)
            title_buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls_buf, 256)
            user32.GetWindowTextW(hwnd, title_buf, 256)
            cls_name = cls_buf.value
            title = title_buf.value
            if cls_name == "LDPlayerMainFrame" or "LDPlayer" in title:
                rect = wintypes.RECT()
                user32.GetClientRect(hwnd, ctypes.byref(rect))
                if rect.right >= 400 and rect.bottom >= 300:
                    found.append((hwnd, cls_name == "LDPlayerMainFrame", rect.right * rect.bottom))
            return True

        user32.EnumWindows(_enum_cb, 0)
        if not found:
            return None
        found.sort(key=lambda x: (x[1], x[2]), reverse=True)
        return found[0][0]

    def _capture_window_win32(self):
        """Chụp trực tiếp cửa sổ LDPlayer bằng Win32 PrintWindow / ImageGrab."""
        if sys.platform != "win32":
            return None
        hwnd = self._find_ldplayer_hwnd()
        if not hwnd:
            return None

        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32

        rect = wintypes.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
            return None
        w = rect.right - rect.left
        h = rect.bottom - rect.top
        if w < 200 or h < 200:
            return None

        # Cập nhật window_rect cho chế độ MOUSE fallback
        pt = wintypes.POINT(0, 0)
        user32.ClientToScreen(hwnd, ctypes.byref(pt))
        self.window_rect = (pt.x, pt.y, w, h)

        # Thử PrintWindow (PW_CLIENTONLY | PW_RENDERFULLCONTENT = 3)
        hwnd_dc = user32.GetDC(hwnd)
        mem_dc = gdi32.CreateCompatibleDC(hwnd_dc)
        bmp = gdi32.CreateCompatibleBitmap(hwnd_dc, w, h)
        old_bmp = gdi32.SelectObject(mem_dc, bmp)
        img = None
        try:
            ok = user32.PrintWindow(hwnd, mem_dc, 3)
            if ok:
                class BITMAPINFOHEADER(ctypes.Structure):
                    _fields_ = [
                        ("biSize", wintypes.DWORD),
                        ("biWidth", wintypes.LONG),
                        ("biHeight", wintypes.LONG),
                        ("biPlanes", wintypes.WORD),
                        ("biBitCount", wintypes.WORD),
                        ("biCompression", wintypes.DWORD),
                        ("biSizeImage", wintypes.DWORD),
                        ("biXPelsPerMeter", wintypes.LONG),
                        ("biYPelsPerMeter", wintypes.LONG),
                        ("biClrUsed", wintypes.DWORD),
                        ("biClrImportant", wintypes.DWORD),
                    ]

                bmi = BITMAPINFOHEADER()
                bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
                bmi.biWidth = w
                bmi.biHeight = -h  # top-down
                bmi.biPlanes = 1
                bmi.biBitCount = 32
                bmi.biCompression = 0  # BI_RGB

                buf = ctypes.create_string_buffer(w * h * 4)
                bits = gdi32.GetDIBits(mem_dc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
                if bits == h:
                    arr = np.frombuffer(buf, dtype=np.uint8).reshape((h, w, 4))
                    bgr = cv2.cvtColor(arr, cv2.COLOR_BGRA2BGR)
                    # Kiểm tra ảnh không bị đen hoàn toàn (do DirectX/OpenGL hardware overlay)
                    if np.mean(bgr) > 2.0:
                        img = bgr
        finally:
            gdi32.SelectObject(mem_dc, old_bmp)
            gdi32.DeleteObject(bmp)
            gdi32.DeleteDC(mem_dc)
            user32.ReleaseDC(hwnd, hwnd_dc)

        if img is not None:
            return img

        # Fallback cuối: ImageGrab vùng client của cửa sổ LDPlayer
        try:
            from PIL import ImageGrab
            pil_grab = ImageGrab.grab(bbox=(pt.x, pt.y, pt.x + w, pt.y + h))
            return cv2.cvtColor(np.array(pil_grab), cv2.COLOR_RGB2BGR)
        except Exception as e:
            self.last_error = str(e)
            return None

    def capture_top_bar(self, rows=180):
        """Bắt thanh trạng thái trên cùng trực tiếp từ socket ADB trong RAM (siêu nhanh ~40ms)."""
        if self.is_connected and self.device_id:
            img = self._adb_socket_screencap(rows=rows, timeout=1.5)
            if img is not None:
                return img

            # Fallback sang exec-out nếu socket raw screencap lỗi
            full = self._capture_via_adb_exec_out()
            if full is not None:
                return full[:min(rows, full.shape[0]), :]

        # Fallback Win32 nếu ADB mất kết nối tạm thời nhưng cửa sổ LDPlayer đang mở
        win_img = self._capture_window_win32()
        if win_img is not None:
            return win_img[:min(rows, win_img.shape[0]), :]

        return None

    def capture_frame(self):
        """Bắt toàn bộ khung hình trực tiếp từ socket ADB trong RAM (siêu nhanh ~40-60ms)."""
        if self.is_connected and self.device_id:
            img = self._adb_socket_screencap(rows=None, timeout=2.5)
            if img is not None:
                return img

            img = self._capture_via_adb_exec_out()
            if img is not None:
                return img

        return self._capture_window_win32()

    def capture_screen(self, save_path="current_screen.png"):
        """Chụp màn hình từ LDPlayer qua nhiều lớp fallback (ADB Socket -> exec-out -> pull -> Win32)."""
        if not self.is_connected or not self.device_id:
            self.connect()

        # 1. Thử qua ADB Socket RAM (nhanh & không lỗi CRLF)
        if self.is_connected and self.device_id:
            frame = self._adb_socket_screencap(rows=None, timeout=3.0)
            if frame is not None and cv2.imwrite(save_path, frame):
                return True, save_path

            # 2. Thử qua adb exec-out screencap -p
            frame = self._capture_via_adb_exec_out()
            if frame is not None and cv2.imwrite(save_path, frame):
                return True, save_path

            # 3. Thử qua adb shell screencap + adb pull
            frame = self._capture_via_adb_pull(save_path)
            if frame is not None:
                return True, save_path

        # 4. Fallback: Chụp trực tiếp cửa sổ LDPlayer trên Windows
        frame = self._capture_window_win32()
        if frame is not None and cv2.imwrite(save_path, frame):
            return True, save_path

        detail = f" ({self.last_error})" if self.last_error else ""
        return False, (
            "Không thể chụp màn hình từ LDPlayer. "
            "Hãy đảm bảo LDPlayer đang mở và đã bật 'Gỡ lỗi ADB -> Mở kết nối cục bộ'" + detail
        )

    def tap(self, norm_x, norm_y):
        """Click vào tọa độ chuẩn hóa (0.0 -> 1.0)."""
        pixel_x = int(norm_x * self.target_w)
        pixel_y = int(norm_y * self.target_h)

        if self.is_connected and self.device_id:
            cmd = ["shell", "input", "tap", str(pixel_x), str(pixel_y)]
            self.run_adb_cmd(cmd)
            return True

        # Fallback bằng chuột máy tính nếu ở chế độ MOUSE
        try:
            import pyautogui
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
        """Kéo thả cầu thủ từ tọa độ chuẩn hóa này sang tọa độ khác."""
        x1 = int(from_norm[0] * self.target_w)
        y1 = int(from_norm[1] * self.target_h)
        x2 = int(to_norm[0] * self.target_w)
        y2 = int(to_norm[1] * self.target_h)

        if self.is_connected and self.device_id:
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
                pyautogui.dragTo(rx2, ry2, duration=duration_ms / 1000.0, button="left")
                return True
        except Exception:
            pass

        return False

    def save_formation(self, save_norm=(0.904, 0.905)):
        """Bấm nút LƯU ở góc dưới bên phải."""
        return self.tap(save_norm[0], save_norm[1])

    def get_foreground_package(self):
        """Lấy package name của ứng dụng đang chạy ở foreground trên LDPlayer."""
        if not self.is_connected or not self.device_id:
            return None
        out = self.run_adb_cmd(["shell", "dumpsys", "window", "windows"], timeout=4)
        if not out:
            return None
        import re
        for line in out.splitlines():
            if "mCurrentFocus" in line or "mFocusedApp" in line:
                m = re.search(r"([a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)+)/", line)
                if m:
                    pkg = m.group(1)
                    if "launcher" not in pkg.lower() and "systemui" not in pkg.lower():
                        return pkg
        return None

    def find_fc_mobile_package(self):
        """Tự động tìm package name của FC Mobile VN / FC Mobile đã cài trên LDPlayer."""
        fg = self.get_foreground_package()
        if fg and any(k in fg.lower() for k in ("fcm", "fifa", "ea.", "garena", "nexon", "football")):
            return fg

        out = self.run_adb_cmd(["shell", "pm", "list", "packages"], timeout=5)
        if out:
            pkgs = [ln.replace("package:", "").strip() for ln in out.splitlines() if ln.strip()]
            priority_keys = ("fcmvn", "fcm", "fifamobile", "fifa", "ea.gp")
            for key in priority_keys:
                for p in pkgs:
                    if key in p.lower():
                        return p
        return fg or "com.garena.game.fcmvn"

    def restart_app(self, package_name=None):
        """Tắt hẳn ứng dụng FC Mobile (tương đương đóng tab) rồi mở lại từ đầu."""
        if not self.is_connected or not self.device_id:
            return False, "Chưa kết nối ADB."
        pkg = package_name or self.find_fc_mobile_package()
        self.run_adb_cmd(["shell", "am", "force-stop", pkg], timeout=5)
        time.sleep(1.5)
        out = self.run_adb_cmd(
            ["shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"],
            timeout=6,
        )
        if out and "Events injected: 1" in out:
            return True, f"Đã khởi động lại {pkg}"
        # Fallback: thử resolve launcher activity rồi start
        act = self.run_adb_cmd(
            ["shell", "cmd", "package", "resolve-activity", "--brief", pkg],
            timeout=4,
        )
        if act:
            lines = [ln.strip() for ln in act.splitlines() if "/" in ln]
            if lines:
                self.run_adb_cmd(["shell", "am", "start", "-n", lines[-1]], timeout=5)
                return True, f"Đã khởi động lại {pkg}"
        return False, f"Không thể tự mở lại {pkg}"

    def get_ldplayer_resolution(self):
        """
        Đọc độ phân giải đang cài đặt trên LDPlayer qua ldconsole.exe list2
        (hoặc fallback qua ADB wm size). Trả về dict {width, height, dpi, index, source}.
        """
        if not self.ldconsole_exe or not os.path.exists(self.ldconsole_exe):
            self.ld_dir = self._find_ld_dir(self.ld_dir)
            self.ldconsole_exe = os.path.join(self.ld_dir, "ldconsole.exe") if self.ld_dir else ""

        if self.ldconsole_exe and os.path.exists(self.ldconsole_exe):
            try:
                res = self._run_cmd([self.ldconsole_exe, "list2"], timeout=5)
                if res.returncode == 0 and res.stdout:
                    lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
                    chosen = None
                    for ln in lines:
                        parts = ln.split(",")
                        if len(parts) >= 10:
                            if parts[4] == "1":  # Đang chạy
                                chosen = parts
                                break
                            if chosen is None:
                                chosen = parts
                    if chosen:
                        w, h, dpi = int(chosen[7]), int(chosen[8]), int(chosen[9])
                        if w > 0 and h > 0:
                            self.target_w, self.target_h = w, h
                            return {
                                "width": w,
                                "height": h,
                                "dpi": dpi,
                                "index": chosen[0],
                                "source": "ldconsole",
                            }
            except Exception:
                pass

        if self.is_connected and self.device_id:
            self._update_resolution()
            return {
                "width": self.target_w,
                "height": self.target_h,
                "dpi": 280,
                "index": "0",
                "source": "adb",
            }

        return {
            "width": self.target_w,
            "height": self.target_h,
            "dpi": 280,
            "index": "0",
            "source": "default",
        }

    def set_ldplayer_resolution(self, width=1920, height=1080, dpi=280, reboot=False):
        """
        Tự động chỉnh độ phân giải LDPlayer thông qua ldconsole.exe (lưu vĩnh viễn)
        và hỗ trợ khởi động lại LDPlayer để áp dụng ngay.
        """
        if not self.ldconsole_exe or not os.path.exists(self.ldconsole_exe):
            self.ld_dir = self._find_ld_dir(self.ld_dir)
            self.ldconsole_exe = os.path.join(self.ld_dir, "ldconsole.exe") if self.ld_dir else ""

        if not os.path.exists(self.ldconsole_exe):
            # Fallback tạm thời qua ADB nếu không tìm thấy ldconsole.exe
            if self.is_connected and self.device_id:
                self.run_adb_cmd(["shell", "wm", "size", f"{width}x{height}"], timeout=4)
                self.target_w, self.target_h = width, height
                return True, f"Đã chỉnh tạm thời qua ADB wm size {width}x{height} (không tìm thấy ldconsole.exe)."
            return False, "Không tìm thấy ldconsole.exe của LDPlayer để chỉnh độ phân giải."

        target_index = "0"
        already_match = False
        try:
            res = self._run_cmd([self.ldconsole_exe, "list2"], timeout=5)
            if res.returncode == 0 and res.stdout:
                lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
                # Ưu tiên instance đang chạy (cột in_android == '1')
                chosen = None
                for ln in lines:
                    parts = ln.split(",")
                    if len(parts) >= 10:
                        if parts[4] == "1":
                            chosen = parts
                            break
                        if chosen is None:
                            chosen = parts
                if chosen:
                    target_index = chosen[0]
                    cur_w, cur_h = int(chosen[7]), int(chosen[8])
                    if cur_w == width and cur_h == height:
                        already_match = True
        except Exception:
            pass

        if already_match:
            self.target_w, self.target_h = width, height
            return True, f"LDPlayer (index {target_index}) đã ở sẵn độ phân giải {width}x{height}."

        try:
            self._run_cmd(
                [
                    self.ldconsole_exe,
                    "modify",
                    "--index",
                    target_index,
                    "--resolution",
                    f"{width},{height},{dpi}",
                ],
                timeout=6,
            )
            if reboot:
                self._run_cmd([self.ldconsole_exe, "reboot", "--index", target_index], timeout=6)
                self.is_connected = False
                return True, (
                    f"Đã đặt độ phân giải {width}x{height} cho LDPlayer (index {target_index}) "
                    "và đang khởi động lại LDPlayer để áp dụng..."
                )
            return True, (
                f"Đã lưu cấu hình {width}x{height} cho LDPlayer (index {target_index}). "
                "Hãy khởi động lại LDPlayer để áp dụng độ phân giải mới!"
            )
        except Exception as e:
            return False, f"Lỗi khi chỉnh độ phân giải LDPlayer: {e}"
