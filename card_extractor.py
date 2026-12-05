import os
import re
import sys
import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

ocr_engine = RapidOCR()

_POS_MAP = {
    'S': 'ST', '$T': 'ST', '5T': 'ST', 'T': 'ST', 'S1': 'ST',
    'CAN': 'CAM', 'CA': 'CAM', 'GAN': 'CAM',
    'CN': 'CM', 'OM': 'CM', 'GM': 'CM', '0M': 'CM',
    'CON': 'CDM', 'CDN': 'CDM', 'CD': 'CDM',
    'C8': 'CB', 'GB': 'CB', '_CB': 'CB', '0B': 'CB',
    'LE': 'LB', '1B': 'LB', 'IB': 'LB', 'L8': 'LB',
    'RE': 'RB', '18': 'RB', 'R8': 'RB',
    'OK': 'GK', 'CK': 'GK', '6K': 'GK'
}

_POSITIONS_LIST = {'ST', 'CF', 'RW', 'LW', 'CAM', 'CM', 'CDM', 'RM', 'LM', 'CB', 'LB', 'RB', 'LWB', 'RWB', 'GK'}
# Các mã viết tắt ngắn dễ trùng với tên cầu thủ/UI; chỉ nhận nếu có điểm phong độ hoặc thanh thể lực
_AMBIGUOUS_ALIASES = {'S', 'T', 'CA', 'CD', 'OK', 'RE', 'LE', 'CN', 'OM'}


def _parse_pos_and_rating(t_raw):
    """Tách nhãn vị trí và điểm phong độ (kể cả khi OCR gộp không dấu cách như 'ST6.5')."""
    parts = t_raw.split()
    if len(parts) >= 2:
        t_first = parts[0]
        inline_rating = bool(re.search(r'\d{1,2}\.\d', parts[1]))
        return t_first, inline_rating

    m = re.match(r'^([A-Z$0-9_]{1,4}?)\s*(\d{1,2}\.\d)$', t_raw)
    if m:
        return m.group(1), True
    return t_raw, False


def _has_stamina_bar_below(img_hsv, cx, cy, w, h):
    """Kiểm tra xem ngay dưới nhãn vị trí có thanh thể lực (xanh/vàng/đỏ) của thẻ trên sân hay không."""
    y1 = max(0, int(cy + 0.010 * h))
    y2 = min(img_hsv.shape[0], int(cy + 0.045 * h))
    x1 = max(0, int(cx - 0.025 * w))
    x2 = min(img_hsv.shape[1], int(cx + 0.085 * w))
    if y2 <= y1 or x2 <= x1:
        return False
    roi = img_hsv[y1:y2, x1:x2]
    # Thanh thể lực có độ bão hòa màu cao (S >= 100, V >= 100)
    sat_mask = (roi[:, :, 1] >= 100) & (roi[:, :, 2] >= 100)
    return int(np.count_nonzero(sat_mask)) >= max(12, int(0.03 * roi.shape[0] * roi.shape[1]))


def _extract_candidates(ocr_res, scale, w, h, img_hsv):
    """Trích xuất ứng viên vị trí trên sân từ kết quả OCR, phân biệt với nhãn OVR nhỏ trong thẻ."""
    if not ocr_res:
        return []

    ratings = []
    pos_tokens = []
    for box, text, score in ocr_res:
        t_raw = text.strip().upper()
        xs = [pt[0] for pt in box]
        ys = [pt[1] for pt in box]
        x_left = min(xs) / scale
        x_right = max(xs) / scale
        cx = (x_left + x_right) / 2.0
        cy = ((min(ys) + max(ys)) / 2.0) / scale
        if cx > 0.66 * w:
            continue

        # Bắt điểm phong độ bên cạnh vị trí thật trên sân (VD: '5.7', '6.0', '10.0')
        if re.search(r'\b\d{1,2}\.\d\b', t_raw):
            ratings.append((cx, cy))

        # Hỗ trợ trường hợp OCR gộp 'CAM 5.7' hoặc 'ST6.5' vào cùng 1 box
        t_first, inline_rating = _parse_pos_and_rating(t_raw)
        is_ambiguous = t_first in _AMBIGUOUS_ALIASES and t_first not in _POSITIONS_LIST
        t_clean = _POS_MAP.get(t_first, t_first)
        if t_clean in _POSITIONS_LIST:
            # Nếu box gộp cả rating, tâm của nhãn vị trí nằm ở phía trái box chứ không phải giữa box
            pos_cx = (x_left + min((x_right - x_left) * 0.5, 0.013 * w)) if inline_rating else cx
            pos_tokens.append((t_clean, pos_cx, cy, score, inline_rating, is_ambiguous))

    candidates = []
    for t_clean, cx, cy, score, inline_rating, is_ambiguous in pos_tokens:
        has_rating = inline_rating or any(
            abs(ry - cy) < 0.025 * h and 0 < (rx - cx) < 0.13 * w
            for rx, ry in ratings
        )
        has_stamina = _has_stamina_bar_below(img_hsv, cx, cy, w, h)
        is_pitch_label = has_rating or has_stamina

        # Không nhận mã viết tắt 1-2 ký tự dễ trùng tên cầu thủ nếu không có điểm/thanh thể lực
        if is_ambiguous and not is_pitch_label:
            continue

        # Nếu là nhãn OVR nhỏ bên trong thẻ (không có rating/stamina dưới nó, nhưng có thanh thể lực ~0.095*h phía dưới)
        is_mini_ovr = (not is_pitch_label) and _has_stamina_bar_below(img_hsv, cx, cy + 0.095 * h, w, h)

        # Thẻ nằm ngay phía trên nhãn vị trí thật dưới đáy thẻ; nếu là nhãn OVR nhỏ thì tâm thẻ gần ngay cy
        card_x = cx + (0.02 * w if t_clean in ('LB', 'CB', 'RB') else 0.03 * w)
        card_y = (cy + 0.01 * h) if is_mini_ovr else (cy - 0.09 * h)

        norm_x = max(0.03, min(0.63, card_x / w))
        norm_y = max(0.04, min(0.92, card_y / h))

        candidates.append({
            "pos": t_clean,
            "card_x": norm_x * w,
            "card_y": norm_y * h,
            "norm_x": norm_x,
            "norm_y": norm_y,
            "badge_x": cx,
            "badge_y": cy,
            "score": score,
            "has_rating": has_rating,
            "is_pitch_label": is_pitch_label,
        })
    return candidates


def _is_duplicate_or_mini_badge(cand, existing, w, h):
    """Kiểm tra ứng viên có trùng hoặc là nhãn vị trí OVR nhỏ bên trong thẻ cầu thủ hay không."""
    for f in existing:
        dist = np.hypot(cand["norm_x"] - f["norm_x"], cand["norm_y"] - f["norm_y"])
        if dist < 0.075:
            return True
        # Chỉ coi là nhãn OVR nhỏ trong thẻ nếu không có điểm phong độ (has_rating=False)
        # và nằm ngay phía trên một nhãn vị trí thật dưới đáy thẻ
        if not cand.get("has_rating", False):
            dx = abs(cand["badge_x"] - f["badge_x"]) / w
            dy = (f["badge_y"] - cand["badge_y"]) / h
            if dx < 0.065 and 0.05 < dy < 0.19:
                return True
    return False


def analyze_squad(image_path):
    img = cv2.imread(image_path)
    if img is None:
        return None, "Không thể đọc file ảnh"
    return analyze_squad_image(img)


def analyze_squad_image(img, fast=False):
    if img is None or getattr(img, "size", 0) == 0:
        return None, "Khung hình trống"

    h, w = img.shape[:2]
    img_hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    # Chỉ OCR vùng sân (66% bên trái) để tăng tốc rõ rệt trên máy yếu
    ocr_input = img[:, :int(w * 0.66)] if fast else img
    res, _ = ocr_engine(ocr_input)

    # 1. Băng ghế dự bị (cột bên phải)
    bench_slots = [
        {"id": "SUB_1", "name": "Dự bị 1", "norm_x": 0.748, "norm_y": 0.170},
        {"id": "SUB_2", "name": "Dự bị 2", "norm_x": 0.902, "norm_y": 0.170},
        {"id": "SUB_3", "name": "Dự bị 3", "norm_x": 0.748, "norm_y": 0.364},
        {"id": "SUB_4", "name": "Dự bị 4", "norm_x": 0.902, "norm_y": 0.364},
        {"id": "SUB_5", "name": "Dự bị 5", "norm_x": 0.748, "norm_y": 0.558},
        {"id": "SUB_6", "name": "Dự bị 6", "norm_x": 0.902, "norm_y": 0.558},
        {"id": "SUB_7", "name": "Dự bị 7", "norm_x": 0.748, "norm_y": 0.752},
    ]

    button_save = {"name": "LƯU", "norm_x": 0.904, "norm_y": 0.905}
    button_cancel = {"name": "HỦY BỎ", "norm_x": 0.740, "norm_y": 0.905}

    # 2. Quét các vị trí trên sân (ưu tiên nhãn có điểm phong độ / thanh thể lực bên dưới)
    raw_pitch = _extract_candidates(res, scale=1.0, w=w, h=h, img_hsv=img_hsv)

    # 3. Lọc trùng lặp & loại bỏ nhãn vị trí nhỏ nằm bên trong thẻ (phía trên nhãn thật)
    # Ưu tiên tuyệt đối nhãn có điểm phong độ (has_rating=True), sau đó tới nhãn dưới thẻ (badge_y lớn)
    raw_pitch.sort(key=lambda p: (p["has_rating"], p["is_pitch_label"], p["badge_y"]), reverse=True)
    filtered_players = []
    for p in raw_pitch:
        if not _is_duplicate_or_mini_badge(p, filtered_players, w, h):
            filtered_players.append(p)

    # 3b. Nếu vẫn thiếu người (< 11) và không ở chế độ fast, quét lại vùng sân phóng to 2x để bắt các nhãn chữ nhỏ/mờ
    if not fast and len(filtered_players) < 11:
        pitch_crop = img[:, :int(w * 0.66)]
        up_crop = cv2.resize(pitch_crop, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
        res_up, _ = ocr_engine(up_crop)
        up_cands = _extract_candidates(res_up, scale=2.0, w=w, h=h, img_hsv=img_hsv)
        up_cands.sort(key=lambda p: (p["has_rating"], p["is_pitch_label"], p["badge_y"]), reverse=True)
        for p in up_cands:
            if not _is_duplicate_or_mini_badge(p, filtered_players, w, h):
                filtered_players.append(p)

    # Giới hạn tối đa 11 cầu thủ chính thức trên sân (ưu tiên nhãn có rating/stamina)
    if len(filtered_players) > 11:
        filtered_players.sort(key=lambda p: (p["has_rating"], p["is_pitch_label"], p["score"]), reverse=True)
        filtered_players = filtered_players[:11]

    # 4. Sắp xếp từ hàng công xuống hàng thủ (theo Y), từ trái sang phải (theo X)
    filtered_players.sort(key=lambda p: (round(p['norm_y'], 1), p['norm_x']))

    # 5. Đặt tên và gán vị trí thông minh (Trái / Phải)
    pos_groups = {}
    for p in filtered_players:
        pos_groups.setdefault(p['pos'], []).append(p)

    final_players = []
    for pos, players in pos_groups.items():
        players.sort(key=lambda p: p['norm_x'])

        if len(players) == 1:
            p = players[0]
            p['label'] = pos
            p['name'] = pos
            final_players.append(p)
        elif len(players) == 2:
            players[0]['label'] = f"{pos} (Trái)"
            players[0]['name'] = f"{pos} (Trái)"
            players[1]['label'] = f"{pos} (Phải)"
            players[1]['name'] = f"{pos} (Phải)"
            final_players.extend(players)
        else:
            for i, p in enumerate(players):
                p['label'] = f"{pos} ({i+1})"
                p['name'] = f"{pos} ({i+1})"
                final_players.append(p)

    # Sắp xếp lại danh sách từ trên xuống dưới theo vị trí sân
    final_players.sort(key=lambda p: (p['card_y'], p['card_x']))

    return {
        "width": w,
        "height": h,
        "pitch_players": final_players,
        "bench_slots": bench_slots,
        "button_save": button_save,
        "button_cancel": button_cancel
    }, None


if __name__ == '__main__':
    for fn in ['sample_squad.png', 'sub_screen.png']:
        d, err = analyze_squad(fn)
        if d:
            print(f"\n--- {fn}: Nhận diện {len(d['pitch_players'])} cầu thủ ---")
            for p in d['pitch_players']:
                print(f" {p['label']:12s}: {p['name']:12s} at ({p['norm_x']:.3f}, {p['norm_y']:.3f})")
