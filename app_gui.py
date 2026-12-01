import os
import sys
import re
import json
import tkinter as tk
from tkinter import filedialog, messagebox
import customtkinter as ctk
from PIL import Image, ImageTk
import threading
import time

from card_extractor import analyze_squad
from ldplayer_controller import LDPlayerController
from match_manager import MatchManager

# Thiết lập theme hiện đại
ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

class FCAutoSubApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("FC Mobile Auto-Sub Pro | LDPlayer 9 Assistant")
        self.geometry("1160, 800")
        self.minsize(1080, 740)

        # Khởi tạo Controller & Manager
        self.controller = LDPlayerController()
        self.manager = MatchManager(
            self.controller, 
            on_log=self.log_message,
            on_minute_update=self.update_minute_display,
            on_state_update=self.update_state_display,
            on_stats_update=self.update_stats_display
        )

        self.squad_data = None
        self.current_image_path = "sample_squad.png" if os.path.exists("sample_squad.png") else None
        self.selected_target_label = None
        self.selected_sub_id = None

        self._build_ui()
        self._check_ldplayer_connection()

        # Khôi phục cấu hình đã lưu (nếu có), ngược lại mới quét ảnh mẫu
        if not self._load_config() and self.current_image_path:
            self.after(300, lambda: self.process_squad_image(self.current_image_path))

    def _build_ui(self):
        # 1. TOP HEADER BAR
        header_frame = ctk.CTkFrame(self, height=60, corner_radius=0, fg_color="#131722")
        header_frame.pack(side="top", fill="x")

        title_lbl = ctk.CTkLabel(
            header_frame, 
            text="⚽ FC MOBILE - AUTO SUB PRO", 
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color="#00E5FF"
        )
        title_lbl.pack(side="left", padx=20, pady=12)

        # Connection status pill
        self.status_pill = ctk.CTkLabel(
            header_frame,
            text=" Đang kiểm tra LDPlayer 9...",
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color="#2A2F3D",
            corner_radius=12,
            padx=14,
            pady=4
        )
        self.status_pill.pack(side="right", padx=15, pady=12)

        btn_refresh = ctk.CTkButton(
            header_frame,
            text="🔄 Kết Nối Lại",
            width=100,
            height=30,
            command=self._check_ldplayer_connection,
            fg_color="#263238",
            hover_color="#37474F"
        )
        btn_refresh.pack(side="right", padx=5, pady=12)

        # MAIN CONTENT CONTAINER (2 COLUMNS)
        main_container = ctk.CTkFrame(self, fg_color="transparent")
        main_container.pack(side="top", fill="both", expand=True, padx=15, pady=12)

        # LEFT COLUMN: SQUAD PITCH & BENCH
        left_col = ctk.CTkFrame(main_container, width=540, fg_color="#1A1E29", corner_radius=10)
        left_col.pack(side="left", fill="both", expand=True, padx=(0, 10))

        left_header = ctk.CTkLabel(
            left_col, 
            text="📋 SƠ ĐỒ CHIẾN THUẬT & DỰ BỊ", 
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color="#FFFFFF"
        )
        left_header.pack(anchor="w", padx=15, pady=(10, 4))

        # Action buttons for squad image
        btn_box = ctk.CTkFrame(left_col, fg_color="transparent")
        btn_box.pack(fill="x", padx=15, pady=4)

        self.btn_capture = ctk.CTkButton(
            btn_box, 
            text="📸 Chụp từ LDPlayer 9", 
            command=self.capture_from_emulator,
            fg_color="#00A86B",
            hover_color="#008F5B",
            font=ctk.CTkFont(weight="bold")
        )
        self.btn_capture.pack(side="left", fill="x", expand=True, padx=(0, 5))

        self.btn_browse = ctk.CTkButton(
            btn_box, 
            text="📁 Chọn Ảnh Đội Hình", 
            command=self.browse_squad_image,
            fg_color="#3A3F51",
            hover_color="#4D536B"
        )
        self.btn_browse.pack(side="right", fill="x", expand=True, padx=(5, 0))

        # Squad display tabs: "Sơ Đồ Sân Cỏ" & "Băng Ghế Dự Bị"
        self.squad_tabs = ctk.CTkTabview(left_col, fg_color="#151922")
        self.squad_tabs.pack(fill="both", expand=True, padx=15, pady=(5, 12))
        
        self.tab_pitch = self.squad_tabs.add("🟢 Sơ Đồ Sân Cỏ (Chính Thức)")
        self.tab_bench = self.squad_tabs.add("🪑 Băng Ghế Dự Bị")

        # Tactical Canvas for Pitch
        self.pitch_canvas = tk.Canvas(
            self.tab_pitch, 
            bg="#143D24", 
            highlightthickness=1, 
            highlightbackground="#2A5C39"
        )
        self.pitch_canvas.pack(fill="both", expand=True, padx=5, pady=(5, 2))
        self.pitch_canvas.bind("<Button-1>", self._on_pitch_click)

        # Thanh đổi tên nhanh cho cầu thủ đang chọn
        rename_frame = ctk.CTkFrame(self.tab_pitch, fg_color="transparent", height=32)
        rename_frame.pack(fill="x", padx=5, pady=(2, 4))
        
        lbl_rename = ctk.CTkLabel(rename_frame, text="✏️ Tên cầu thủ đang chọn:", font=ctk.CTkFont(size=11, weight="bold"))
        lbl_rename.pack(side="left", padx=(5, 5))
        
        self.entry_player_name = ctk.CTkEntry(rename_frame, width=150, height=26, font=ctk.CTkFont(size=12))
        self.entry_player_name.pack(side="left", padx=5)
        
        self.btn_update_name = ctk.CTkButton(
            rename_frame,
            text="Lưu Tên",
            width=70,
            height=26,
            command=self._update_selected_player_name,
            fg_color="#37474F",
            hover_color="#455A64"
        )
        self.btn_update_name.pack(side="left", padx=5)

        # Scrollable frame for bench slots
        self.scroll_bench = ctk.CTkScrollableFrame(self.tab_bench, fg_color="transparent")
        self.scroll_bench.pack(fill="both", expand=True, padx=5, pady=5)

        # RIGHT COLUMN: RULES & MATCH CONTROLS
        right_col = ctk.CTkFrame(main_container, width=540, fg_color="#1A1E29", corner_radius=10)
        right_col.pack(side="right", fill="both", expand=True, padx=(10, 0))

        right_header = ctk.CTkLabel(
            right_col, 
            text="⚙️ THIẾT LẬP THAY NGƯỜI & ĐIỀU KHIỂN", 
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color="#FFFFFF"
        )
        right_header.pack(anchor="w", padx=15, pady=(10, 4))

        # ADD RULE FRAME
        rule_input_frame = ctk.CTkFrame(right_col, fg_color="#222736", corner_radius=8)
        rule_input_frame.pack(fill="x", padx=15, pady=6)

        r_lbl = ctk.CTkLabel(
            rule_input_frame, 
            text="Thêm Kịch Bản Thay Người (Bấm vào sơ đồ sân để chọn nhanh):", 
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#80D8FF"
        )
        r_lbl.grid(row=0, column=0, columnspan=3, sticky="w", padx=12, pady=(8, 4))

        # Row 1: Minute (nhập tay) + Sub + Target
        m_lbl = ctk.CTkLabel(rule_input_frame, text="⏱ Phút thay (nhập tay):")
        m_lbl.grid(row=1, column=0, sticky="w", padx=12, pady=2)
        
        # Cho phép người dùng gõ tay số phút bất kỳ
        self.entry_minute = ctk.CTkEntry(rule_input_frame, width=95, font=ctk.CTkFont(size=13, weight="bold"))
        self.entry_minute.insert(0, "60")
        self.entry_minute.grid(row=2, column=0, sticky="w", padx=12, pady=4)

        sub_lbl = ctk.CTkLabel(rule_input_frame, text="🔄 Cầu thủ dự bị vào:")
        sub_lbl.grid(row=1, column=1, sticky="w", padx=12, pady=2)
        self.cb_sub = ctk.CTkComboBox(rule_input_frame, values=["Dự bị 1 (Martinelli)"], width=175)
        self.cb_sub.grid(row=2, column=1, sticky="w", padx=12, pady=4)

        target_lbl = ctk.CTkLabel(rule_input_frame, text="⚡ Cầu thủ ra sân:")
        target_lbl.grid(row=1, column=2, sticky="w", padx=12, pady=2)
        self.cb_target = ctk.CTkComboBox(rule_input_frame, values=["ST (1): Mbappé"], width=175)
        self.cb_target.grid(row=2, column=2, sticky="w", padx=12, pady=4)

        # Buttons: Add rule & Test rule
        btn_rule_row = ctk.CTkFrame(rule_input_frame, fg_color="transparent")
        btn_rule_row.grid(row=3, column=0, columnspan=3, sticky="ew", padx=12, pady=(8, 10))

        self.btn_add_rule = ctk.CTkButton(
            btn_rule_row, 
            text="➕ Thêm Lượt Thay Này", 
            command=self.add_substitution_rule,
            fg_color="#0080FF",
            hover_color="#0066CC",
            font=ctk.CTkFont(weight="bold")
        )
        self.btn_add_rule.pack(side="left", padx=(0, 10))

        self.btn_test_sub = ctk.CTkButton(
            btn_rule_row,
            text="🧪 Thử Nghiệm Kéo Thả Ngay",
            command=self.test_drag_now,
            fg_color="#FF9800",
            hover_color="#E68900",
            font=ctk.CTkFont(weight="bold")
        )
        self.btn_test_sub.pack(side="left")

        # RULES LIST DISPLAY
        self.rules_frame = ctk.CTkScrollableFrame(right_col, height=100, fg_color="#151922", label_text="Danh Sách Lượt Thay Sẽ Kích Hoạt:")
        self.rules_frame.pack(fill="x", padx=15, pady=3)

        # TACTICS SWITCHING FRAME (Tự động đổi chiến thuật linh hoạt nhiều lần)
        tactics_frame = ctk.CTkFrame(right_col, fg_color="#222736", corner_radius=8)
        tactics_frame.pack(fill="x", padx=15, pady=4)

        t_lbl = ctk.CTkLabel(
            tactics_frame, 
            text="🎯 ĐỔI CHIẾN THUẬT TỰ ĐỘNG LINH HOẠT (Thắng ⮂ Hòa ⮂ Thua):", 
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#FFD54F"
        )
        t_lbl.grid(row=0, column=0, columnspan=4, sticky="w", padx=12, pady=(6, 2))

        # Row 1: Khi ĐANG THUA
        self.chk_tactics_losing = ctk.CTkCheckBox(
            tactics_frame,
            text="Khi ĐANG THUA đổi sang:",
            font=ctk.CTkFont(size=12),
            command=self._on_tactics_config_changed
        )
        self.chk_tactics_losing.select()
        self.chk_tactics_losing.grid(row=1, column=0, sticky="w", padx=12, pady=2)

        self.cb_tactic_losing = ctk.CTkComboBox(
            tactics_frame,
            values=["TẤN CÔNG", "PHẢN CÔNG", "KIỂM SOÁT", "PHÒNG NGỰ", "TÙY CHỈNH"],
            width=130,
            command=lambda _: self._on_tactics_config_changed()
        )
        self.cb_tactic_losing.set("TẤN CÔNG")
        self.cb_tactic_losing.grid(row=1, column=1, sticky="w", padx=5, pady=2)

        self.cb_time_losing = ctk.CTkComboBox(
            tactics_frame,
            values=["Bất kỳ lúc nào (Suốt trận)", "Từ phút 30", "Từ phút 45", "Từ phút 60", "Từ phút 75"],
            width=180,
            command=lambda _: self._on_tactics_config_changed()
        )
        self.cb_time_losing.set("Bất kỳ lúc nào (Suốt trận)")
        self.cb_time_losing.grid(row=1, column=2, sticky="w", padx=5, pady=2)

        # Row 2: Khi ĐANG HÒA (Ví dụ: đang dẫn bị gỡ hòa, muốn tràn lên gỡ lại)
        self.chk_tactics_drawing = ctk.CTkCheckBox(
            tactics_frame,
            text="Khi ĐANG HÒA đổi sang:",
            font=ctk.CTkFont(size=12),
            command=self._on_tactics_config_changed
        )
        self.chk_tactics_drawing.select()
        self.chk_tactics_drawing.grid(row=2, column=0, sticky="w", padx=12, pady=2)

        self.cb_tactic_drawing = ctk.CTkComboBox(
            tactics_frame,
            values=["TẤN CÔNG", "PHẢN CÔNG", "KIỂM SOÁT", "PHÒNG NGỰ", "TÙY CHỈNH"],
            width=130,
            command=lambda _: self._on_tactics_config_changed()
        )
        self.cb_tactic_drawing.set("TẤN CÔNG")
        self.cb_tactic_drawing.grid(row=2, column=1, sticky="w", padx=5, pady=2)

        self.cb_time_drawing = ctk.CTkComboBox(
            tactics_frame,
            values=["Bất kỳ lúc nào (Suốt trận)", "Từ phút 30", "Từ phút 45", "Từ phút 60", "Từ phút 75"],
            width=180,
            command=lambda _: self._on_tactics_config_changed()
        )
        self.cb_time_drawing.set("Bất kỳ lúc nào (Suốt trận)")
        self.cb_time_drawing.grid(row=2, column=2, sticky="w", padx=5, pady=2)

        # Row 3: Khi ĐANG THẮNG
        self.chk_tactics_winning = ctk.CTkCheckBox(
            tactics_frame,
            text="Khi ĐANG THẮNG đổi sang:",
            font=ctk.CTkFont(size=12),
            command=self._on_tactics_config_changed
        )
        self.chk_tactics_winning.select()
        self.chk_tactics_winning.grid(row=3, column=0, sticky="w", padx=12, pady=2)

        self.cb_tactic_winning = ctk.CTkComboBox(
            tactics_frame,
            values=["PHÒNG NGỰ", "KIỂM SOÁT", "PHẢN CÔNG", "TẤN CÔNG", "TÙY CHỈNH"],
            width=130,
            command=lambda _: self._on_tactics_config_changed()
        )
        self.cb_tactic_winning.set("PHÒNG NGỰ")
        self.cb_tactic_winning.grid(row=3, column=1, sticky="w", padx=5, pady=2)

        self.cb_time_winning = ctk.CTkComboBox(
            tactics_frame,
            values=["Bất kỳ lúc nào (Suốt trận)", "Từ phút 60", "Từ phút 70", "Từ phút 75", "Từ phút 80"],
            width=180,
            command=lambda _: self._on_tactics_config_changed()
        )
        self.cb_time_winning.set("Từ phút 70")
        self.cb_time_winning.grid(row=3, column=2, sticky="w", padx=5, pady=2)

        # Row 4: Nút Test đổi chiến thuật ngay lập tức
        btn_tactics_row = ctk.CTkFrame(tactics_frame, fg_color="transparent")
        btn_tactics_row.grid(row=4, column=0, columnspan=4, sticky="ew", padx=12, pady=(4, 6))

        self.btn_test_tactic = ctk.CTkButton(
            btn_tactics_row,
            text="🧪 Thử Nghiệm Bấm Đổi Chiến Thuật Ngay",
            command=self.test_tactics_now,
            fg_color="#AB47BC",
            hover_color="#8E24AA",
            height=28,
            font=ctk.CTkFont(weight="bold")
        )
        self.btn_test_tactic.pack(side="left")

        # MATCH CONTROLS & LIVE DETECTION
        match_ctrl_frame = ctk.CTkFrame(right_col, fg_color="#222736", corner_radius=8)
        match_ctrl_frame.pack(fill="x", padx=15, pady=4)

        # State & Minute Container
        info_box = ctk.CTkFrame(match_ctrl_frame, fg_color="transparent")
        info_box.pack(side="left", padx=15, pady=6)

        self.lbl_state_display = ctk.CTkLabel(
            info_box,
            text="Trạng Thái: ⏸ Chưa Giám Sát",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#B0BEC5"
        )
        self.lbl_state_display.pack(anchor="w")

        self.lbl_minute_display = ctk.CTkLabel(
            info_box, 
            text="Thời Gian: --:-- | Tỉ Số: 0 - 0", 
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#00E5FF"
        )
        self.lbl_minute_display.pack(anchor="w")

        # Thống kê thắng - hòa - thua từ khi mở tool
        self.lbl_stats_display = ctk.CTkLabel(
            info_box,
            text="📊 Thống Kê Phiên: 0 Trận (🟢 0T - 🟡 0H - 🔴 0B) | Tỉ lệ thắng: 0.0%",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#FFD54F"
        )
        self.lbl_stats_display.pack(anchor="w", pady=(3, 0))

        # Right control button
        ctrl_box = ctk.CTkFrame(match_ctrl_frame, fg_color="transparent")
        ctrl_box.pack(side="right", padx=15, pady=6)

        self.btn_start_match = ctk.CTkButton(
            ctrl_box,
            text="▶ BẮT ĐẦU GIÁM SÁT LD",
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#00C853",
            hover_color="#00A844",
            width=210,
            height=38,
            command=self.toggle_match_monitoring
        )
        self.btn_start_match.pack(anchor="e")

        self.btn_reset_stats = ctk.CTkButton(
            ctrl_box,
            text="🔄 Reset Thống Kê",
            font=ctk.CTkFont(size=11),
            fg_color="#37474F",
            hover_color="#455A64",
            height=22,
            width=130,
            command=self.reset_session_stats
        )
        self.btn_reset_stats.pack(anchor="e", pady=(4, 0))

        # LIVE LOGS
        log_header = ctk.CTkLabel(right_col, text="📝 Nhật Ký Hoạt Động (Live Logs):", font=ctk.CTkFont(size=12, weight="bold"))
        log_header.pack(anchor="w", padx=15, pady=(2, 2))

        self.txt_log = ctk.CTkTextbox(right_col, height=100, fg_color="#10131A", text_color="#CFD8DC", font=ctk.CTkFont(size=12))
        self.txt_log.pack(fill="both", expand=True, padx=15, pady=(0, 10))

    def _parse_timing(self, text_val):
        """Nếu chọn Bất kỳ lúc nào / để trống / nhập 0 -> trả về 0 (áp dụng suốt trận). Nếu có số phút -> trả về số phút."""
        if not text_val or "Bất kỳ" in text_val or "Suốt" in text_val or "Ngay" in text_val:
            return 0
        digits = re.findall(r'\d+', text_val)
        if digits:
            return int(digits[0])
        return 0

    def _on_tactics_config_changed(self):
        """Đồng bộ thiết lập chiến thuật sang MatchManager"""
        self.manager.auto_tactics_losing = bool(self.chk_tactics_losing.get())
        self.manager.tactic_when_losing = self.cb_tactic_losing.get()
        self.manager.minute_trigger_tactics_losing = self._parse_timing(self.cb_time_losing.get())

        self.manager.auto_tactics_drawing = bool(self.chk_tactics_drawing.get())
        self.manager.tactic_when_drawing = self.cb_tactic_drawing.get()
        self.manager.minute_trigger_tactics_drawing = self._parse_timing(self.cb_time_drawing.get())

        self.manager.auto_tactics_winning = bool(self.chk_tactics_winning.get())
        self.manager.tactic_when_winning = self.cb_tactic_winning.get()
        self.manager.minute_trigger_tactics_winning = self._parse_timing(self.cb_time_winning.get())

    def test_tactics_now(self):
        """Thử nghiệm đổi chiến thuật trực tiếp trên LDPlayer"""
        self._on_tactics_config_changed()
        tactic = self.cb_tactic_losing.get()
        self.manager.execute_tactics_test(tactic)

    def _check_ldplayer_connection(self):
        """Kiểm tra và hiển thị trạng thái kết nối tới LDPlayer 9"""
        threading.Thread(target=self._async_check_connection, daemon=True).start()

    def _async_check_connection(self):
        self.status_pill.configure(text="⏳ Đang dò tìm LDPlayer 9...", fg_color="#37474F")
        success, msg = self.controller.connect()
        if success:
            self.status_pill.configure(text=f"🟢 {msg}", fg_color="#1B5E20")
            self.log_message(f"✅ {msg}")
        else:
            self.status_pill.configure(text="🔴 Chưa Bật ADB LDPlayer", fg_color="#B71C1C")
            self.log_message(f"⚠️ {msg}")

    def log_message(self, text):
        now = time.strftime("%H:%M:%S")
        formatted = f"[{now}] {text}\n"
        def _append():
            self.txt_log.insert("end", formatted)
            self.txt_log.see("end")
        self.after(0, _append)

    def update_minute_display(self, minute, second, raw_time, raw_score="0 - 0", score_status="DRAW"):
        status_map = {
            "WIN": "🟢 Đang Thắng",
            "LOSE": "🔴 Đang Thua",
            "DRAW": "🟡 Đang Hòa"
        }
        status_text = status_map.get(score_status, "🟡 Đang Hòa")
        def _update():
            self.lbl_minute_display.configure(
                text=f"⏱ {raw_time} (Phút {minute}') | Tỉ số: {raw_score} ({status_text})"
            )
        self.after(0, _update)

    def update_state_display(self, state):
        def _update():
            if state == "WAITING":
                self.lbl_state_display.configure(text="Trạng Thái: ⏳ Chờ Vào Trận Đấu...", text_color="#FFD54F")
                self.lbl_minute_display.configure(text="Thời Gian: --:-- | Tỉ Số: 0 - 0 (Chờ bóng lăn)")
            elif state == "IN_MATCH":
                self.lbl_state_display.configure(text="Trạng Thái: ⚽ ĐANG TRONG TRẬN ĐẤU", text_color="#00E676")
            elif state == "REPLAY":
                # Khi xem lại bàn thắng / VAR / cutscene: KHÔNG reset, chỉ thông báo tạm dừng
                self.lbl_state_display.configure(text="Trạng Thái: 🎬 Xem Lại Bàn Thắng / Pha Bóng...", text_color="#FFA726")
            elif state == "STOPPED":
                self.lbl_state_display.configure(text="Trạng Thái: ⏸ Đã Dừng Giám Sát", text_color="#B0BEC5")
                self.lbl_minute_display.configure(text="Thời Gian: --:--")
        self.after(0, _update)

    def update_stats_display(self, wins, draws, losses, total, win_rate):
        """Cập nhật hiển thị thống kê thắng hòa thua trên UI"""
        def _update():
            self.lbl_stats_display.configure(
                text=f"📊 Thống Kê Phiên: {total} Trận (🟢 {wins}T - 🟡 {draws}H - 🔴 {losses}B) | Tỉ lệ thắng: {win_rate:.1f}%"
            )
        self.after(0, _update)

    def reset_session_stats(self):
        """Đặt lại bảng thống kê phiên về 0"""
        self.manager.reset_stats()

    def browse_squad_image(self):
        fn = filedialog.askopenfilename(
            title="Chọn ảnh chụp đội hình FC Mobile",
            filetypes=[("Image files", "*.png *.jpg *.jpeg *.bmp")]
        )
        if fn:
            self.current_image_path = fn
            self.process_squad_image(fn)

    def capture_from_emulator(self):
        """Chụp màn hình trực tiếp từ LDPlayer 9"""
        self.log_message("📸 Đang chụp màn hình từ LDPlayer 9...")
        success, res = self.controller.capture_screen("current_screen.png")
        if success:
            self.current_image_path = res
            self.log_message("✅ Đã chụp màn hình LDPlayer thành công! Đang quét đội hình...")
            self.process_squad_image(res)
        else:
            messagebox.showwarning("Thông báo", res)

    def process_squad_image(self, img_path):
        """Xử lý và nhận diện cầu thủ từ ảnh"""
        self.log_message("🔍 Đang nhận diện vị trí và danh sách cầu thủ...")
        threading.Thread(target=self._async_process_squad, args=(img_path,), daemon=True).start()

    def _async_process_squad(self, img_path):
        data, err = analyze_squad(img_path)
        if err or not data:
            self.log_message(f"❌ Lỗi khi phân tích: {err}")
            return

        self.squad_data = data
        self.log_message(f"✅ Quét thành công {len(data['pitch_players'])} vị trí trên sân và {len(data['bench_slots'])} ô dự bị!")
        self.after(0, self._render_squad_ui)
        self.after(0, self._save_config)

    def _render_squad_ui(self):
        if not self.squad_data:
            return

        pitch_opts = []
        bench_opts = []

        # Chuẩn bị danh sách dropdown
        for p in self.squad_data["pitch_players"]:
            pitch_opts.append(f"{p['label']}: {p['name']}")
        for b in self.squad_data["bench_slots"]:
            bench_opts.append(b['name'])
        for p in self.squad_data["pitch_players"]:
            bench_opts.append(f"[Sân] {p['label']}: {p['name']}")

        if pitch_opts:
            self.cb_target.configure(values=pitch_opts)
            self.cb_target.set(pitch_opts[0])
            self.selected_target_label = self.squad_data["pitch_players"][0]['label']
        if bench_opts:
            self.cb_sub.configure(values=bench_opts)
            self.cb_sub.set(bench_opts[0])
            self.selected_sub_id = self.squad_data["bench_slots"][0]['id']

        # 1. VẼ SƠ ĐỒ SÂN BÓNG TRỰC QUAN
        self._draw_tactical_pitch()

        # 2. VẼ BĂNG GHẾ DỰ BỊ
        self._render_bench_slots()

    def _draw_tactical_pitch(self):
        canvas = self.pitch_canvas
        canvas.delete("all")
        canvas.update_idletasks()
        cw = max(canvas.winfo_width(), 480)
        ch = max(canvas.winfo_height(), 430)

        # Màu nền sân cỏ sọc
        canvas.create_rectangle(0, 0, cw, ch, fill="#123B22", outline="")
        for i in range(0, ch, 40):
            if (i // 40) % 2 == 0:
                canvas.create_rectangle(0, i, cw, min(ch, i + 40), fill="#164629", outline="")

        # Vạch kẻ sân bóng trắng mờ
        m = 12
        line_col = "#2F6B43"
        canvas.create_rectangle(m, m, cw - m, ch - m, outline=line_col, width=2)
        # Đường giữa sân
        canvas.create_line(m, ch // 2, cw - m, ch // 2, fill=line_col, width=2)
        # Vòng tròn trung tâm
        canvas.create_oval(cw // 2 - 45, ch // 2 - 45, cw // 2 + 45, ch // 2 + 45, outline=line_col, width=2)
        canvas.create_oval(cw // 2 - 3, ch // 2 - 3, cw // 2 + 3, ch // 2 + 3, fill=line_col, outline="")
        # Vòng cấm địa dưới (GK)
        canvas.create_rectangle(cw // 2 - 80, ch - m - 60, cw // 2 + 80, ch - m, outline=line_col, width=2)
        # Vòng cấm địa trên
        canvas.create_rectangle(cw // 2 - 80, m, cw // 2 + 80, m + 60, outline=line_col, width=2)

        # Màu sắc theo tuyến vị trí
        pos_colors = {
            "ST": "#E64A19", "CF": "#E64A19", "RW": "#F57C00", "LW": "#F57C00",
            "CAM": "#0288D1", "CM": "#039BE5", "CDM": "#00897B", "RM": "#0288D1", "LM": "#0288D1",
            "CB": "#388E3C", "LB": "#43A047", "RB": "#43A047", "LWB": "#43A047", "RWB": "#43A047",
            "GK": "#6A1B9A"
        }

        # Vẽ từng cầu thủ
        card_w, card_h = 78, 42
        for p in self.squad_data["pitch_players"]:
            # Tọa độ ánh xạ vào Canvas
            px = int((p["norm_x"] / 0.66) * cw)
            py = int(((p["norm_y"] - 0.05) / 0.72) * (ch - 60)) + 30

            # Giới hạn trong sân
            px = max(card_w // 2 + m, min(cw - card_w // 2 - m, px))
            py = max(card_h // 2 + m, min(ch - card_h // 2 - m, py))
            p["canvas_x"] = px
            p["canvas_y"] = py

            x1 = px - card_w // 2
            y1 = py - card_h // 2
            x2 = px + card_w // 2
            y2 = py + card_h // 2

            # Highlight nếu đang chọn
            is_selected = (self.selected_target_label == p["label"])
            border_col = "#FFD700" if is_selected else "#37474F"
            border_w = 3 if is_selected else 1

            # Nền thẻ cầu thủ
            canvas.create_rectangle(x1, y1, x2, y2, fill="#1A1E29", outline=border_col, width=border_w)

            # Badge vị trí
            pos_col = pos_colors.get(p["pos"], "#0288D1")
            canvas.create_rectangle(x1, y1, x1 + 30, y1 + 18, fill=pos_col, outline="")
            canvas.create_text(x1 + 15, y1 + 9, text=p["pos"], fill="#FFFFFF", font=("Arial", 8, "bold"))

            # Tên cầu thủ
            name_text = p.get("name", p["label"])
            canvas.create_text(px, y2 - 12, text=name_text, fill="#FFFFFF", font=("Arial", 9, "bold"))

        canvas.create_text(cw // 2, ch - 8, text="💡 Nhấp chuột trực tiếp vào thẻ cầu thủ trên sân để chọn thay ra", fill="#81C784", font=("Arial", 9))

    def _on_pitch_click(self, event):
        """Xử lý nhấp chuột chọn cầu thủ trên sân"""
        if not self.squad_data:
            return

        cx, cy = event.x, event.y
        card_w, card_h = 78, 42

        for p in self.squad_data["pitch_players"]:
            px, py = p.get("canvas_x", 0), p.get("canvas_y", 0)
            if (px - card_w // 2 <= cx <= px + card_w // 2) and (py - card_h // 2 <= cy <= py + card_h // 2):
                self.selected_target_label = p["label"]
                self.entry_player_name.delete(0, "end")
                self.entry_player_name.insert(0, p.get("name", p["label"]))
                full_val = f"{p['label']}: {p['name']}"
                self.cb_target.set(full_val)
                self.log_message(f"🎯 Đã chọn cầu thủ trên sân: [{full_val}] để chuẩn bị thay ra.")
                self._draw_tactical_pitch()
                break

    def _update_selected_player_name(self):
        """Cập nhật tên cầu thủ do người dùng chỉnh sửa"""
        new_name = self.entry_player_name.get().strip()
        if not new_name or not self.squad_data or not self.selected_target_label:
            return

        for p in self.squad_data["pitch_players"]:
            if p["label"] == self.selected_target_label:
                p["name"] = new_name
                self.log_message(f"✏️ Đã đổi tên [{p['label']}] thành: {new_name}")
                break

        # Cập nhật lại danh sách dropdown
        pitch_opts = [f"{p['label']}: {p['name']}" for p in self.squad_data["pitch_players"]]
        self.cb_target.configure(values=pitch_opts)
        sel_val = next((f"{p['label']}: {p['name']}" for p in self.squad_data["pitch_players"] if p["label"] == self.selected_target_label), None)
        if sel_val:
            self.cb_target.set(sel_val)
        self._draw_tactical_pitch()

    def _render_bench_slots(self):
        for widget in self.scroll_bench.winfo_children():
            widget.destroy()

        for b in self.squad_data["bench_slots"]:
            card = ctk.CTkFrame(self.scroll_bench, fg_color="#222736", height=45)
            card.pack(fill="x", pady=4, padx=5)

            sub_badge = ctk.CTkLabel(
                card, 
                text=b["id"].replace("SUB_", "SUB "), 
                width=65, 
                fg_color="#00BFA5", 
                corner_radius=6, 
                font=ctk.CTkFont(weight="bold")
            )
            sub_badge.pack(side="left", padx=8, pady=6)

            info_text = f"{b['name']}"
            lbl = ctk.CTkLabel(card, text=info_text, font=ctk.CTkFont(size=12, weight="bold"))
            lbl.pack(side="left", padx=10)

            btn_sel = ctk.CTkButton(
                card,
                text="Chọn",
                width=60,
                height=26,
                fg_color="#0080FF",
                hover_color="#0066CC",
                command=lambda name=b['name'], bid=b['id']: self._select_bench_slot(name, bid)
            )
            btn_sel.pack(side="right", padx=8)

    def _select_bench_slot(self, bench_name, bench_id):
        self.selected_sub_id = bench_id
        self.cb_sub.set(bench_name)
        self.log_message(f"🔄 Đã chọn cầu thủ dự bị: [{bench_name}] để đưa vào sân.")

    def add_substitution_rule(self):
        """Thêm quy tắc thay người mới với số phút nhập tay"""
        min_str = self.entry_minute.get().strip()
        if not min_str.isdigit():
            messagebox.showwarning("Thông báo", "Vui lòng nhập số phút thi đấu hợp lệ (ví dụ: 60, 65, 75)!")
            return
        minute = int(min_str)

        sub_name = self.cb_sub.get()
        target_val = self.cb_target.get()
        # Trích xuất label từ target_val (VD 'ST (1): Mbappé' -> 'ST (1)')
        target_label = target_val.split(":")[0].strip()

        if not self.squad_data:
            messagebox.showwarning("Thông báo", "Vui lòng chọn hoặc chụp ảnh đội hình trước!")
            return

        if sub_name.startswith("[Sân] "):
            src_label = sub_name.replace("[Sân] ", "", 1).split(":")[0].strip()
            src_player = next((p for p in self.squad_data["pitch_players"] if p["label"] == src_label), None)
            sub_info = {
                "id": f"PITCH_{src_label}",
                "name": f"[Sân] {src_player['name']}" if src_player else sub_name,
                "norm_x": src_player["norm_x"],
                "norm_y": src_player["norm_y"]
            } if src_player else None
        else:
            sub_info = next((b for b in self.squad_data["bench_slots"] if b["name"] == sub_name), None)
        target_info = next((p for p in self.squad_data["pitch_players"] if p["label"] == target_label), None)

        if not sub_info or not target_info:
            messagebox.showerror("Lỗi", "Không tìm thấy thông tin cầu thủ được chọn.")
            return

        if sub_name.startswith("[Sân] ") and sub_info["id"] == f"PITCH_{target_info['label']}":
            messagebox.showwarning("Thông báo", "Vui lòng chọn 2 cầu thủ khác nhau để đổi vị trí!")
            return

        rule = self.manager.add_rule(minute, sub_info, target_info)
        self.log_message(f"➕ Đã thêm: Phút {minute}' kéo [{sub_info['name']}] ➔ [{target_info['label']}: {target_info['name']}].")
        self._refresh_rules_ui()
        self._save_config()

    def _refresh_rules_ui(self):
        for widget in self.rules_frame.winfo_children():
            widget.destroy()

        if not self.manager.rules:
            lbl = ctk.CTkLabel(self.rules_frame, text="Chưa có kịch bản nào. Hãy nhập phút và bấm 'Thêm Lượt Thay Này'.", text_color="#78909C")
            lbl.pack(pady=10)
            return

        for r in self.manager.rules:
            row = ctk.CTkFrame(self.rules_frame, fg_color="#222736", height=35)
            row.pack(fill="x", pady=2)

            m_lbl = ctk.CTkLabel(row, text=f"⏱ {r['minute']}'", width=60, font=ctk.CTkFont(weight="bold"), text_color="#FFD54F")
            m_lbl.pack(side="left", padx=5)

            action_text = f"Kéo {r['sub_name']} ➔ Thay {r['target_pos']}: {r['target_name']}"
            t_lbl = ctk.CTkLabel(row, text=action_text)
            t_lbl.pack(side="left", padx=10)

            btn_del = ctk.CTkButton(
                row, 
                text="❌", 
                width=30, 
                height=24, 
                fg_color="#D32F2F", 
                hover_color="#B71C1C",
                command=lambda r_id=r["id"]: self._delete_rule(r_id)
            )
            btn_del.pack(side="right", padx=5)

    def _delete_rule(self, rule_id):
        self.manager.remove_rule(rule_id)
        self._refresh_rules_ui()
        self._save_config()

    def _get_config_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

    def _save_config(self):
        try:
            cfg = {
                "squad_data": self.squad_data,
                "rules": self.manager.rules,
            }
            with open(self._get_config_path(), "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print("Lỗi lưu config:", e)

    def _load_config(self):
        path = self._get_config_path()
        if not os.path.exists(path):
            return False
        try:
            with open(path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if cfg.get("rules"):
                self.manager.rules = cfg["rules"]
                for r in self.manager.rules:
                    r["executed"] = False
                self._refresh_rules_ui()
            if cfg.get("squad_data"):
                self.squad_data = cfg["squad_data"]
                self._render_squad_ui()
                self.log_message("💾 Đã khôi phục đội hình & kịch bản thay người từ lần trước.")
                return True
        except Exception as e:
            print("Lỗi đọc config:", e)
        return False

    def test_drag_now(self):
        """Thử nghiệm kéo thả trên LDPlayer ngay tại chỗ"""
        sub_name = self.cb_sub.get()
        target_val = self.cb_target.get()
        target_label = target_val.split(":")[0].strip()

        if not self.squad_data:
            messagebox.showwarning("Thông báo", "Vui lòng quét đội hình trước khi test!")
            return

        sub_info = next((b for b in self.squad_data["bench_slots"] if b["name"] == sub_name), None)
        target_info = next((p for p in self.squad_data["pitch_players"] if p["label"] == target_label), None)

        if not sub_info or not target_info:
            return

        self.manager.execute_manual_test(
            sub_norm=(sub_info["norm_x"], sub_info["norm_y"]),
            target_norm=(target_info["norm_x"], target_info["norm_y"]),
            sub_name=sub_info["name"],
            target_name=f"{target_info['label']}: {target_info['name']}"
        )

    def toggle_match_monitoring(self):
        """Bật/tắt giám sát trận đấu trực tiếp từ LDPlayer"""
        if not self.manager.is_monitoring:
            self._on_tactics_config_changed()
            if not self.manager.rules and not self.manager.auto_tactics_losing and not self.manager.auto_tactics_drawing and not self.manager.auto_tactics_winning:
                messagebox.showwarning("Thông báo", "Vui lòng thêm ít nhất một kịch bản thay người hoặc bật Tự động đổi chiến thuật trước khi bắt đầu!")
                return
            self.manager.start_monitoring()
            self.btn_start_match.configure(text="⏹ DỪNG GIÁM SÁT", fg_color="#D32F2F", hover_color="#B71C1C")
        else:
            self.manager.stop_monitoring()
            self.btn_start_match.configure(text="▶ BẮT ĐẦU GIÁM SÁT LD", fg_color="#00C853", hover_color="#00A844")

if __name__ == "__main__":
    app = FCAutoSubApp()
    app.mainloop()
