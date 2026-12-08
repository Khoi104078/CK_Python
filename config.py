"""
config.py - Cấu hình chung của project.

API key miễn phí: https://www.football-data.org/client/register
Đặt biến môi trường trước khi chạy:
    - Windows PowerShell : $env:FOOTBALL_API_KEY="key_cua_ban"
    - Windows CMD        : set FOOTBALL_API_KEY=key_cua_ban
    - macOS / Linux      : export FOOTBALL_API_KEY="key_cua_ban"
    - Streamlit Cloud    : thêm FOOTBALL_API_KEY = "key_cua_ban" vào Secrets
"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# --- Nguồn dữ liệu ---
API_KEY = os.environ.get("FOOTBALL_API_KEY", "")
BASE_URL = "https://api.football-data.org/v4"

COMPETITIONS = {
    "PL": "Premier League",
    "PD": "La Liga",
    "SA": "Serie A",
    "BL1": "Bundesliga",
    "CL": "Champions League",
}
DEFAULT_COMPETITION = "PD"   # đổi giải đấu ở đây (hoặc dùng --comp khi chạy)

# --- Xử lý lỗi mạng ---
REQUEST_TIMEOUT = 15   # giây chờ tối đa cho mỗi request
MAX_RETRIES = 3        # số lần thử lại khi lỗi mạng / 429 / 5xx
RETRY_WAIT = 5         # giây chờ giữa các lần thử (nhân theo số lần thử)

# --- Thư mục & file dữ liệu ---
RAW_DIR = os.path.join(BASE_DIR, "data", "raw")              # JSON thô từ API
PROCESSED_DIR = os.path.join(BASE_DIR, "data", "processed")  # CSV/JSON đã làm sạch
OUTPUT_DIR = os.path.join(BASE_DIR, "output")                # biểu đồ, xuất file
DB_PATH = os.path.join(BASE_DIR, "data", "football.db")      # cơ sở dữ liệu SQLite
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")           # schema SQL chuẩn


def resolve_api_key(override: str = "") -> str:
    """Lấy API key theo thứ tự ưu tiên: input người dùng -> env var -> Streamlit secrets."""
    if override and override.strip():
        return override.strip()
    if API_KEY and API_KEY.strip():
        return API_KEY.strip()
    env_key = os.environ.get("FOOTBALL_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        import streamlit as st
        secret_key = st.secrets.get("FOOTBALL_API_KEY", "")
        if secret_key:
            return str(secret_key).strip()
    except Exception:
        pass
    return ""


def resolve_admin_pin() -> str:
    """Lấy mã PIN quản trị (tùy chọn) để bảo vệ nút cập nhật API khi deploy công khai."""
    env_pin = os.environ.get("ADMIN_PIN", "").strip()
    if env_pin:
        return env_pin
    try:
        import streamlit as st
        secret_pin = st.secrets.get("ADMIN_PIN", "")
        if secret_pin:
            return str(secret_pin).strip()
    except Exception:
        pass
    return ""
