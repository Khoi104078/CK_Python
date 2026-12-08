"""
sample_data.py - Sinh dữ liệu GIẢ LẬP có cấu trúc giống hệt JSON của football-data.org.

Dùng khi chưa có API key / không vào được trang web (chạy: python main.py all --demo)
và để minh họa bước làm sạch: cuối danh sách có cài sẵn các bản ghi LỖI.
Bao gồm đầy đủ 3 thực thể: Trận đấu (matches), Đội bóng (teams) và Cầu thủ (squad + scorers).
"""
import random
from datetime import date, timedelta

TEAMS = ["Sao Vàng FC", "Hải Âu United", "Phượng Hoàng City", "Rồng Xanh",
         "Bão Tố FC", "Thiên Long", "Sóng Biển", "Lửa Đỏ"]

TEAM_META = [
    {"id": 900001, "name": "Sao Vàng FC", "shortName": "Sao Vàng FC", "tla": "SVC",
     "venue": "Sân Mỹ Đình", "founded": 1998},
    {"id": 900002, "name": "Hải Âu United", "shortName": "Hải Âu United", "tla": "HAU",
     "venue": "Sân Lạch Tray", "founded": 2001},
    {"id": 900003, "name": "Phượng Hoàng City", "shortName": "Phượng Hoàng City", "tla": "PHC",
     "venue": "Sân Hàng Đẫy", "founded": 2005},
    {"id": 900004, "name": "Rồng Xanh", "shortName": "Rồng Xanh", "tla": "RXF",
     "venue": "Sân Hòa Xuân", "founded": 1995},
    {"id": 900005, "name": "Bão Tố FC", "shortName": "Bão Tố FC", "tla": "BTF",
     "venue": "Sân Vinh", "founded": 2003},
    {"id": 900006, "name": "Thiên Long", "shortName": "Thiên Long", "tla": "TLG",
     "venue": "Sân Thiên Trường", "founded": 2008},
    {"id": 900007, "name": "Sóng Biển", "shortName": "Sóng Biển", "tla": "SBF",
     "venue": "Sân Quy Nhơn", "founded": 2010},
    {"id": 900008, "name": "Lửa Đỏ", "shortName": "Lửa Đỏ", "tla": "LDF",
     "venue": "Sân Thống Nhất", "founded": 1992},
]

_PLAYER_TEMPLATES = [
    ("Nguyễn Quang Hải", "Midfielder", "Vietnam", 19, 6, 5, 10),
    ("Nguyễn Tiến Linh", "Offence", "Vietnam", 22, 9, 2, 10),
    ("Phạm Tuấn Hải", "Offence", "Vietnam", 9, 7, 3, 9),
    ("Đỗ Hùng Dũng", "Midfielder", "Vietnam", 8, 2, 6, 10),
    ("Nguyễn Hoàng Đức", "Midfielder", "Vietnam", 14, 4, 5, 10),
    ("Quế Ngọc Hải", "Defence", "Vietnam", 3, 1, 1, 9),
    ("Đoàn Văn Hậu", "Defence", "Vietnam", 5, 1, 4, 8),
    ("Đặng Văn Lâm", "Goalkeeper", "Vietnam", 1, 0, 0, 10),
    ("Nguyễn Văn Toàn", "Offence", "Vietnam", 11, 5, 4, 10),
    ("Vũ Văn Thanh", "Defence", "Vietnam", 17, 2, 3, 9),
    ("Bùi Hoàng Việt Anh", "Defence", "Vietnam", 20, 2, 0, 10),
    ("Nguyễn Filip", "Goalkeeper", "Vietnam", 1, 0, 0, 10),
    ("Phan Văn Đức", "Midfielder", "Vietnam", 20, 4, 2, 8),
    ("Hà Đức Chinh", "Offence", "Vietnam", 18, 3, 1, 9),
    ("Lương Xuân Trường", "Midfielder", "Vietnam", 6, 1, 4, 8),
    ("Nguyễn Công Phượng", "Offence", "Vietnam", 10, 6, 3, 9),
    ("Trần Minh Vương", "Midfielder", "Vietnam", 8, 3, 3, 10),
    ("Hồ Tấn Tài", "Defence", "Vietnam", 4, 2, 2, 9),
    ("Khuất Văn Khang", "Midfielder", "Vietnam", 11, 3, 4, 9),
    ("Nguyễn Đình Bắc", "Offence", "Vietnam", 15, 5, 2, 8),
    ("Trần Nguyên Mạnh", "Goalkeeper", "Vietnam", 26, 0, 0, 10),
    ("Nguyễn Thanh Bình", "Defence", "Vietnam", 2, 0, 1, 10),
    ("Lê Phạm Thành Long", "Midfielder", "Vietnam", 7, 1, 3, 9),
    ("Bùi Tiến Dũng", "Defence", "Vietnam", 4, 1, 0, 10),
]


def _round_robin(teams):
    """Xếp lịch vòng tròn (circle method): mỗi vòng mỗi đội đá đúng 1 trận."""
    arr, n, rounds = teams[:], len(teams), []
    for _ in range(n - 1):
        rounds.append([(arr[i], arr[n - 1 - i]) for i in range(n // 2)])
        arr = [arr[0]] + [arr[-1]] + arr[1:-1]
    return rounds


def _team(name):
    return {"id": 900001 + TEAMS.index(name.strip()) if name.strip() in TEAMS else 900099,
            "name": name, "shortName": name}


def generate_sample_matches(finished_matchdays: int = 10) -> dict:
    rng = random.Random(42)
    first_half = _round_robin(TEAMS)
    second_half = [[(a, h) for h, a in rnd] for rnd in first_half]  # lượt về đảo sân
    start = date(2026, 8, 1)

    matches, mid = [], 1000
    for md, pairs in enumerate(first_half + second_half, start=1):
        for home, away in pairs:
            finished = md <= finished_matchdays
            hs, as_ = (rng.choice([0, 0, 1, 1, 1, 2, 2, 3, 4]),
                       rng.choice([0, 0, 1, 1, 2, 2, 3])) if finished else (None, None)
            matches.append({
                "id": mid, "matchday": md,
                "utcDate": f"{start + timedelta(days=7 * (md - 1))}T15:00:00Z",
                "status": "FINISHED" if finished else "SCHEDULED",
                "homeTeam": _team(home), "awayTeam": _team(away),
                "score": {"fullTime": {"home": hs, "away": as_}},
            })
            mid += 1

    # ---------- 2 trận "bẩn nhưng cứu được": làm bẩn TẠI CHỖ, không thêm trận mới ----------
    m1 = matches[1]                                   # id 1001: tên thừa khoảng trắng + tỷ số dạng chuỗi
    m1["homeTeam"]["shortName"] = "  " + m1["homeTeam"]["name"].replace(" ", "   ") + "  "
    ft = m1["score"]["fullTime"]
    ft["home"], ft["away"] = str(ft["home"]), str(ft["away"])
    matches[2]["status"] = "finished "                # id 1002: sai hoa/thường + khoảng trắng

    # ---------- 9 bản ghi LỖI cài sẵn (sẽ bị loại khi làm sạch) ----------
    d = "2026-08-02T15:00:00Z"
    ok = lambda i, **kw: {"id": i, "matchday": 3, "utcDate": d, "status": "FINISHED",
                          "homeTeam": _team(TEAMS[0]), "awayTeam": _team(TEAMS[1]),
                          "score": {"fullTime": {"home": 1, "away": 0}}, **kw}
    matches += [
        dict(matches[0]),                                                  # 1. trùng id
        ok(9001, score={"fullTime": {"home": None, "away": None}}),        # 2. FINISHED nhưng thiếu tỷ số
        ok(9002, homeTeam={"id": 1, "name": "   ", "shortName": ""}),      # 3. thiếu tên đội nhà
        ok(9003, utcDate="31/13/2026"),                                    # 4. ngày sai định dạng
        ok(9004, score={"fullTime": {"home": "abc", "away": 2}}),          # 5. tỷ số không phải số
        ok(9005, score={"fullTime": {"home": -1, "away": 0}}),             # 6. tỷ số âm
        ok(9006, status="WEIRD_STATUS"),                                   # 7. trạng thái lạ
        ok(None),                                                          # 8. thiếu id
        ok(9008, awayTeam=_team(TEAMS[0])),                                # 9. đội nhà trùng đội khách
    ]

    return {
        "competition": {"id": 0, "code": "DEMO", "name": "Giải mẫu (dữ liệu giả lập)"},
        "matches": matches,
    }


def generate_sample_teams() -> dict:
    """Sinh dữ liệu mẫu cho bảng teams kèm danh sách đội hình (squad)."""
    teams = []
    for idx, meta in enumerate(TEAM_META):
        squad = []
        # Chia 3 cầu thủ mẫu cho mỗi đội
        for offset in range(3):
            p_idx = idx * 3 + offset
            name, pos, nat, num, _, _, _ = _PLAYER_TEMPLATES[p_idx]
            squad.append({
                "id": 5000 + p_idx,
                "name": name,
                "position": pos,
                "dateOfBirth": f"{1994 + (p_idx % 8)}-0{(p_idx % 9) + 1}-15",
                "nationality": nat,
                "shirtNumber": num,
            })
        teams.append({
            **meta,
            "crest": "",
            "squad": squad,
        })
    return {
        "competition": {"id": 0, "code": "DEMO", "name": "Giải mẫu (dữ liệu giả lập)"},
        "teams": teams,
    }


def generate_sample_scorers() -> dict:
    """Sinh dữ liệu mẫu cho endpoint /scorers (thành tích ghi bàn & kiến tạo)."""
    scorers = []
    for p_idx, (name, pos, nat, _, goals, assists, played) in enumerate(_PLAYER_TEMPLATES):
        if goals == 0 and assists == 0:
            continue
        team = TEAM_META[p_idx // 3]
        scorers.append({
            "player": {
                "id": 5000 + p_idx,
                "name": name,
                "section": pos,
                "nationality": nat,
                "dateOfBirth": f"{1994 + (p_idx % 8)}-0{(p_idx % 9) + 1}-15",
            },
            "team": {
                "id": team["id"],
                "name": team["name"],
                "shortName": team["shortName"],
                "tla": team["tla"],
                "crest": "",
            },
            "playedMatches": played,
            "goals": goals,
            "assists": assists,
            "penalties": 1 if goals >= 6 else 0,
        })
    scorers.sort(key=lambda s: (-s["goals"], -s["assists"]))
    return {
        "competition": {"id": 0, "code": "DEMO", "name": "Giải mẫu (dữ liệu giả lập)"},
        "scorers": scorers,
    }
