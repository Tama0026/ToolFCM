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
        cx = ((box[0][0] + box[2][0]) / 2.0) / scale
        cy = ((box[0][1] + box[2][1]) / 2.0) / scale
        if cx > 0.66 * w:
            continue

        # Bắt điểm phong độ bên cạnh vị trí thật trên sân (VD: '5.7', '6.0', '10.0')
        if re.search(r'\b\d{1,2}\.\d\b', t_raw):
            ratings.append((cx, cy))

        # Hỗ trợ trường hợp OCR gộp 'CAM 5.7' vào cùng 1 box
        parts = t_raw.split()
        t_first = parts[0] if parts else t_raw
        t_clean = _POS_MAP.get(t_first, t_first)
        if t_clean in _POSITIONS_LIST:
            inline_rating = len(parts) >= 2 and bool(re.search(r'\d\.\d', parts[1]))
            pos_tokens.append((t_clean, cx, cy, score, inline_rating))

    candidates = []
    for t_clean, cx, cy, score, inline_rating in pos_tokens:
        has_rating = inline_rating or any(
            abs(ry - cy) < 0.025 * h and 0 < (rx - cx) < 0.13 * w
            for rx, ry in ratings
        )
        has_stamina = _has_stamina_bar_below(img_hsv, cx, cy, w, h)

        # Thẻ nằm ngay phía trên nhãn vị trí thật trên sân
        card_x = cx + (0.02 * w if t_clean in ('LB', 'CB', 'RB') else 0.03 * w)
        card_y = cy - (0.09 * h)

        candidates.append({
            "pos": t_clean,
            "card_x": card_x,
            "card_y": card_y,
            "norm_x": card_x / w,
            "norm_y": card_y / h,
            "badge_x": cx,
            "badge_y": cy,
            "score": score,
            "has_rating": has_rating,
            "is_pitch_label": has_rating or has_stamina,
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

    h, w = img.shape[:2]
    img_hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    res, _ = ocr_engine(img)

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

    # 3b. Nếu vẫn thiếu người (< 11), quét lại vùng sân phóng to 2x để bắt các nhãn chữ nhỏ/mờ
    if len(filtered_players) < 11:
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
