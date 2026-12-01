import time
import threading
import os
import cv2
from game_state_detector import GameStateDetector

class MatchManager:
    def __init__(self, controller, on_log=None, on_minute_update=None, on_state_update=None, on_stats_update=None):
        self.controller = controller
        self.detector = GameStateDetector()
        self.on_log = on_log or (lambda msg: print(msg))
        self.on_minute_update = on_minute_update or (lambda m: None)
        self.on_state_update = on_state_update or (lambda s: None)
        self.on_stats_update = on_stats_update or (lambda w, d, l, t, wr: None)

        self.rules = []
        self.is_monitoring = False
        self.is_in_match = False
        self.current_minute = 0
        self.current_second = 0

        # Thống kê thắng - hòa - thua từ khi mở tool
        self.stats_wins = 0
        self.stats_draws = 0
        self.stats_losses = 0
        self.match_recorded = False

        # Tọa độ nút bấm theo yêu cầu chính xác của người dùng:
        # Ảnh 2: Nút mũi tên uốn cong [ ↩ ] mở bảng thay người ở góc trên bên phải
        self.open_sub_btn_norm = (0.899, 0.099)
        # Ảnh 3: Nút [LƯU] ở góc dưới bên phải màn hình đội hình
        self.save_btn_norm = (0.904, 0.905)

        # Cấu hình tự động đổi chiến thuật linh hoạt nhiều lần theo biến động tỉ số
        self.current_applied_tactic = None
        self.last_tactic_change_time = 0

        self.auto_tactics_losing = True
        self.tactic_when_losing = "TẤN CÔNG"
        self.minute_trigger_tactics_losing = 0  # 0 = Bất kỳ lúc nào (Suốt trận)

        self.auto_tactics_drawing = True
        self.tactic_when_drawing = "TẤN CÔNG"
        self.minute_trigger_tactics_drawing = 0  # 0 = Bất kỳ lúc nào (Suốt trận)

        self.auto_tactics_winning = True
        self.tactic_when_winning = "PHÒNG NGỰ"
        self.minute_trigger_tactics_winning = 70  # Hoặc 0 nếu muốn bảo vệ ngay khi dẫn bàn

        self.worker_thread = None

    def add_rule(self, minute, sub_info, target_info):
        """Thêm một quy tắc thay người"""
        rule = {
            "id": len(self.rules) + 1,
            "minute": int(minute),
            "sub_id": sub_info.get("id", "SUB_1"),
            "sub_name": sub_info.get("name", "Dự bị"),
            "sub_norm": (sub_info.get("norm_x", 0.748), sub_info.get("norm_y", 0.170)),
            "target_pos": target_info.get("label", "ST"),
            "target_name": target_info.get("player_name", target_info.get("label", "ST")),
            "target_norm": (target_info.get("norm_x", 0.245), target_info.get("norm_y", 0.126)),
            "executed": False
        }
        self.rules.append(rule)
        self.rules.sort(key=lambda r: r["minute"])
        return rule

    def remove_rule(self, rule_id):
        self.rules = [r for r in self.rules if r["id"] != rule_id]

    def clear_rules(self):
        self.rules.clear()

    def start_monitoring(self):
        """Bắt đầu quét trực tiếp LDPlayer"""
        if self.is_monitoring:
            return
        self.is_monitoring = True
        for r in self.rules:
            r["executed"] = False

        self.on_log("🚀 Bắt đầu quét màn hình LDPlayer 9! Đang chờ bạn vào trận đấu...")
        self.on_state_update("WAITING")
        self.worker_thread = threading.Thread(target=self._live_monitor_loop, daemon=True)
        self.worker_thread.start()

    def stop_monitoring(self):
        self.is_monitoring = False
        self.is_in_match = False
        self.detector.reset_score(0, 0, is_new_match=False)
        self.on_state_update("STOPPED")
        self.on_log("⏹ Đã dừng giám sát LDPlayer.")

    def _live_monitor_loop(self):
        consecutive_not_in_match = 0

        while self.is_monitoring:
            # 1. Chụp thanh trạng thái trực tiếp từ RAM qua socket ADB (siêu nhanh ~40ms)
            # Từ phút 80 trở đi (cuối trận), chụp toàn bộ màn hình để bắt banner HẾT GIỜ ở phần dưới
            frame = None
            if self.is_in_match and self.current_minute >= 80:
                frame = self.controller.capture_frame()
                if frame is not None:
                    h = frame.shape[0]
                    top_bar = frame[:int(0.20 * h), :]
                else:
                    top_bar = self.controller.capture_top_bar(rows=200)
            else:
                top_bar = self.controller.capture_top_bar(rows=200)
            
            if top_bar is None:
                time.sleep(1.5)
                continue

            # Kiểm tra banner HẾT GIỜ ở dưới màn hình khi trận đấu đang ở những phút cuối (>= 80)
            if self.is_in_match and self.current_minute >= 80 and frame is not None:
                end_banner = self.detector.check_end_match_banner(frame, top_img=top_bar)
                if end_banner:
                    self._record_match_end(from_banner=end_banner)
                    self.is_in_match = False
                    self.detector.reset_score(0, 0, is_new_match=False)
                    self.on_state_update("WAITING")
                    self.on_log(f"🏁 XÁC NHẬN HẾT TRẬN ĐẤU QUA BANNER [HẾT GIỜ] Ở DƯỚI MÀN HÌNH! Kết quả: {end_banner['result_str']} ({end_banner['my_score']} - {end_banner['opp_score']}). Đang chờ trận tiếp theo...")
                    time.sleep(2.0)
                    continue

            # 2. Đọc thời gian bằng bộ lọc màu và winocr siêu tốc (<1ms)
            state = self.detector.analyze_top_bar(top_bar)

            if state["in_match"]:
                consecutive_not_in_match = 0
                minute = state["minute"]
                second = state["second"]
                raw_time = state["raw_time"]

                # 1. Phát hiện trận đấu mới tinh (thời gian ở đầu trận <= 5 phút):
                # - Chưa ở trong trận (is_in_match is False) và minute <= 5
                # - Hoặc trận trước đó đã kết thúc (current_minute >= 80) và bắt đầu trận mới (minute <= 5)
                is_brand_new_match = (not self.is_in_match and minute <= 5) or (self.current_minute >= 80 and minute <= 5)
                if is_brand_new_match:
                    if self.is_in_match and self.current_minute >= 80 and not self.match_recorded:
                        self._record_match_end()
                    self.is_in_match = True
                    self.match_recorded = False
                    self.detector.reset_score(0, 0, is_new_match=True)
                    self.on_state_update("IN_MATCH")
                    self.on_log(f"⚽ PHÁT HIỆN VÀO TRẬN ĐẤU MỚI! (Bắt đầu từ {raw_time}). Đã reset kịch bản thay người & chiến thuật.")
                    for r in self.rules:
                        r["executed"] = False
                    self.current_applied_tactic = None
                    self.last_tactic_change_time = 0
                elif not self.is_in_match:
                    # Trường hợp bắt đầu giám sát khi trận đang dở (VD bật tool lúc trận đã phút 80)
                    self.is_in_match = True
                    self.match_recorded = False
                    self.detector.reset_score(0, 0, is_new_match=False)
                    self.on_state_update("IN_MATCH")
                    self.on_log(f"⚽ Đang tiếp tục trận đấu dở ở {raw_time}.")
                    # Đánh dấu bỏ qua các lượt thay người có số phút đã trôi qua từ trước để không bị thay muộn!
                    for r in self.rules:
                        if r["minute"] < minute:
                            r["executed"] = True

                self.current_minute = minute
                self.current_second = second
                raw_score = state.get("raw_score", "0 - 0")
                score_status = state.get("score_status", "DRAW")
                self.on_minute_update(minute, second, raw_time, raw_score, score_status)

                # 2. Tự động đổi chiến thuật LINH HOẠT NHIỀU LẦN theo biến động tỉ số (Thắng <-> Hòa <-> Thua)
                target_tactic = None
                reason = ""
                now = time.time()

                if score_status == "LOSE" and self.auto_tactics_losing and minute >= self.minute_trigger_tactics_losing:
                    target_tactic = self.tactic_when_losing
                    reason = f"ĐANG THUA ({raw_score})"

                elif score_status == "DRAW" and self.auto_tactics_drawing and minute >= self.minute_trigger_tactics_drawing:
                    target_tactic = self.tactic_when_drawing
                    reason = f"ĐANG HÒA ({raw_score})"

                elif score_status == "WIN" and self.auto_tactics_winning and minute >= self.minute_trigger_tactics_winning:
                    target_tactic = self.tactic_when_winning
                    reason = f"ĐANG THẮNG ({raw_score})"

                # Chỉ bấm đổi khi:
                # - Có chiến thuật tương ứng với tình huống
                # - Chiến thuật đó KHÁC với chiến thuật đang chạy (tránh lặp lại)
                # - Đã cách lần đổi gần nhất tối thiểu 12 giây thực tế
                if target_tactic and target_tactic != self.current_applied_tactic and (now - self.last_tactic_change_time >= 12):
                    old_t = self.current_applied_tactic or "Mặc định"
                    self.on_log(f"⚡ [ĐỔI CHIẾN THUẬT] Phát hiện đội {reason} ở phút {minute}'! Tự động chuyển: [{old_t} ➔ {target_tactic}]...")
                    success = self.apply_tactic(target_tactic)
                    if success:
                        self.current_applied_tactic = target_tactic
                        self.last_tactic_change_time = time.time()

                # 3. Kiểm tra các quy tắc thay người (CHỈ thay đúng khung thời gian đã cài đặt, chênh lệch tối đa 3 phút)
                rules_to_exec = [
                    r for r in self.rules
                    if r["minute"] <= self.current_minute <= (r["minute"] + 5) and not r["executed"]
                ]

                # Nếu trận đã qua quá 3 phút so với phút cài đặt thì tự đánh dấu bỏ qua (không thay bậy lúc cuối trận)
                for r in self.rules:
                    if self.current_minute > (r["minute"] + 5):
                        r["executed"] = True

                if rules_to_exec:
                    self.on_log(f"⚡ Trực tiếp từ LD: Đã chạm phút {minute:02d}:{second:02d}! Tiến hành thay người...")
                    self._perform_substitutions(rules_to_exec)

                # Trong trận đấu: quét mỗi 1.0 giây (cực kỳ nhẹ, <0.1% CPU)
                time.sleep(0.45)

            else:
                # 4. Khi mất bảng thời gian:
                if self.is_in_match:
                    # NẾU TRẬN ĐẤU ĐÃ QUA PHÚT 80+: Kiểm tra banner HẾT GIỜ ở dưới màn hình
                    if self.current_minute >= 80:
                        if frame is None:
                            frame = self.controller.capture_frame()
                        if frame is not None and frame.shape[0] >= 350:
                            end_banner = self.detector.check_end_match_banner(frame, top_img=top_bar)
                            if end_banner:
                                self._record_match_end(from_banner=end_banner)
                                consecutive_not_in_match = 0
                                self.detector.reset_score(0, 0, is_new_match=False)
                                self.on_state_update("WAITING")
                                self.on_log(f"🏁 XÁC NHẬN HẾT TRẬN ĐẤU QUA BANNER [HẾT GIỜ] Ở DƯỚI MÀN HÌNH! Kết quả: {end_banner['result_str']} ({end_banner['my_score']} - {end_banner['opp_score']}). Đang chờ trận tiếp theo...")
                                time.sleep(2.0)
                                continue

                        # Đã qua phút 88-90 mà mất bảng thời gian lâu -> Hết 90 phút thật
                        if self.current_minute >= 88:
                            consecutive_not_in_match += 1
                            if consecutive_not_in_match >= 6:
                                self._record_match_end()
                                consecutive_not_in_match = 0
                                self.detector.reset_score(0, 0, is_new_match=False)
                                self.on_state_update("WAITING")
                                self.on_log("🏁 PHÁT HIỆN HẾT TRẬN ĐẤU! Đang chờ trận tiếp theo...")
                    else:
                        # Dưới phút 80 mà mất bảng thời gian: CHẮC CHẮN LÀ XEM LẠI BÀN THẮNG / PHA BÓNG / VAR
                        # TUYỆT ĐỐI KHÔNG KẾT THÚC TRẬN, KHÔNG RESET TỈ SỐ!
                        self.on_state_update("REPLAY")
                else:
                    self.on_state_update("WAITING")

                # Khi đang chờ ngoài sảnh: quét thảnh thơi mỗi 1.8 giây (0% CPU)
                time.sleep(0.8)

    def _record_match_end(self, from_banner=None):
        """Ghi nhận kết quả trận đấu vừa kết thúc vào thống kê phiên làm việc"""
        if self.match_recorded:
            return

        # TUYỆT ĐỐI KHÔNG GHI NHẬN KẾT THÚC NẾU TRẬN ĐẤU CHƯA ĐẾN PHÚT 80!
        if self.current_minute < 80:
            return

        if from_banner:
            my_score = from_banner.get("my_score", self.detector.confirmed_my_score)
            opp_score = from_banner.get("opp_score", self.detector.confirmed_opp_score)
            res_str = from_banner.get("result_str", "🟡 HÒA")
            result = from_banner.get("result", "DRAW")
        else:
            my_score = self.detector.confirmed_my_score
            opp_score = self.detector.confirmed_opp_score

            if my_score > opp_score:
                res_str = "🟢 THẮNG"
                result = "WIN"
            elif my_score < opp_score:
                res_str = "🔴 THUA"
                result = "LOSE"
            else:
                res_str = "🟡 HÒA"
                result = "DRAW"

        if result == "WIN":
            self.stats_wins += 1
        elif result == "LOSE":
            self.stats_losses += 1
        else:
            self.stats_draws += 1

        self.match_recorded = True
        self.is_in_match = False
        self.current_minute = 0
        self.current_second = 0
        if hasattr(self.detector, 'last_valid_minute'):
            self.detector.last_valid_minute = None

        total = self.stats_wins + self.stats_draws + self.stats_losses
        win_rate = (self.stats_wins / total * 100) if total > 0 else 0.0

        self.on_log(
            f"🏆 [KẾT QUẢ HẾT GIỜ]: {res_str} ({my_score} - {opp_score})! "
            f"| Thống kê từ khi mở tool: {total} trận ({self.stats_wins} Thắng - {self.stats_draws} Hòa - {self.stats_losses} Thua) "
            f"- Tỉ lệ thắng: {win_rate:.1f}%"
        )
        if self.on_stats_update:
            self.on_stats_update(self.stats_wins, self.stats_draws, self.stats_losses, total, win_rate)

    def reset_stats(self):
        """Đặt lại toàn bộ thống kê phiên về 0"""
        self.stats_wins = 0
        self.stats_draws = 0
        self.stats_losses = 0
        self.match_recorded = False
        if self.on_stats_update:
            self.on_stats_update(0, 0, 0, 0, 0.0)
        self.on_log("🔄 Đã đặt lại bảng thống kê phiên (0 Thắng - 0 Hòa - 0 Thua).")

    def _perform_substitutions(self, rules_to_exec):
        """Thao tác chuẩn xác theo quy trình của bạn:
        1. Bấm nút mũi tên uốn cong ở góc trên bên phải (Ảnh 2)
        2. Kéo thả thẻ dự bị vào cầu thủ chính thức
        3. Bấm nút LƯU ở góc dưới bên phải (Ảnh 3)
        """
        # 1. Bấm nút mũi tên uốn cong ở góc trên bên phải
        self.on_log("1️⃣ Bấm nút [ ↩ ] góc trên bên phải để mở bảng đội hình thay người...")
        self.controller.tap(self.open_sub_btn_norm[0], self.open_sub_btn_norm[1])
        time.sleep(2.0) # Đợi hoạt ảnh mở bảng đội hình ổn định hơn

        # 2. Kéo thả từng cầu thủ
        for r in rules_to_exec:
            self.on_log(f"2️⃣ Đang kéo [{r['sub_name']}] vào thay cho [{r['target_pos']}: {r['target_name']}]...")
            self.controller.drag_and_drop(
                from_norm=r["sub_norm"],
                to_norm=r["target_norm"],
                duration_ms=1500
            )
            time.sleep(1.0)
            r["executed"] = True
            self.on_log(f"   ✅ Đã kéo {r['sub_name']} vào vị trí thành công!")

        # 3. Bấm nút LƯU
        time.sleep(0.5)
        self.on_log("3️⃣ Bấm nút [LƯU] ở góc dưới bên phải để xác nhận...")
        self.controller.tap(self.save_btn_norm[0], self.save_btn_norm[1])
        time.sleep(1.0)
        self.on_log("✨ Hoàn tất lượt thay người! Tiếp tục theo dõi trận đấu...")

    def apply_tactic(self, tactic_name):
        """
        Quy trình đổi chiến thuật chuẩn xác trong trận đấu:
        1. Bấm nút menu chiến thuật góc trên (kế bên nút thay người) để mở bảng chọn
        2. Bấm chọn chiến thuật mong muốn
        3. Bấm nút ÁP DỤNG ở dưới để lưu và bảng chiến thuật sẽ tự động đóng lại
        """
        btn_tactics = self.detector.btn_tactics_menu_norm
        btn_apply = getattr(self.detector, 'btn_tactics_apply_norm', (0.548, 0.915))
        coord = self.detector.tactics_coords.get(tactic_name)
        if not coord:
            self.on_log(f"⚠️ Không tìm thấy tọa độ chiến thuật: {tactic_name}")
            return False

        # 1. Bấm nút mở bảng chiến thuật (kế bên nút thay người)
        self.on_log(f"1️⃣ Bấm nút góc trên (kế bên nút thay người) để mở bảng chiến thuật...")
        self.controller.tap(btn_tactics[0], btn_tactics[1])
        time.sleep(0.8)

        # 2. Bấm chọn chiến thuật mong muốn
        self.on_log(f"2️⃣ Bấm chọn chiến thuật: [{tactic_name}]...")
        self.controller.tap(coord[0], coord[1])
        time.sleep(0.6)

        # 3. Bấm nút ÁP DỤNG ở phía dưới để lưu (bảng chiến thuật sẽ tự động đóng lại)
        self.on_log(f"3️⃣ Bấm nút [ÁP DỤNG] để xác nhận chiến thuật và tự động đóng bảng...")
        self.controller.tap(btn_apply[0], btn_apply[1])
        time.sleep(0.6)

        self.on_log(f"✨ ĐÃ ÁP DỤNG THÀNH CÔNG CHIẾN THUẬT [{tactic_name}]!")
        return True

    def execute_tactics_test(self, tactic_name="TẤN CÔNG"):
        """Chạy test thao tác đổi chiến thuật trên LDPlayer"""
        def _test():
            self.on_log(f"🧪 [TEST CHIẾN THUẬT] Bắt đầu test đổi sang: [{tactic_name}]...")
            self.apply_tactic(tactic_name)
            self.on_log("✅ [TEST CHIẾN THUẬT XONG] Thao tác đổi chiến thuật hoàn tất!")
        threading.Thread(target=_test, daemon=True).start()

    def execute_manual_test(self, sub_norm, target_norm, sub_name="Martinelli", target_name="Mbappé"):
        """Chạy test ngay lập tức một thao tác thay người để người dùng kiểm tra"""
        def _test():
            self.on_log(f"🧪 [TEST NGAY] Bắt đầu test kéo thả: {sub_name} ➔ {target_name}...")
            self.on_log("  - Kéo từ dự bị vào vị trí sân...")
            self.controller.drag_and_drop(sub_norm, target_norm, duration_ms=1500)
            time.sleep(0.8)
            self.on_log("  - Bấm nút LƯU...")
            self.controller.tap(self.save_btn_norm[0], self.save_btn_norm[1])
            self.on_log("✅ [TEST XONG] Đã hoàn thành thao tác test thay người!")
        threading.Thread(target=_test, daemon=True).start()
