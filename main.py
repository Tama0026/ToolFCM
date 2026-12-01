import sys
import os

# Đảm bảo mã hóa UTF-8 cho console Windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

from app_gui import FCAutoSubApp

if __name__ == "__main__":
    app = FCAutoSubApp()
    app.mainloop()
