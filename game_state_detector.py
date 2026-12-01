import cv2
import re
import numpy as np
import winocr
from PIL import Image

class GameStateDetector:
    def __init__(self):
        # Nút mũi tên uốn cong [ ↩ ] ở góc trên bên phải để mở giao diện thay người
        self.open_sub_btn_norm = (0.899, 0.099)
        # Nút LƯU ở góc dưới bên phải giao diện thay người
        self.save_btn_norm = (0.904, 0.905)

        # Nút menu chiến thuật thả xuống ở góc trên bên phải (kế bên nút thay người)
        self.btn_tactics_menu_norm = (0.765, 0.068)
        
        # Nút ÁP DỤNG ở phía dưới bảng chiến thuật (tự động đóng bảng sau khi nhấn)
        self.btn_tactics_apply_norm = (0.548, 0.915)
        
        # Tọa độ 5 ô chiến thuật trong menu thả xuống
        self.tactics_coords = {
            "KIỂM SOÁT": (0.705, 0.515),
            "TẤN CÔNG": (0.825, 0.515),
            "PHẢN CÔNG": (0.705, 0.675),
            "PHÒNG NGỰ": (0.825, 0.675),
            "TÙY CHỈNH": (0.720, 0.815),
        }

        # Theo dõi & ổn định tỉ số trận đấu (chống nhiễu, chống nhảy lung tung)
        self.confirmed_my_score = 0
        self.confirmed_opp_score = 0
        self.candidate_score = None
        self.candidate_count = 0
        self.last_status = "DRAW"
        self.last_raw_score = "0 - 0"
        self.is_score_initialized = False

    def reset_score(self, initial_my_score=0, initial_opp_score=0, is_new_match=True):
        """Reset hoặc khởi tạo lại tỉ số khi bắt đầu trận đấu mới"""
        self.confirmed_my_score = initial_my_score
        self.confirmed_opp_score = initial_opp_score
        self.candidate_score = None
        self.candidate_count = 0
        self.last_status = "LOSE" if initial_my_score < initial_opp_score else ("WIN" if initial_my_score > initial_opp_score else "DRAW")
        self.last_raw_score = f"{initial_my_score} - {initial_opp_score}"
        self.is_score_initialized = is_new_match
        self.last_valid_minute = 0 if is_new_match else None

    def detect_score(self, top_img):
        """
        Đọc tỉ số trận đấu giữa 2 đội ở góc trên bên trái:
        Người dùng luôn luôn ở bên Trái (Đội mình), đối thủ ở bên Phải.
        Ở giữa hai tỉ số là icon logo FC của game (thường bị OCR đọc nhầm thành '7', 'v', 'V', '-', '▽').
        Quy tắc: BỎ QUA ICON Ở GIỮA, CHỈ LẤY 2 CHỮ SỐ KẾ BÊN (BÊN TRÁI VÀ BÊN PHẢI).
        Tích hợp bộ lọc chống rung lắc, chống nhảy trạng thái bậy khi mất nét OCR.
        """
        if top_img is None:
            return self.confirmed_my_score, self.confirmed_opp_score, self.last_raw_score, self.last_status

        th, tw = top_img.shape[:2]
        x1 = int(0.07 * tw)
        x2 = int(0.38 * tw)
        y1 = int(0.10 * th)
        y2 = int(0.90 * th)

        crop = top_img[y1:y2, x1:x2]
        cw = crop.shape[1]
        pil_img = Image.fromarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
        
        left_score = None
        right_score = None

        try:
            res = winocr.recognize_pil_sync(pil_img)
            full_text = res.get('text', '').strip()
            # Chuẩn hóa ký tự dễ bị nhầm lẫn: O/o -> 0, I/l/| -> 1
            norm_text = full_text.replace('O', '0').replace('o', '0').replace('I', '1').replace('l', '1').replace('|', '1')

            # 1. Regex nhận dạng trực tiếp [Số_Trái] [Icon_Giữa] [Số_Phải]
            # Icon ở giữa thường được OCR nhận là '7', 'v', 'V', '_', '-', '>', ':', 'T', '~'
            m_icon = re.search(r'\b(\d{1,2})\s*([7vV_\->:T~])\s*(\d{1,2})\b', norm_text)
            if m_icon:
                val1, val2 = int(m_icon.group(1)), int(m_icon.group(3))
                if val1 <= 15 and val2 <= 15:
                    left_score, right_score = val1, val2

            # Dạng dính liền có icon ở giữa: ví dụ '070', '0v0', '0-0', '170', '071'
            if left_score is None or right_score is None:
                m_merged = re.search(r'\b(\d)[7vV_\->:T~](\d)\b', norm_text)
                if m_merged:
                    val1, val2 = int(m_merged.group(1)), int(m_merged.group(2))
                    if val1 <= 15 and val2 <= 15:
                        left_score, right_score = val1, val2

            # 2. Phân tích danh sách từ (words) và tọa độ vị trí (bỏ qua icon ở giữa)
            if left_score is None or right_score is None:
                words = []
                for l in res.get('lines', []):
                    for wd in l.get('words', []):
                        bx = wd.get('bounding_rect', {})
                        x = bx.get('x', 0)
                        width = bx.get('width', 0)
                        words.append({
                            'text': wd.get('text', ''),
                            'cx': x + width / 2.0,
                            'cx_norm': (x + width / 2.0) / cw
                        })

                words = sorted(words, key=lambda w: w['cx'])

                # Lọc các token nằm trong khu vực bảng tỉ số (0.25 <= cx_norm <= 0.68)
                score_tokens = []
                for w in words:
                    cx_norm = w['cx_norm']
                    raw = w['text'].strip(".,;:\"' ")
                    cleaned = raw.replace('O', '0').replace('o', '0').replace('I', '1').replace('l', '1').replace('|', '1')
                    if 0.25 <= cx_norm <= 0.68:
                        score_tokens.append({'raw': raw, 'cleaned': cleaned, 'cx_norm': cx_norm})

                # Nếu trong khu vực này xuất hiện 3 token: Token 0 (Số trái), Token 1 (Icon giữa), Token 2 (Số phải)
                if len(score_tokens) == 3:
                    d0 = re.findall(r'\d+', score_tokens[0]['cleaned'])
                    d2 = re.findall(r'\d+', score_tokens[2]['cleaned'])
                    if d0 and d2:
                        v1, v2 = int(d0[0]), int(d2[0])
                        if v1 <= 15 and v2 <= 15:
                            left_score, right_score = v1, v2

                # Phân bổ vị trí:
                # - Số bên trái: 0.28 <= cx_norm < 0.43
                # - Icon game ở giữa: 0.43 <= cx_norm < 0.51 (BỎ QUA)
                # - Số bên phải: 0.51 <= cx_norm < 0.65
                if left_score is None or right_score is None:
                    for t in score_tokens:
                        cx_norm = t['cx_norm']
                        cleaned = t['cleaned']

                        # Số bên trái icon
                        if 0.28 <= cx_norm < 0.43:
                            if len(cleaned) == 2 and cleaned[1] in '7vV':
                                cleaned = cleaned[0]
                            d = re.findall(r'\d+', cleaned)
                            if d and int(d[0]) <= 15:
                                left_score = int(d[0])

                        # Icon game ở giữa -> BỎ QUA HOÀN TOÀN
                        elif 0.43 <= cx_norm < 0.51:
                            continue

                        # Số bên phải icon
                        elif 0.51 <= cx_norm < 0.65:
                            if len(cleaned) == 2 and cleaned[0] in '7vV':
                                cleaned = cleaned[1]
                            d = re.findall(r'\d+', cleaned)
                            if d and int(d[0]) <= 15:
                                right_score = int(d[0])

            # 3. Dạng 2 số đứng cạnh nhau khi icon không nhận diện được (ví dụ '3TGS 0 0 HOWN')
            if left_score is None or right_score is None:
                pure_digits = []
                for tok in norm_text.split():
                    tok_clean = tok.strip(".,;:\"' ")
                    if tok_clean.isdigit():
                        v = int(tok_clean)
                        if v <= 15:
                            pure_digits.append(v)
                if len(pure_digits) == 3:
                    # 3 số: số đầu là tỉ số trái, số giữa là icon 7, số cuối là tỉ số phải
                    left_score, right_score = pure_digits[0], pure_digits[2]
                elif len(pure_digits) == 2:
                    left_score, right_score = pure_digits[0], pure_digits[1]

        except Exception:
            pass

        # CƠ CHẾ ỔN ĐỊNH TỈ SỐ & CHỐNG NHẢY TRẠNG THÁI (DEBOUNCE & PERSISTENCE):
        # 1. Chỉ cập nhật khi đọc được cả 2 số hợp lệ
        if left_score is not None and right_score is not None:
            if not self.is_score_initialized:
                # Nếu mới vào xem trận đấu dở, cần 2 frame giống nhau để xác nhận tỉ số khởi đầu
                if self.candidate_score == (left_score, right_score):
                    self.candidate_count += 1
                else:
                    self.candidate_score = (left_score, right_score)
                    self.candidate_count = 1

                if self.candidate_count >= 2:
                    self.confirmed_my_score = left_score
                    self.confirmed_opp_score = right_score
                    self.is_score_initialized = True
                    self.candidate_score = None
                    self.candidate_count = 0
            else:
                # Tuân thủ quy luật vật lý bóng đá:
                # - Tỉ số trong 1 trận đấu KHÔNG BAO GIỜ giảm lùi!
                # - Tỉ số không tăng vọt quá 2 bàn cùng 1 lúc (chống nhận diện nhầm mũi tên thành số 7)
                valid_forward = (
                    left_score >= self.confirmed_my_score and
                    right_score >= self.confirmed_opp_score and
                    (left_score - self.confirmed_my_score) <= 2 and
                    (right_score - self.confirmed_opp_score) <= 2
                )

                if valid_forward:
                    if (left_score, right_score) == (self.confirmed_my_score, self.confirmed_opp_score):
                        self.candidate_score = None
                        self.candidate_count = 0
                    else:
                        # Phát hiện bàn thắng mới -> cần 2 lần đọc liên tiếp để xác nhận vững chắc
                        new_score = (left_score, right_score)
                        if self.candidate_score == new_score:
                            self.candidate_count += 1
                        else:
                            self.candidate_score = new_score
                            self.candidate_count = 1

                        if self.candidate_count >= 2:
                            self.confirmed_my_score = left_score
                            self.confirmed_opp_score = right_score
                            self.candidate_score = None
                            self.candidate_count = 0

        # Trạng thái luôn được suy ra từ tỉ số đã xác nhận ổn định (không bao giờ bị reset về 0-0 khi mất nét)
        my_score = self.confirmed_my_score
        opp_score = self.confirmed_opp_score

        status = "LOSE" if my_score < opp_score else ("WIN" if my_score > opp_score else "DRAW")
        raw_score = f"{my_score} - {opp_score}"

        self.last_status = status
        self.last_raw_score = raw_score

        return my_score, opp_score, raw_score, status

    def analyze_top_bar(self, top_img):
        """
        Nhận vào ảnh thanh trên cùng (khoảng 180 pixel)
        Sử dụng bộ lọc màu xanh neon của ô đồng hồ FC Mobile (0.05ms)
        Chỉ khi phát hiện đúng ô đồng hồ mới gọi winocr (2ms). 
        Tiết kiệm 99% CPU!
        """
        if top_img is None:
            return {
                "in_match": False, 
                "minute": None, 
                "second": None, 
                "raw_time": None,
                "my_score": 0,
                "opp_score": 0,
                "raw_score": "0 - 0",
                "score_status": "DRAW"
            }

        th, tw = top_img.shape[:2]
        # Ô thời gian nằm khoảng x: 37% -> 49%, y: 15% -> 95%
        x1 = int(0.37 * tw)
        x2 = int(0.49 * tw)
        y1 = int(0.15 * th)
        y2 = int(0.95 * th)

        crop_time = top_img[y1:y2, x1:x2]

        # 1. Bộ lọc màu xanh siêu nhẹ (0.05ms) để kiểm tra xem có ô thời gian không
        hsv = cv2.cvtColor(crop_time, cv2.COLOR_BGR2HSV)
        mask_green = cv2.inRange(hsv, np.array([35, 70, 70]), np.array([85, 255, 255]))
        green_count = np.count_nonzero(mask_green)

        # Nếu không có màu xanh lá của ô đồng hồ FC Mobile -> Không có đồng hồ, bỏ qua ngay!
        if green_count < 200:
            return {
                "in_match": False, 
                "minute": None, 
                "second": None, 
                "raw_time": None,
                "my_score": 0,
                "opp_score": 0,
                "raw_score": "0 - 0",
                "score_status": "DRAW"
            }

        # 2. Khi đã xác định đúng ô đồng hồ trên sân -> Đọc thời gian
        minute = None
        second = None
        raw_time = None
        pil_img = Image.fromarray(cv2.cvtColor(crop_time, cv2.COLOR_BGR2RGB))
        try:
            res_win = winocr.recognize_pil_sync(pil_img)
            text_win = res_win.get('text', '').strip()
            # Chuẩn hóa OCR tránh nhầm chữ o/O thành 0, l/I/| thành 1
            clean_time = text_win.replace('o', '0').replace('O', '0').replace('l', '1').replace('I', '1').replace('|', '1')
            clean_time = re.sub(r'[^0-9]', ':', clean_time)
            match = re.search(r'(\d{1,2}):+(\d{2})', clean_time)
            if match:
                minute = int(match.group(1))
                second = int(match.group(2))
                raw_time = f"{minute:02d}:{second:02d}"
                self.last_valid_minute = minute
        except Exception:
            pass

        # BẮT BUỘC: Nếu không nhận diện được chữ số thời gian hợp lệ (MM:SS) -> Chắc chắn KHÔNG PHẢI trong trận đấu!
        if minute is None:
            return {
                "in_match": False, 
                "minute": None, 
                "second": None, 
                "raw_time": None,
                "my_score": self.confirmed_my_score,
                "opp_score": self.confirmed_opp_score,
                "raw_score": self.last_raw_score,
                "score_status": self.last_status
            }

        # 3. Đọc tỉ số hiện tại của 2 đội
        my_sc, opp_sc, raw_score, score_status = self.detect_score(top_img)

        return {
            "in_match": True,
            "minute": minute,
            "second": second,
            "raw_time": raw_time,
            "my_score": my_sc,
            "opp_score": opp_sc,
            "raw_score": raw_score,
            "score_status": score_status
        }

    def analyze_frame(self, image_input):
        if isinstance(image_input, str):
            img = cv2.imread(image_input)
        else:
            img = image_input

        if img is None:
            return {
                "in_match": False, 
                "minute": None, 
                "second": None, 
                "raw_time": None,
                "in_sub_screen": False,
                "home_score": 0,
                "away_score": 0,
                "raw_score": "0 - 0",
                "score_status": "DRAW"
            }

        h, w = img.shape[:2]
        top_bar = img[:int(0.18 * h), :]
        res = self.analyze_top_bar(top_bar)
        res["in_sub_screen"] = False
        return res

    def check_end_match_banner(self, frame_or_bottom, top_img=None):
        """
        Phát hiện banner kết thúc trận đấu của FC Mobile:
        Banner xuất hiện ở PHẦN DƯỚI của màn hình khi hết trận (y: 65% -> 98% chiều cao):
        - Kèm chữ "HẾT GIỜ" (hoặc "HET GIO", "HET GLD", "HET GI", "HẾT GIỜ", "FULL TIME")
        - Tỉ số chung cuộc hiển thị trên banner và trên thanh trạng thái góc trên bên trái.
        Người dùng luôn luôn ở bên Trái.
        """
        if frame_or_bottom is None:
            return None

        h, w = frame_or_bottom.shape[:2]
        # Bắt buộc phải là ảnh full màn hình (h >= 350) để tránh lấy nhầm top_bar
        if h < 350:
            return None

        bottom_area = frame_or_bottom[int(0.65 * h):int(0.98 * h), :]
        top_bar = frame_or_bottom[:int(0.20 * h), :] if top_img is None else top_img

        try:
            pil_bottom = Image.fromarray(cv2.cvtColor(bottom_area, cv2.COLOR_BGR2RGB))
            res = winocr.recognize_pil_sync(pil_bottom)
        except Exception:
            return None

        full_text = res.get('text', '')
        txt_upper = full_text.upper()

        # 1. Kiểm tra sự xuất hiện của chữ "HẾT GIỜ" ở phần DƯỚI màn hình (chính xác tuyệt đối)
        keywords = ["HET GIO", "HẾT GIỜ", "HETGIO", "FULL TIME", "FULLTIME"]
        is_het_gio = any(k in txt_upper for k in keywords)

        if not is_het_gio:
            words_text = []
            for l in res.get('lines', []):
                for wd in l.get('words', []):
                    w_clean = wd.get('text', '').upper().strip(".,;:\"' ")
                    if w_clean:
                        words_text.append(w_clean)
            if "HET" in words_text and any(w in words_text for w in ["GIO", "GLD", "GID", "GIỜ"]):
                is_het_gio = True

        if not is_het_gio:
            return None

        # 2. Đã phát hiện banner "HẾT GIỜ" ở dưới màn hình! Đọc tỉ số chung cuộc
        my_score = None
        opp_score = None

        # Cách A: Đọc trực tiếp từ bảng tỉ số ở top bar (vẫn hiển thị ở góc trên trái khi hết giờ)
        if top_bar is not None:
            try:
                tw = top_bar.shape[1]
                top_crop = top_bar[:, int(0.07 * tw):int(0.38 * tw)]
                res_top = winocr.recognize_pil_sync(Image.fromarray(cv2.cvtColor(top_crop, cv2.COLOR_BGR2RGB)))
                top_txt = res_top.get('text', '').replace('O', '0').replace('o', '0').replace('I', '1').replace('l', '1').replace('|', '1')
                m_top = re.search(r'\b(\d{1,2})\s*([7vV_\->:T~])\s*(\d{1,2})\b', top_txt)
                if m_top:
                    my_score = int(m_top.group(1))
                    opp_score = int(m_top.group(3))
                else:
                    m_merged = re.search(r'\b(\d)[7vV_\->:T~](\d)\b', top_txt)
                    if m_merged:
                        my_score = int(m_merged.group(1))
                        opp_score = int(m_merged.group(2))
            except Exception:
                pass

        # Cách B: Đọc từ banner phía dưới nếu chưa có
        if my_score is None or opp_score is None:
            norm_b = full_text.replace('O', '0').replace('o', '0').replace('I', '1').replace('l', '1').replace('|', '1')
            m_3 = re.search(r'\b(\d)[7vV_\->:T~](\d)\b', norm_b)
            if m_3:
                my_score = int(m_3.group(1))
                opp_score = int(m_3.group(2))
            else:
                m_sp = re.search(r'\b(\d{1,2})\s*([7vV_\->:T~])\s*(\d{1,2})\b', norm_b)
                if m_sp:
                    my_score = int(m_sp.group(1))
                    opp_score = int(m_sp.group(3))

        # Cách C: Fallback vào tỉ số đã ổn định trong suốt trận đấu
        if my_score is None or opp_score is None:
            my_score = self.confirmed_my_score
            opp_score = self.confirmed_opp_score

        # 3. Phân định kết quả Thắng - Thua - Hòa (Người dùng luôn ở bên Trái):
        if my_score > opp_score:
            result = "WIN"
            result_str = "🟢 THẮNG"
        elif my_score < opp_score:
            result = "LOSE"
            result_str = "🔴 THUA"
        else:
            result = "DRAW"
            result_str = "🟡 HÒA"

        return {
            "is_end": True,
            "my_score": my_score,
            "opp_score": opp_score,
            "result": result,
            "result_str": result_str,
            "raw_text": full_text
        }
