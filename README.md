# FC Mobile Auto-Sub Pro (Dành cho LDPlayer 9)

Công cụ tự động thay người trong FC Mobile trên giả lập LDPlayer 9 theo kịch bản thời gian (phút trận đấu).

---

## 🌟 Tính năng chính:
1. **Tự động nhận diện đội hình**: Đọc ảnh chụp màn hình đội hình (hoặc chụp trực tiếp từ LDPlayer), tự động định vị 11 vị trí chính thức trên sân và các ô ghế dự bị.
2. **Kịch bản thay người linh hoạt**: Cài đặt thay người theo phút mong muốn (VD: Phút 60, Phút 75), chọn cầu thủ dự bị và vị trí cầu thủ chính thức cần thay.
3. **Thao tác kéo thả tự động (Drag & Drop)**: Thực hiện chuẩn xác thao tác vuốt kéo thẻ dự bị vào sân, bấm nút **LƯU** và tiếp tục trận đấu.
4. **Nút Thử Nghiệm Ngay**: Cho phép bấm thử nghiệm thao tác kéo thả trên giả lập ngay lập tức để kiểm tra tọa độ.
5. **Giao diện Desktop hiện đại**: Tối ưu, trực quan, có nhật ký hoạt động thời gian thực (Live Logs).

---

## 🚀 Hướng dẫn khởi động:
Bạn chỉ cần **nhấp đúp chuột vào file `run_tool.bat`** trong thư mục `D:\ToolFCM` để mở phần mềm.

Hoặc mở PowerShell / CMD tại thư mục này và gõ:
```bash
python main.py
```

---

## ⚙️ Cài đặt LDPlayer 9 để kết nối tối ưu (Khuyên dùng):
Để phần mềm điều khiển ngầm mượt mà và chính xác nhất mà không chiếm chuột máy tính của bạn:
1. Trên LDPlayer 9, nhấn vào biểu tượng **Cài đặt** (Bánh răng ở góc trên bên phải giả lập).
2. Chọn tab **Mục khác** (Other settings).
3. Tại dòng **Gỡ lỗi ADB (ADB debugging)**, chọn **Mở kết nối cục bộ (Open local connection)**.
4. Nhấn **Lưu cài đặt** và khởi động lại LDPlayer.
5. Trên phần mềm Auto-Sub, đèn trạng thái sẽ chuyển sang màu xanh: `🟢 Đã kết nối qua ADB`.
