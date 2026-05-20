import re


DIGIT_MAP = {
    "O": "0",
    "Q": "0",
    "D": "0",
    "I": "1",
    "L": "1",
    "|": "1",
    "Z": "2",
    "S": "5",
    "B": "8",
    "G": "6",
}

LETTER_MAP = {
    "0": "O",
    "1": "I",
    "2": "Z",
    "5": "S",
    "6": "G",
    "8": "B",
}


def _to_digit(ch: str) -> str:
    return DIGIT_MAP.get(ch, ch)


def _to_letter(ch: str) -> str:
    return LETTER_MAP.get(ch, ch)


def _basic_clean(text: str) -> str:
    if text is None:
        return ""

    text = text.upper()
    text = text.replace(" ", "")
    text = text.replace("-", "")
    text = text.replace("_", "")
    text = text.replace(",", ".")
    text = text.replace(":", ".")
    text = text.replace(";", ".")

    # Bỏ toàn bộ ký tự lạ, chỉ giữ A-Z và 0-9
    text = re.sub(r"[^A-Z0-9]", "", text)

    return text


def _normalize_candidate(candidate: str):
    """
    Chuẩn hoá 1 chuỗi ứng viên thành dạng biển số compact.
    Ví dụ:
    50H45546
    77H90681
    19HT06548
    """
    if len(candidate) < 7 or len(candidate) > 10:
        return candidate, -10

    score = 0

    # 2 ký tự đầu là mã tỉnh/thành, bắt buộc là số
    p1 = _to_digit(candidate[0])
    p2 = _to_digit(candidate[1])

    if p1.isdigit() and p2.isdigit():
        score += 5
    else:
        score -= 8

    best_norm = ""
    best_score = -999

    # Biển có thể có 1 hoặc 2 ký tự seri sau mã tỉnh
    for series_len in [1, 2]:
        if 2 + series_len >= len(candidate):
            continue

        province = p1 + p2

        series_raw = candidate[2:2 + series_len]
        number_raw = candidate[2 + series_len:]

        if not (4 <= len(number_raw) <= 6):
            continue

        # Seri ưu tiên là chữ
        series = "".join(_to_letter(c) for c in series_raw)

        # Phần sau chủ yếu là số
        number = "".join(_to_digit(c) for c in number_raw)

        temp_score = score

        if series[0].isalpha():
            temp_score += 4
        else:
            temp_score -= 3

        if all(c.isalnum() for c in series):
            temp_score += 1

        if number.isdigit():
            temp_score += 5
        else:
            temp_score -= 5

        if 7 <= len(province + series + number) <= 10:
            temp_score += 2

        norm = province + series + number

        if temp_score > best_score:
            best_score = temp_score
            best_norm = norm

    if best_norm:
        return best_norm, best_score

    return candidate, score


def clean_plate_text(text: str) -> str:
    """
    Chuẩn hoá kết quả OCR.
    Hàm này sẽ:
    - Xoá ký tự rác
    - Tìm đoạn giống biển số nhất
    - Sửa nhầm O/Q/D -> 0, I/L -> 1, B -> 8 ở phần số
    """
    raw = _basic_clean(text)

    if not raw:
        return ""

    candidates = []

    # Tạo các đoạn ứng viên, dùng khi OCR bị dính ký tự rác ở đầu/cuối
    for length in range(7, 11):
        for start in range(0, len(raw) - length + 1):
            cand = raw[start:start + length]
            norm, score = _normalize_candidate(cand)

            # Ưu tiên đoạn xuất hiện sớm hơn nếu điểm bằng nhau
            candidates.append((score, -start, norm))

    if not candidates:
        norm, _ = _normalize_candidate(raw)
        return norm

    candidates.sort(reverse=True)
    best_score, _, best_text = candidates[0]

    # Nếu không tìm được ứng viên đủ tốt thì trả text đã clean cơ bản
    if best_score < 5:
        return raw

    return best_text


def plate_score(text: str) -> int:
    """
    Chấm điểm OCR sau khi đã chuẩn hoá.
    """
    raw = _basic_clean(text)

    if not raw:
        return -1

    score = 0

    if 7 <= len(raw) <= 10:
        score += 3

    if len(raw) >= 2 and raw[:2].isdigit():
        score += 4

    if len(raw) >= 3 and raw[2].isalpha():
        score += 3

    digit_count = sum(c.isdigit() for c in raw)
    alpha_count = sum(c.isalpha() for c in raw)

    if digit_count >= 5:
        score += 2

    if alpha_count >= 1:
        score += 1

    if is_possible_vietnam_plate(raw):
        score += 5

    return score


def is_possible_vietnam_plate(text: str) -> bool:
    """
    Check mềm biển số Việt Nam dạng compact.
    Hỗ trợ ví dụ:
    50H45546
    51G0143
    77H90686
    19HT06548
    """
    raw = _basic_clean(text)

    if not (7 <= len(raw) <= 10):
        return False

    # Mẫu mềm:
    # 2 số tỉnh/thành + 1 chữ cái + có thể thêm 1 ký tự seri + 4-6 số
    pattern = r"^\d{2}[A-Z][A-Z0-9]?\d{4,6}$"

    return re.fullmatch(pattern, raw) is not None