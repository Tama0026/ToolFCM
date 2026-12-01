import os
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

def analyze_squad(image_path):
    img = cv2.imread(image_path)
    if img is None:
        return None, "Không thể đọc file ảnh"

    h, w = img.shape[:2]
    res, _ = ocr_engine(img)

    # Từ điển ánh xạ nhận diện mờ (Fuzzy Mapping)
    # Ví dụ chữ ST bị OCR đọc nhầm thành 'S', '5T', '_CB', 'OM'
    pos_map = {
        'S': 'ST', '$T': 'ST', '5T': 'ST', 'T': 'ST', 'S1': 'ST',
        'CAN': 'CAM', 'CA': 'CAM', 'GAN': 'CAM',
        'CN': 'CM', 'OM': 'CM', 'GM': 'CM', '0M': 'CM',
        'CON': 'CDM', 'CDN': 'CDM', 'CD': 'CDM',
        'C8': 'CB', 'GB': 'CB', '_CB': 'CB', '0B': 'CB',
        'LE': 'LB', '1B': 'LB', 'IB': 'LB', 'L8': 'LB',
        'RE': 'RB', '18': 'RB', 'R8': 'RB',
        'OK': 'GK', 'CK': 'GK', '6K': 'GK'
    }

    positions_list = ['ST', 'CF', 'RW', 'LW', 'CAM', 'CM', 'CDM', 'RM', 'LM', 'CB', 'LB', 'RB', 'LWB', 'RWB', 'GK']
    raw_pitch = []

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

    # 2. Quét các vị trí trên sân
    if res:
        for box, text, score in res:
            t_raw = text.strip().upper()
            t_clean = pos_map.get(t_raw, t_raw)

            if t_clean in positions_list:
                center_x = (box[0][0] + box[2][0]) / 2
                center_y = (box[0][1] + box[2][1]) / 2

                # Bỏ qua nếu nằm ở cột bên phải (khu vực dự bị > 66% width)
                if center_x > 0.66 * w:
                    continue

                # Tọa độ thẻ cầu thủ nằm ngay phía trên nhãn vị trí
                card_x = center_x + (0.02 * w if t_clean in ['LB', 'CB', 'RB'] else 0.03 * w)
                card_y = center_y - (0.09 * h)

                raw_pitch.append({
                    "pos": t_clean,
                    "card_x": card_x,
                    "card_y": card_y,
                    "norm_x": card_x / w,
                    "norm_y": card_y / h,
                    "badge_x": center_x,
                    "badge_y": center_y,
                    "score": score
                })

    # 3. Lọc trùng lặp & loại bỏ nhãn vị trí nhỏ nằm bên trong thẻ (phía trên nhãn thật)
    filtered_players = []
    # Sắp xếp từ dưới lên trên để ưu tiên giữ nhãn thật nằm phía dưới thẻ
    raw_pitch.sort(key=lambda p: p['badge_y'], reverse=True)
    for p in raw_pitch:
        duplicate = False
        for f in filtered_players:
            dist = np.hypot(p['norm_x'] - f['norm_x'], p['norm_y'] - f['norm_y'])
            dx = abs(p['badge_x'] - f['badge_x']) / w
            dy = (f['badge_y'] - p['badge_y']) / h
            is_mini_badge = dx < 0.07 and 0.06 < dy < 0.16
            if dist < 0.08 or is_mini_badge:
                duplicate = True
                break
        if not duplicate:
            filtered_players.append(p)

    # 3b. Nếu vẫn thiếu người (< 11), quét lại vùng sân phóng to 2x để bắt các nhãn chữ nhỏ/mờ
    if len(filtered_players) < 11:
        pitch_crop = img[:, :int(w * 0.66)]
        up_crop = cv2.resize(pitch_crop, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
        res_up, _ = ocr_engine(up_crop)
        if res_up:
            for box, text, score in res_up:
                t_raw = text.strip().upper()
                t_clean = pos_map.get(t_raw, t_raw)
                if t_clean in positions_list:
                    center_x = ((box[0][0] + box[2][0]) / 2) / 2.0
                    center_y = ((box[0][1] + box[2][1]) / 2) / 2.0
                    card_x = center_x + (0.02 * w if t_clean in ['LB', 'CB', 'RB'] else 0.03 * w)
                    card_y = center_y - (0.09 * h)
                    norm_x = card_x / w
                    norm_y = card_y / h

                    is_dup_or_badge = False
                    for f in filtered_players:
                        dist = np.hypot(norm_x - f['norm_x'], norm_y - f['norm_y'])
                        # Bỏ qua nếu trùng hoặc là nhãn vị trí nhỏ nằm bên trong thẻ phía trên nhãn thật
                        is_mini_badge = abs(norm_x - f['norm_x']) < 0.04 and 0 < (f['badge_y'] - center_y) / h < 0.13
                        if dist < 0.08 or is_mini_badge:
                            is_dup_or_badge = True
                            break
                    if not is_dup_or_badge:
                        filtered_players.append({
                            "pos": t_clean,
                            "card_x": card_x,
                            "card_y": card_y,
                            "norm_x": norm_x,
                            "norm_y": norm_y,
                            "badge_x": center_x,
                            "badge_y": center_y,
                            "score": score
                        })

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
