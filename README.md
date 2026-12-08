# ⚽ Football Tracker — Phân Tích & Quản Lý Dữ Liệu Thể Thao

Ứng dụng Python hoàn chỉnh cho đề tài **Phân tích dữ liệu thể thao**, thực hiện theo kiến trúc:

**Nguồn dữ liệu (API football-data.org / Demo) → Thu thập (`fetch_data.py`) → Làm sạch (`clean.py`) → Cơ sở dữ liệu SQLite (`database.py`) & File CSV/JSON (`storage.py`) → Phân tích Pandas (`stats.py`) → Trực quan hóa Plotly (`charts.py`) → Ứng dụng Web tương tác Streamlit (`app.py`)**

---
### CHUẨN BỊ
## 1. Nguồn dữ liệu

- **API công khai:** [football-data.org v4](https://www.football-data.org) (free tier, giới hạn ~10 request/phút).
  - `/competitions/{code}/matches` — Lịch thi đấu & kết quả các trận đấu (`PL`, `PD`, `SA`, `BL1`, `CL`).
  - `/competitions/{code}/teams` — Thông tin đội bóng (`team_id`, `tla`, `crest`, `venue`, `founded`) và đội hình (`squad`).
  - `/competitions/{code}/scorers` — Thành tích cầu thủ ghi bàn, kiến tạo, số trận.
- **Chế độ dữ liệu mẫu (`DEMO`):** `sample_data.py` sinh sẵn bộ dữ liệu giả lập đầy đủ 3 thực thể (đội bóng, cầu thủ, trận đấu) kèm 9 bản ghi lỗi để kiểm thử bước làm sạch ngay cả khi không có mạng hay API key.

---

### 2. Cài đặt môi trường ảo (venv)

Nên chạy dự án trong môi trường ảo để tránh xung đột thư viện với các dự án khác. Yêu cầu: đã cài Python 3.10 trở lên.

### Bước 1: Tạo môi trường ảo
Mở terminal tại thư mục `football_tracker` và chạy:

```bash
python -m venv .venv
```
*(macOS / Linux dùng `python3 -m venv .venv`)*

### Bước 2: Kích hoạt môi trường ảo

- **Windows PowerShell:**
  ```powershell
  Set-ExecutionPolicy -Scope Process RemoteSigned
  .venv\Scripts\Activate.ps1
  ```
  *(Lệnh đầu chỉ cho phép chạy script trong cửa sổ terminal hiện tại, không đổi cài đặt hệ thống.)*
- **Windows Command Prompt (CMD):**
  ```cmd
  .venv\Scripts\activate.bat
  ```
- **macOS / Linux:**
  ```bash
  source .venv/bin/activate
  ```

Kích hoạt thành công khi đầu dòng lệnh xuất hiện `(.venv)`.

### Bước 3: Cài thư viện và chạy ứng dụng: Xem ở CHẠY DỰ ÁN

### Thoát môi trường ảo
```bash
deactivate
```

**Lưu ý:** Mỗi lần mở terminal mới, cần kích hoạt lại môi trường ảo (Bước 2) trước khi chạy `streamlit run app.py` hoặc `python main.py ...

### CHẠY DỰ ÁN
### Bước 1: Cài đặt thư viện
```bash
pip install -r requirements.txt
```
*(Gồm: `requests`, `pandas`, `streamlit`, `plotly`)*

### Bước 2: Cấu hình API Key (tùy chọn nếu chỉ xem dữ liệu sẵn có / Demo)
Đăng ký key miễn phí tại https://www.football-data.org/client/register, sau đó đặt biến môi trường:
- **Windows PowerShell:**
  ```powershell
  $env:FOOTBALL_API_KEY="key_cua_ban"
  ```
- **Windows Command Prompt (CMD):**
  ```cmd
  set FOOTBALL_API_KEY=key_cua_ban
  ```
- **macOS / Linux:**
  ```bash
  export FOOTBALL_API_KEY="key_cua_ban"
  ```
- *(Hoặc nhập trực tiếp API Key trong thanh bên của ứng dụng Streamlit, hoặc cấu hình trong `.streamlit/secrets.toml`)*

### Bước 3: Chạy giao diện Web Streamlit (Chế độ chính)
```bash
streamlit run app.py
```
Ứng dụng tự động khởi tạo `data/football.db` từ dữ liệu sẵn có (`PL` và `DEMO`) nên hoạt động ngay lập tức.

### Chạy bằng CLI (tùy chọn)
```bash
python main.py all --demo                 # Chạy pipeline mẫu & đồng bộ SQLite
python main.py all --comp PL              # Chạy với dữ liệu thật giải Premier League
python main.py search --team "arsenal" --status FINISHED --sort goals --desc --limit 10
python main.py sql --demo                 # Chạy truy vấn SQL phân tích
python main.py charts --demo              # Xuất biểu đồ Plotly ra file HTML (output/)
```

### Chạy kiểm thử tự động (Unit Test)
```bash
python -m unittest -v
```

---

## 3. Các chức năng chính trên Streamlit (`app.py`)

1. **📊 Dashboard Tổng Quan:** Chỉ số KPI (tổng trận, bàn thắng TB, tỷ lệ thắng sân nhà, số đội/cầu thủ), phân bố tỷ số, ghi bàn sân nhà vs sân khách, diễn biến điểm Top 6, Top ghi bàn & kiến tạo.
2. **🏆 Bảng Xếp Hạng & Hiệu Suất:** BXH động có thanh trượt **lọc theo khoảng vòng đấu**, biểu đồ diễn biến điểm/thứ hạng, phong độ 5 trận gần nhất + biểu đồ phong độ theo thời gian từng đội, Heatmap kết quả đối đầu.
3. **🛠️ Quản Lý Dữ Liệu (CRUD - SQLite):** Thêm, Xem, Sửa, Xóa, Tìm kiếm đầy đủ cho cả **3 bảng** `teams`, `players`, `matches`. Các bản ghi nhập/sửa thủ công (`source='manual'`) được bảo toàn khi đồng bộ lại từ API.
4. **🔍 Tra Cứu & Lọc:** Lọc trận đấu đa điều kiện (đội, trạng thái, vòng, khoảng ngày, số bàn tối thiểu), lọc cầu thủ, sắp xếp theo 5 tiêu chí và tải xuống file CSV (`utf-8-sig`).
5. **⚖️ So Sánh Đội & Cầu Thủ:** Đối đầu trực tiếp (Head-to-Head), bảng so sánh chỉ số, **biểu đồ Radar** & **cột nhóm** cho 2 đội bóng; so sánh hiệu suất cho 2 cầu thủ.
6. **🔄 Cập nhật dữ liệu thời gian thực:** Nút lấy API trực tiếp trong app (có cache `@st.cache_data(ttl=120)` để tránh vượt giới hạn free tier).

---

## 4. Cấu trúc Cơ sở dữ liệu (`schema.sql`)

```mermaid
erDiagram
    TEAMS ||--o{ PLAYERS : "has squad"
    TEAMS ||--o{ MATCHES : "plays home (home_team_id)"
    TEAMS ||--o{ MATCHES : "plays away (away_team_id)"

    TEAMS {
        int team_id PK
        text name
        text short_name
        text tla
        text crest
        text venue
        int founded
        text competition_code
        text source
    }
    PLAYERS {
        int player_id PK
        int team_id FK
        text name
        text position
        text nationality
        text date_of_birth
        int shirt_number
        int goals
        int assists
        int matches_played
        text competition_code
        text source
    }
    MATCHES {
        int match_id PK
        int matchday
        text match_date
        int home_team_id FK
        int away_team_id FK
        text home_team
        text away_team
        text status
        int home_score
        int away_score
        text competition_code
        text source
    }
```

---

## 5. Cấu trúc thư mục

| File | Vai trò |
|---|---|
| `app.py` | Ứng dụng web tương tác Streamlit (5 trang) |
| `config.py` | Cấu hình API key (`env` / `st.secrets`), giải đấu, đường dẫn |
| `fetch_data.py` | Thu thập dữ liệu từ API (`/matches`, `/teams`, `/scorers`) & xử lý lỗi |
| `sample_data.py` | Sinh dữ liệu giả lập đầy đủ 3 thực thể & 9 bản ghi lỗi mẫu |
| `models.py` | Dataclass `Team`, `Player`, `Match` |
| `clean.py` | Làm sạch, chuẩn hóa dữ liệu & chuyển sang DataFrame |
| `storage.py` | Lưu / đọc CSV và JSON (`utf-8-sig`) |
| `schema.sql` | Script DDL định nghĩa 3 bảng SQLite và khóa ngoại |
| `database.py` | Tầng SQLite: khởi tạo, đồng bộ API/manual, CRUD đầy đủ 3 bảng |
| `stats.py` | Phân tích thống kê bằng **Pandas** (`groupby`, `merge`, `pivot_table`) |
| `search.py` | Tìm kiếm, lọc đa điều kiện và sắp xếp theo 5 tiêu chí |
| `charts.py` | Vẽ biểu đồ tương tác bằng **Plotly** |
| `bonus_sql.py` | Truy vấn SQL nâng cao (CTE, `UNION ALL`, `ROW_NUMBER()`) |
| `main.py` | Giao diện dòng lệnh (CLI) điều phối pipeline |
| `test_pipeline.py` | Bộ kiểm thử tự động (`unittest`) |
| `REPORT.md` | Tài liệu báo cáo ngắn tổng hợp & sơ đồ hệ thống |

---

## 6. Triển khai lên Streamlit Community Cloud & Lưu ý bảo mật

1. Trước khi commit/push, chạy `python main.py all --comp PL` (với API key của bạn) hoặc bấm **🌐 Lấy API** trong app để nạp đủ `teams_PL.json`, `scorers_PL.json` và `data/football.db` (có đầy đủ đội bóng, cầu thủ, trận đấu giải thật).
2. Đẩy thư mục `football_tracker_v2` lên GitHub (giữ sẵn `data/football.db` và `data/raw/*`).
3. Truy cập [share.streamlit.io](https://share.streamlit.io), chọn repo và đặt **Main file path** là `app.py` (hoặc `football_tracker_v2/app.py`).
4. Vào **App settings → Secrets** và dán:
   ```toml
   FOOTBALL_API_KEY = "api_key_cua_ban"
   ADMIN_PIN = "ma_pin_bao_ve_tuy_chon"
   ```
5. **Lưu ý về lưu trữ khi deploy:**
   - API key nằm hoàn toàn phía server (`st.secrets`), **không** hiển thị hay điền sẵn xuống trình duyệt.
   - Ổ đĩa trên Streamlit Community Cloud mang tính tạm thời (ephemeral): dữ liệu CRUD thêm/sửa/xóa trên bản web công khai sẽ tồn tại trong phiên chạy hiện tại và đặt lại về đúng file `data/football.db` đã commit khi container khởi động lại.

