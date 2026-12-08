# BÁO CÁO ĐỀ TÀI: PHÂN TÍCH DỮ LIỆU THỂ THAO (FOOTBALL TRACKER)

## 1. Giới thiệu bài toán
Trong phân tích bóng đá hiện đại, dữ liệu lịch thi đấu, kết quả, đội bóng và thành tích cầu thủ thường nằm phân tán dưới dạng JSON thô từ API, khó tra cứu trực quan và thiếu công cụ theo dõi hiệu suất theo thời gian.

Đề tài xây dựng ứng dụng **Football Tracker** bằng Python nhằm tự động hóa quy trình từ thu thập dữ liệu bóng đá trực tuyến, làm sạch bản ghi lỗi, lưu trữ vào cơ sở dữ liệu quan hệ SQLite, phân tích thống kê bằng Pandas đến trực quan hóa tương tác và quản lý CRUD trên giao diện web Streamlit.

---

## 2. Nguồn dữ liệu & Quy trình xử lý

### 2.1. Nguồn dữ liệu
- **API công khai:** [football-data.org REST API v4](https://www.football-data.org)
  - Endpoint `GET /v4/competitions/{code}/matches`: Lịch thi đấu, kết quả toàn mùa.
  - Endpoint `GET /v4/competitions/{code}/teams`: Thông tin chi tiết đội bóng (ID, tên viết tắt TLA, logo crest, sân vận động, năm thành lập) và danh sách đội hình (`squad`).
  - Endpoint `GET /v4/competitions/{code}/scorers`: Thống kê bàn thắng, kiến tạo, số trận của cầu thủ.
- **Dữ liệu cục bộ & Demo:** Hỗ trợ lưu bản chụp JSON thô (`data/raw/`) và bộ dữ liệu giả lập (`sample_data.py`) chứa cả bản ghi bẩn/lỗi có chủ đích để kiểm thử quy trình làm sạch khi ngoại tuyến.

### 2.2. Kiến trúc Pipeline
```
Web API (football-data.org)
   │
   ▼  fetch_data.py (retry, bắt lỗi HTTP 401/403/404/429/5xx, Timeout, SSL, JSON sai)
JSON thô (data/raw/*.json)
   │
   ▼  clean.py + models.py (chuẩn hóa tên/ngày/tỷ số, nhận diện bằng team_id, loại trùng & lỗi)
Dữ liệu có cấu trúc (Team, Player, Match)
   ├──► storage.py  ──► File CSV / JSON (data/processed/) + nhật ký bản ghi lỗi (rejected_*.json)
   └──► database.py ──► SQLite (data/football.db) [bảo toàn dữ liệu nhập tay source='manual']
            │
            ▼  stats.py (Pandas: groupby, merge, pivot_table) + search.py
            │
            ▼  charts.py (Plotly tương tác)
            │
            ▼  app.py (Ứng dụng Web Streamlit 5 trang)
```

---

## 3. Thiết kế Cơ sở dữ liệu (SQLite)

Cơ sở dữ liệu `data/football.db` tuân theo file `schema.sql`, bật ràng buộc khóa ngoại `PRAGMA foreign_keys = ON`, gồm 3 bảng chính:

1. **`teams`**: Khóa chính `team_id`, lưu `name`, `short_name`, `tla`, `crest`, `venue`, `founded`, `competition_code`, `source` (`api` hoặc `manual`).
2. **`players`**: Khóa chính `player_id`, khóa ngoại `team_id → teams(team_id)`, lưu thông tin cá nhân và chỉ số `goals`, `assists`, `matches_played`.
3. **`matches`**: Khóa chính `match_id`, khóa ngoại `home_team_id → teams(team_id)`, `away_team_id → teams(team_id)`, lưu vòng đấu, ngày, tỷ số, trạng thái.

*(Xem sơ đồ ER chi tiết trong file `README.md` và mã DDL trong `schema.sql`.)*

---

## 4. Các chức năng chính của ứng dụng

1. **Dashboard Tổng Quan:** KPI toàn giải, phân bố tỷ số, ghi bàn sân nhà vs sân khách, diễn biến điểm Top 6, Top ghi bàn & kiến tạo, Top trận nhiều bàn/cách biệt lớn nhất.
2. **Bảng Xếp Hạng & Hiệu Suất:** BXH tính bằng Pandas `groupby` (hỗ trợ lọc theo khoảng vòng đấu), diễn biến điểm/thứ hạng theo vòng, phong độ 5 trận & biểu đồ phong độ theo thời gian từng đội, Heatmap ma trận kết quả (`pd.pivot_table`).
3. **Quản lý dữ liệu (CRUD):** Đầy đủ Thêm / Xem / Sửa / Xóa / Tìm kiếm cho cả 3 bảng `teams`, `players`, `matches`. Dữ liệu nhập/sửa thủ công không bị ghi đè khi đồng bộ lại từ API.
4. **Tra cứu & Lọc:** Lọc trận đấu theo đội, trạng thái, vòng, khoảng ngày, số bàn tối thiểu; sắp xếp theo 5 tiêu chí; lọc cầu thủ và xuất kết quả ra file CSV (`utf-8-sig`).
5. **So sánh Đội & Cầu thủ:** Thống kê đối đầu trực tiếp (Head-to-Head), bảng so sánh chỉ số và biểu đồ Radar/Cột nhóm so sánh 2 đội bóng hoặc 2 cầu thủ.
6. **Cập nhật thời gian thực & Deploy:** Nút gọi API trực tiếp trên giao diện kèm cơ chế cache (`@st.cache_data(ttl=120)`) và hỗ trợ `st.secrets` để triển khai lên Streamlit Community Cloud.

---

## 5. Kết quả kiểm thử & Lưu ý vận hành khi triển khai
- **Kiểm thử tự động (`python -m unittest -v`):** Toàn bộ test suite kiểm tra làm sạch dữ liệu, đọc/ghi file, tìm kiếm/sắp xếp, đối chiếu chéo kết quả BXH giữa **Pandas**, **Python thuần** và **SQLite**, thao tác CRUD 3 bảng (kèm bảo toàn bản ghi `manual`, chống trùng tên đội, nâng cấp migration an toàn không mất dữ liệu), vẽ biểu đồ Plotly và render 5 trang Streamlit.
- **Bảo mật API Key:** API key cấu hình trong `st.secrets` được giữ hoàn toàn phía server (không điền sẵn xuống DOM trình duyệt), có tùy chọn bảo vệ bằng `ADMIN_PIN` và cache 120s (`@st.cache_data`) để tránh vượt giới hạn 10 request/phút.
- **Lưu ý giới hạn lưu trữ trên Streamlit Community Cloud:** Hệ thống tệp (filesystem) của Streamlit Community Cloud là **lưu trữ tạm thời (ephemeral)** — mọi thay đổi CRUD thao tác trực tiếp trên web sẽ tự đặt lại về trạng thái file `data/football.db` đã commit khi ứng dụng ngủ hoặc khởi động lại container (vì vậy nhóm commit sẵn `data/football.db` chứa đầy đủ dữ liệu đã thu thập làm dữ liệu nền ổn định).

---

## 6. Phân công nhiệm vụ nhóm *(Điền thông tin nhóm trước khi nộp)*

| STT | Họ và tên | MSSV | Nhiệm vụ phụ trách |
|---|---|---|---|
| 1 | *(Thành viên 1)* | *(MSSV)* | Thu thập dữ liệu API, làm sạch dữ liệu & kiểm thử |
| 2 | *(Thành viên 2)* | *(MSSV)* | Thiết kế schema SQLite, CRUD 3 bảng & truy vấn SQL |
| 3 | *(Thành viên 3)* | *(MSSV)* | Phân tích thống kê bằng Pandas & trực quan hóa Plotly |
| 4 | *(Thành viên 4)* | *(MSSV)* | Xây dựng giao diện Streamlit, báo cáo, slide & deploy |

## 7. Link triển khai trực tuyến *(Cập nhật sau khi deploy)*
- Link Streamlit Community Cloud: *(Điền link sau khi deploy)*
