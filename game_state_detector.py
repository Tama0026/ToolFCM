import cv2
import re
import numpy as np
from PIL import Image

try:
    import winocr as _winocr
except Exception:
    _winocr = None


class GameStateDetector:
    def __init__(self, on_log=None):
        self.on_log = on_log
        self._ocr_warned = False
        self._winocr_lang = None
        self._winocr_failed = False
        self._rapid_ocr = None
        self._init_ocr()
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
        self.last_valid_minute = None

    def _log_once(self, msg):
        if not self._ocr_warned:
            self._ocr_warned = True
            if self.on_log:
                self.on_log(msg)
            else:
                print(msg)

    def _init_ocr(self):
        """Khởi tạo WinOCR với ngôn ngữ khả dụng, hoặc chuẩn bị fallback RapidOCR."""
        if _winocr is None:
            self._winocr_failed = True
            return

        # Dò ngôn ngữ OCR có sẵn trên Windows (tránh lỗi khi máy không cài gói 'en')
        preferred = ["en", "en-US", "en-GB"]
        available_tags = []
        try:
            from winsdk.windows.media.ocr import OcrEngine
            available_tags = [lang.language_tag for lang in OcrEngine.available_recognizer_languages]
        except Exception:
            pass

        if available_tags:
            for tag in preferred:
                if tag in available_tags:
                    self._winocr_lang = tag
                    break
            if not self._winocr_lang:
                for tag in available_tags:
                    if tag.lower().startswith("en"):
                        self._winocr_lang = tag
                        break
            if not self._winocr_lang:
                self._winocr_lang = available_tags[0]
        else:
            self._winocr_lang = "en"

    def _get_rapid_ocr(self):
        if self._rapid_ocr is None:
            from rapidocr_onnxruntime import RapidOCR
            self._rapid_ocr = RapidOCR()
        return self._rapid_ocr

    def _recognize_ocr(self, bgr_img):
        """
        Nhận diện văn bản thống nhất: ưu tiên WinOCR (~2ms),
        tự động chuyển sang RapidOCR nếu WinOCR chưa cài hoặc thiếu gói ngôn ngữ Windows.
        """
        if bgr_img is None or bgr_img.size == 0:
            return {"text": "", "lines": []}

        # 1. Thử WinOCR nếu khả dụng
        if _winocr is not None and not self._winocr_failed:
            try:
                pil_img = Image.fromarray(cv2.cvtColor(bgr_img, cv2.COLOR_BGR2RGB))
                lang = self._winocr_lang or "en"
                try:
                    return _winocr.recognize_pil_sync(pil_img, lang=lang)
                except TypeError:
                    return _winocr.recognize_pil_sync(pil_img)
            except Exception as e:
                self._winocr_failed = True
                self._log_once(
                    f"⚠️ WinOCR không khả dụng trên máy này ({e}). Đã tự động chuyển sang RapidOCR dự phòng!"
                )

        # 2. Fallback sang RapidOCR (hoạt động offline 100%, không phụ thuộc Windows Language Pack)
        try:
            ocr = self._get_rapid_ocr()
            img_in = bgr_img
            h, w = img_in.shape[:2]
            if h < 64:
                scale = max(2, int(np.ceil(64 / max(1, h))))
                img_in = cv2.resize(img_in, (w * scale, h * scale), interpolation=cv2.INTER_CUBIC)
            else:
                scale = 1

            res, _ = ocr(img_in)
            if not res:
                return {"text": "", "lines": []}

            words = []
            texts = []
            for item in res:
                box, txt, _score = item
                txt_str = str(txt).strip()
                if not txt_str:
                    continue
                xs = [pt[0] for pt in box]
                x_min = min(xs) / scale
                width = (max(xs) - min(xs)) / scale
                words.append({
                    "text": txt_str,
                    "bounding_rect": {"x": x_min, "width": width},
                })
                texts.append(txt_str)

            return {
                "text": " ".join(texts),
                "lines": [{"words": words}],
            }
        except Exception as e:
            self._log_once(f"❌ Lỗi nhận diện OCR (cả WinOCR và RapidOCR): {e}")
            return {"text": "", "lines": []}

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

        left_score = None
        right_score = None

        try:
            res = self._recognize_ocr(crop)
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
        min_green = max(60, int(0.005 * crop_time.shape[0] * crop_time.shape[1]))
        if green_count < min_green:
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
        try:
            res_win = self._recognize_ocr(crop_time)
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

    def is_in_sub_screen(self, frame):
        """
        Kiểm tra xem màn hình hiện tại có đang mở bảng thay người hay không
        dựa vào nút [HỦY BỎ] / [LƯU] ở góc dưới bên phải (y: 84% -> 97%, x: 65% -> 99%).
        """
        if frame is None or frame.shape[0] < 200 or frame.shape[1] < 300:
            return False
        h, w = frame.shape[:2]
        crop = frame[int(0.84 * h):int(0.97 * h), int(0.65 * w):int(0.99 * w)]
        keywords = ("LƯU", "LUU", "LU'U", "HỦY", "HUY", "HUYBO", "SAVE", "CANCEL")
        try:
            # Ưu tiên RapidOCR vì nhận diện nút UI tiếng Việt (HỦY BỎ / LƯU) chính xác hơn WinOCR
            ocr = self._get_rapid_ocr()
            res, _ = ocr(crop)
            if res:
                txt = " ".join(str(item[1]).upper() for item in res)
                if any(k in txt for k in keywords):
                    return True
        except Exception:
            pass
        try:
            res_w = self._recognize_ocr(crop)
            txt_w = res_w.get("text", "").upper()
            return any(k in txt_w for k in keywords)
        except Exception:
            return False

    @staticmethod
    def _strip_accents(text):
        """Chuyển tiếng Việt có dấu sang không dấu viết hoa để so khớp OCR ổn định."""
        import unicodedata
        nfkd = unicodedata.normalize("NFKD", text)
        no_marks = "".join(c for c in nfkd if not unicodedata.combining(c))
        return no_marks.replace("Đ", "D").replace("đ", "d").upper()

    def detect_recovery_screen(self, frame):
        """
        Nhận diện màn hình hiện tại trong quy trình khôi phục tìm trận FC Mobile VN:
        Trả về (state, tap_norm_xy, description):
        - IN_MATCH: đã vào trận
        - AUTO_MATCH_DIALOG: hộp thoại 'CÀI ĐẶT TỰ ĐỘNG GHÉP TRẬN' -> bấm 'LƯU VÀ BẮT ĐẦU'
        - MANAGER_MODE_LOBBY: sảnh 'ĐẤU GIẢ LẬP' -> bấm 'TỰ ĐỘNG'
        - RANKED_TAB: tab 'ĐẤU XẾP HẠNG' -> bấm 'ĐẤU GIẢ LẬP'
        - PLAY_MENU: màn hình 'CHƠI' -> bấm 'ĐẤU XẾP HẠNG'
        - POPUP_BUTTON: thông báo / nhận vật phẩm / gói vật phẩm -> bấm nút xác nhận/skip
        - MAIN_LOBBY: sảnh chính -> bấm 'CHƠI'
        - HOME_LAUNCHER: màn hình chính LDPlayer -> bấm icon 'FC Mobile VN'
        - LOADING / UNKNOWN: đang tải hoặc màn hình chuyển tiếp
        """
        if frame is None or frame.size == 0:
            return "UNKNOWN", None, "Khung hình trống"

        # 0. Kiểm tra xem đã vào trận đấu chưa
        h, w = frame.shape[:2]
        top_bar = frame[:int(0.20 * h), :]
        top_state = self.analyze_top_bar(top_bar)
        if top_state.get("in_match"):
            return "IN_MATCH", None, "Đã vào trận đấu"

        # Kiểm tra màn hình đen / đang tải
        if float(np.mean(frame)) < 10.0:
            return "LOADING", None, "Đang tải game..."

        # OCR toàn màn hình (thu nhỏ về tối đa 1280px chiều rộng để chạy cực nhanh)
        img_in = frame
        scale = 1.0
        if w > 1280:
            scale = 1280.0 / w
            img_in = cv2.resize(frame, (1280, int(h * scale)), interpolation=cv2.INTER_AREA)

        try:
            ocr = self._get_rapid_ocr()
            res, _ = ocr(img_in)
        except Exception:
            res = None

        if not res:
            return "UNKNOWN", None, "Không có chữ trên màn hình"

        tokens = []
        for box, txt, _score in res:
            clean = self._strip_accents(str(txt).strip())
            compact = re.sub(r"[^A-Z0-9]", "", clean)
            if not compact:
                continue
            cx = ((box[0][0] + box[2][0]) / 2.0) / (w * scale)
            cy = ((box[0][1] + box[2][1]) / 2.0) / (h * scale)
            tokens.append({"text": clean, "compact": compact, "cx": cx, "cy": cy})

        full_compact = " ".join(t["compact"] for t in tokens)

        def _find_token(patterns, min_x=0.0, max_x=1.0, min_y=0.0, max_y=1.0):
            for t in tokens:
                if not (min_x <= t["cx"] <= max_x and min_y <= t["cy"] <= max_y):
                    continue
                for pat in patterns:
                    if re.search(pat, t["compact"]):
                        return (t["cx"], t["cy"])
            return None

        # 1. Hộp thoại CÀI ĐẶT TỰ ĐỘNG GHÉP TRẬN -> bấm LƯU VÀ BẮT ĐẦU
        if "CAIDATTUDONG" in full_compact or "LUUVABATDAU" in full_compact or "XOATATCA" in full_compact:
            pt = _find_token([r"LUUVABATDAU", r"BATDAU"], min_x=0.45, min_y=0.80)
            return "AUTO_MATCH_DIALOG", pt or (0.64, 0.92), "Bấm [LƯU VÀ BẮT ĐẦU]"

        # 2. Thông báo / Gói vật phẩm / Popup xác nhận (ưu tiên kiểm tra trước sảnh chính vì popup đè lên sảnh)
        # 2a. Góc dưới bên phải: MỞ TẤT CẢ / MỞ / BỎ QUA / TIẾP TỤC / XÁC NHẬN / SKIP (màn hình mở thẻ/gói vật phẩm)
        pt_br = _find_token(
            [r"MOTATCA", r"^MO$", r"BOQUA", r"^SKIP$", r"TIEPTUC", r"XACNHAN"],
            min_x=0.60, min_y=0.80
        )
        if pt_br:
            return "POPUP_BUTTON", pt_br, "Bấm nút Mở / Tiếp tục / Skip ở góc dưới phải"
        if any(k in full_compact for k in ("GOIVATPHAM", "CHAMDETIEPTUC", "CHAMDEDONG")):
            return "POPUP_BUTTON", (0.84, 0.94), "Bấm góc dưới phải để mở/bỏ qua gói vật phẩm"

        # 2b. Nút giữa màn hình: NHẬN / XÁC NHẬN / ĐỒNG Ý / CONFIRM / OK (trên popup)
        if any(k in full_compact for k in ("VATPHAMCHUANHAN", "NHANVATPHAM", "THONGBAO", "MATKETNOI", "THULAI")):
            pt_mid = _find_token(
                [r"^NHAN$", r"XACNHAN", r"DONGY", r"THULAI", r"CONFIRM", r"^OK$"],
                min_x=0.20, max_x=0.80, min_y=0.45, max_y=0.85
            )
            return "POPUP_BUTTON", pt_mid or (0.48, 0.65), "Bấm nút xác nhận thông báo giữa màn hình"

        pt_confirm_mid = _find_token(
            [r"^NHAN$", r"^XACNHAN$", r"^DONGY$", r"^CONFIRM$", r"^OK$", r"^DONG$"],
            min_x=0.25, max_x=0.75, min_y=0.50, max_y=0.82
        )
        if pt_confirm_mid:
            return "POPUP_BUTTON", pt_confirm_mid, "Bấm nút xác nhận thông báo"

        # 2c. Banner sự kiện / Welcome Back / Quảng cáo có nút X ở góc trên bên phải (tránh bấm nhầm GO NOW / XEM NGAY)
        if any(k in full_compact for k in ("WELCOMEBACK", "GONOW", "XEMNGAY", "DINGAY", "MUANGAY", "SUKIENMOI")):
            pt_x = _find_token([r"^[X×]$"], min_x=0.88, max_x=0.99, min_y=0.02, max_y=0.18)
            return "POPUP_CLOSE_X", pt_x or (0.96, 0.08), "Bấm dấu [X] góc trên phải để đóng banner sự kiện"

        # 3. Giao diện trước khi tìm trận ĐẤU GIẢ LẬP -> bấm TỰ ĐỘNG
        if "DAUGIALAP" in full_compact and ("TUDONG" in full_compact or "CHIENTHUAT" in full_compact or "DOICUATOI" in full_compact):
            pt = _find_token([r"TUDONG"], min_x=0.50, max_x=0.78, min_y=0.85)
            return "MANAGER_MODE_LOBBY", pt or (0.65, 0.94), "Bấm [TỰ ĐỘNG] trong Đấu Giả Lập"

        # 4. Tab ĐẤU XẾP HẠNG -> bấm ĐẤU GIẢ LẬP
        if "DAUGIALAP" in full_compact and ("TANCONGNHANH" in full_compact or "DAUDINHCAO" in full_compact or "TRANDAUNHANH" in full_compact):
            pt = _find_token([r"DAUGIALAP"], min_x=0.45, max_x=0.75, min_y=0.15, max_y=0.80)
            return "RANKED_TAB", pt or (0.60, 0.50), "Chọn [ĐẤU GIẢ LẬP]"

        # 5. Màn hình CHƠI (tab ĐỀ XUẤT) -> bấm ĐẤU XẾP HẠNG ở thanh dưới
        if "DAUXEPHANG" in full_compact or ("SUKIENNOIBAT" in full_compact and "DAUVOINGUOICHOI" in full_compact):
            pt = _find_token([r"DAUXEPHANG"], min_y=0.85)
            return "PLAY_MENU", pt or (0.31, 0.94), "Chọn tab [ĐẤU XẾP HẠNG]"

        # 6. Sảnh chính -> bấm CHƠI
        if any(k in full_compact for k in ("NHIEMVU", "HUYHIEUDOI", "CAULACBO", "CUAHANG", "HOATDONG", "CHOINGAY")):
            pt = _find_token([r"^CHOI$"], min_x=0.68, min_y=0.58, max_y=0.86)
            return "MAIN_LOBBY", pt or (0.83, 0.72), "Bấm [CHƠI] ở sảnh chính"

        # 7. Màn hình chính LDPlayer Launcher -> mở FC Mobile VN
        if "FCMOBILE" in full_compact and ("CUAHANGLD" in full_compact or "SYSTEMAPPS" in full_compact or "SEARCHGAMES" in full_compact):
            pt = _find_token([r"FCMOBILE"], min_y=0.15, max_y=0.65)
            if pt:
                return "HOME_LAUNCHER", (pt[0], max(0.15, pt[1] - 0.06)), "Mở ứng dụng FC Mobile VN"
            return "HOME_LAUNCHER", (0.35, 0.30), "Mở ứng dụng FC Mobile VN"

        # 8. Bất kỳ banner/popup nào khác che mất nút CHƠI và có dấu X / × ở góc trên phải
        pt_x = _find_token([r"^[X×]$"], min_x=0.88, max_x=0.99, min_y=0.02, max_y=0.20)
        if pt_x:
            return "POPUP_CLOSE_X", pt_x, "Bấm dấu [X] góc trên phải để đóng banner"

        return "UNKNOWN", None, "Đang chờ màn hình ổn định"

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
            res = self._recognize_ocr(bottom_area)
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
                res_top = self._recognize_ocr(top_crop)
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
