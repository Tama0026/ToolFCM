# FC Mobile Auto-Sub Pro (Dành cho LDPlayer 9)

Công cụ hỗ trợ tự động thay người, đổi chiến thuật theo tỉ số và khôi phục khi kẹt tìm trận cho **FC Mobile** trên giả lập **LDPlayer 9**.

---

## 🌟 Tính năng chính

1. **Nhận diện đội hình tự động**: Chụp trực tiếp màn hình từ LDPlayer 9 (hoặc chọn ảnh đội hình có sẵn) để định vị 11 cầu thủ trên sân và các vị trí dự bị.
2. **Thay người tự động theo phút**:
   - Lên kịch bản thay người theo phút mong muốn (thêm từng lượt hoặc **Thay người hàng loạt** trong cùng một thời điểm).
   - Thao tác chuẩn: mở bảng đội hình (`[ ↩ ]`), kéo thả cầu thủ với độ trễ ổn định (`1500ms`), và bấm **LƯU**.
   - Hỗ trợ nút **Thử Nghiệm** để kiểm tra thao tác kéo thả ngay trên giả lập.
3. **Tự động đổi chiến thuật theo tỉ số**: Tùy chỉnh chiến thuật riêng khi đội đang **Thua**, **Hòa**, hoặc **Thắng** kèm mốc phút kích hoạt.
4. **Tự động khôi phục khi kẹt tìm trận**: Khi chờ quá 5 phút không thấy bảng tỉ số, tool tự khởi động lại FC Mobile và điều hướng quay lại chế độ Đấu Giả Lập.
5. **Theo dõi & thống kê trực tiếp**: Hiển thị phút trận đấu, tỉ số, trạng thái trận, thống kê Thắng / Hòa / Thua trong phiên và nhật ký hoạt động thời gian thực.

---

## ⚙️ Cài đặt LDPlayer 9 (Bắt buộc)

Để phần mềm kết nối và điều khiển ngầm chính xác qua ADB:

1. Mở **LDPlayer 9** ➔ nhấn vào biểu tượng **Cài đặt** (bánh răng góc trên bên phải).
2. Chọn tab **Mục khác** (Other settings).
3. Tại mục **Gỡ lỗi ADB (ADB debugging)**, chọn **Mở kết nối cục bộ (Open local connection)**.
4. Nhấn **Lưu cài đặt** và khởi động lại LDPlayer 9.
5. Khi mở tool, bấm làm mới kết nối nếu cần để trạng thái chuyển sang `🟢 Đã kết nối qua ADB`.

---

## 🚀 Cách sử dụng

### Cách 1: Chạy bằng file `.exe` (Không cần cài Python)
- Chạy trực tiếp file `dist/FC_Mobile_AutoSub.exe`.
- **Gửi sang máy khác**: Chỉ cần gửi file `FC_Mobile_AutoSub.exe` sang máy **Windows 10/11 64-bit** khác là chạy được (không cần cài Python hay thư viện).
  - Máy nhận vẫn phải cài sẵn **LDPlayer 9** và bật **Gỡ lỗi ADB** như hướng dẫn ở trên.
  - Nếu muốn giữ sẵn đội hình và kịch bản đã lưu, hãy copy kèm file `config.json` đặt cùng thư mục với file `.exe`.
  - Lần đầu mở trên máy mới, Windows SmartScreen hoặc Defender có thể hỏi xác nhận cho phép chạy vì file `.exe` chưa ký số.

### Cách 2: Chạy từ mã nguồn Python
1. Cài đặt thư viện (nếu chưa cài):
   ```bash
   pip install -r requirements.txt
   ```
2. Khởi động bằng `run_tool.bat` hoặc chạy lệnh:
   ```bash
   python main.py
   ```

---

## 🛠️ Build lại file `.exe` (Dành cho người phát triển)

Đóng `FC_Mobile_AutoSub.exe` nếu đang mở, sau đó chạy tại thư mục gốc của project:

```bash
python -m PyInstaller --noconfirm FC_Mobile_AutoSub.spec
```

File kết quả sẽ được xuất ra tại `dist/FC_Mobile_AutoSub.exe`.
