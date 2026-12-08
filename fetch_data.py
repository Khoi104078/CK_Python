"""
fetch_data.py - Thu thập dữ liệu bóng đá từ API football-data.org (v4).

Hỗ trợ 3 endpoint miễn phí (free tier):
    - /competitions/{code}/matches  (lịch thi đấu & kết quả)
    - /competitions/{code}/teams    (danh sách đội bóng + đội hình squad)
    - /competitions/{code}/scorers  (danh sách vua phá lưới: bàn thắng, kiến tạo)

Xử lý đầy đủ các trường hợp lỗi mạng / API:
    - Thiếu API key, hết thời gian chờ (Timeout), mất mạng, lỗi SSL
    - HTTP 401/403 (key sai), 404 (sai mã giải), 429 (quá giới hạn), 5xx (lỗi server)
    - Phản hồi không phải JSON, thiếu khóa dữ liệu, danh sách rỗng
"""
import json
import os
import time
from typing import Optional

import requests

import config


class FetchError(Exception):
    """Lỗi khi lấy dữ liệu (thông báo đã viết sẵn cho người dùng đọc)."""


def raw_path(competition: str, kind: str = "matches") -> str:
    return os.path.join(config.RAW_DIR, f"{kind}_{competition}.json")


def _validate_payload(data, key: str = "matches") -> None:
    """Kiểm tra dữ liệu API trả về có đúng định dạng và không rỗng."""
    if not isinstance(data, dict):
        raise FetchError("API trả về dữ liệu sai định dạng (không phải đối tượng JSON).")
    if key not in data or not isinstance(data[key], list):
        raise FetchError(f"Phản hồi thiếu danh sách '{key}' (sai định dạng).")
    if key == "matches" and len(data[key]) == 0:
        raise FetchError("API trả về danh sách trận đấu RỖNG (giải/mùa này chưa có dữ liệu).")


def save_raw(data: dict, competition: str, kind: str = "matches") -> str:
    os.makedirs(config.RAW_DIR, exist_ok=True)
    path = raw_path(competition, kind)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


def load_raw(competition: str, kind: str = "matches") -> dict:
    """Đọc lại JSON thô đã lưu (dùng cho bước làm sạch hoặc khi không có mạng)."""
    path = raw_path(competition, kind)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise FetchError(f"Chưa có dữ liệu thô: {path}. Hãy chạy 'python main.py fetch' trước.")
    except json.JSONDecodeError as e:
        raise FetchError(f"File dữ liệu thô bị hỏng ({path}): {e}")
    _validate_payload(data, key=kind)
    return data


def _request_json(url: str, competition: str, expected_key: str,
                  params: Optional[dict] = None, api_key: Optional[str] = None) -> dict:
    """Hàm dùng chung gọi API football-data.org với cơ chế retry và bắt lỗi chuẩn."""
    key = config.API_KEY if api_key is None else api_key
    if not key:
        raise FetchError(
            "Chưa có API key. Đăng ký miễn phí tại football-data.org rồi đặt biến môi trường:\n"
            '    PowerShell: $env:FOOTBALL_API_KEY="key_cua_ban"\n'
            '    CMD       : set FOOTBALL_API_KEY=key_cua_ban\n'
            '    macOS/Linux: export FOOTBALL_API_KEY="key_cua_ban"\n'
            "Hoặc chạy thử không cần key: python main.py all --demo"
        )

    headers = {"X-Auth-Token": key}
    last_error = "không rõ nguyên nhân"

    for attempt in range(1, config.MAX_RETRIES + 1):
        wait = config.RETRY_WAIT * attempt
        try:
            resp = requests.get(url, headers=headers, params=params or {},
                                timeout=config.REQUEST_TIMEOUT)
        except requests.exceptions.SSLError as e:
            last_error = f"lỗi chứng chỉ SSL (kiểm tra giờ hệ thống / VPN / antivirus): {e}"
        except requests.exceptions.Timeout:
            last_error = f"hết thời gian chờ ({config.REQUEST_TIMEOUT}s)"
        except requests.exceptions.ConnectionError as e:
            last_error = f"không kết nối được mạng/máy chủ: {e}"
        except requests.exceptions.RequestException as e:
            raise FetchError(f"Lỗi request không xác định: {e}")
        else:
            code = resp.status_code
            if code == 200:
                try:
                    data = resp.json()
                except ValueError:
                    raise FetchError("API trả về nội dung KHÔNG phải JSON (sai định dạng).")
                _validate_payload(data, key=expected_key)
                return data
            if code in (401, 403):
                raise FetchError(f"HTTP {code}: API key sai hoặc không có quyền với giải '{competition}'.")
            if code == 404:
                raise FetchError(f"HTTP 404: không tìm thấy giải '{competition}' (sai mã giải?).")
            if code == 429:
                last_error = "HTTP 429: vượt giới hạn số request (free tier ~10 request/phút)"
                try:
                    wait = max(wait, int(resp.headers.get("Retry-After", 0)))
                except ValueError:
                    pass
            elif 500 <= code < 600:
                last_error = f"HTTP {code}: lỗi phía máy chủ"
            else:
                raise FetchError(f"HTTP {code}: phản hồi không mong đợi.")

        if attempt < config.MAX_RETRIES:
            print(f"[fetch] Lần {attempt}/{config.MAX_RETRIES} lỗi ({last_error}); thử lại sau {wait}s...")
            time.sleep(wait)

    raise FetchError(f"Thất bại sau {config.MAX_RETRIES} lần thử: {last_error}")


def fetch_matches(competition: str = config.DEFAULT_COMPETITION,
                  season: Optional[int] = None,
                  api_key: Optional[str] = None) -> dict:
    """Gọi API lấy toàn bộ trận đấu của 1 giải."""
    url = f"{config.BASE_URL}/competitions/{competition}/matches"
    params = {"season": season} if season else {}
    return _request_json(url, competition, "matches", params=params, api_key=api_key)


def fetch_teams(competition: str = config.DEFAULT_COMPETITION,
                season: Optional[int] = None,
                api_key: Optional[str] = None) -> dict:
    """Gọi API lấy danh sách đội bóng và đội hình cầu thủ (squad) của 1 giải."""
    url = f"{config.BASE_URL}/competitions/{competition}/teams"
    params = {"season": season} if season else {}
    return _request_json(url, competition, "teams", params=params, api_key=api_key)


def fetch_scorers(competition: str = config.DEFAULT_COMPETITION,
                  season: Optional[int] = None,
                  limit: int = 30,
                  api_key: Optional[str] = None) -> dict:
    """Gọi API lấy danh sách vua phá lưới (bàn thắng, kiến tạo, số trận)."""
    url = f"{config.BASE_URL}/competitions/{competition}/scorers"
    params = {"limit": limit}
    if season:
        params["season"] = season
    return _request_json(url, competition, "scorers", params=params, api_key=api_key)


def fetch_and_save(competition: str = config.DEFAULT_COMPETITION,
                   api_key: Optional[str] = None) -> dict:
    data = fetch_matches(competition, api_key=api_key)
    path = save_raw(data, competition, "matches")
    print(f"[fetch] Đã lấy {len(data['matches'])} bản ghi trận đấu thô -> {path}")
    return data


def fetch_all_and_save(competition: str = config.DEFAULT_COMPETITION,
                       api_key: Optional[str] = None) -> dict:
    """Thu thập trọn bộ matches, teams và scorers (tối đa 3 request/lần cập nhật)."""
    result = {"matches": fetch_and_save(competition, api_key=api_key)}

    try:
        teams_data = fetch_teams(competition, api_key=api_key)
        save_raw(teams_data, competition, "teams")
        result["teams"] = teams_data
    except FetchError as e:
        print(f"[fetch] Cảnh báo không lấy được danh sách đội chi tiết: {e}")

    try:
        scorers_data = fetch_scorers(competition, api_key=api_key)
        save_raw(scorers_data, competition, "scorers")
        result["scorers"] = scorers_data
    except FetchError as e:
        print(f"[fetch] Cảnh báo không lấy được danh sách cầu thủ ghi bàn: {e}")

    return result
