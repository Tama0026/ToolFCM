import sys
import os
import subprocess
import importlib.util

# Đảm bảo mã hóa UTF-8 cho console Windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass


def _ensure_dependencies():
    """Tự động kiểm tra và cài đặt thư viện còn thiếu cho người dùng mới."""
    if getattr(sys, "frozen", False):
        return
    required = {
        "customtkinter": "customtkinter>=5.2.0",
        "cv2": "opencv-python>=4.7.0",
        "numpy": "numpy>=1.24.0",
        "PIL": "pillow>=9.5.0",
        "rapidocr_onnxruntime": "rapidocr-onnxruntime>=1.3.0",
        "winocr": "winocr>=0.0.13",
    }
    missing = [pkg for mod, pkg in required.items() if importlib.util.find_spec(mod) is None]
    if not missing:
        return

    print(f"[SETUP] Phát hiện thiếu thư viện: {', '.join(missing)}. Đang tự động cài đặt...")
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", *missing],
            check=False,
        )
    except Exception as e:
        print(f"[SETUP] Không thể tự động cài đặt thư viện: {e}")


_ensure_dependencies()

from app_gui import FCAutoSubApp

if __name__ == "__main__":
    app = FCAutoSubApp()
    app.mainloop()
