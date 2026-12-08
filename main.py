"""
main.py - CLI điều phối pipeline xử lý dữ liệu bóng đá.

Gợi ý chạy giao diện web Streamlit đầy đủ:
    streamlit run app.py

Cách dùng CLI (thêm --demo để chạy bằng dữ liệu giả lập, không cần API key/mạng):
    python main.py all --demo                   # chạy cả pipeline + đồng bộ SQLite
    python main.py fetch [--comp PL]            # 1. thu thập matches/teams/scorers -> data/raw/
    python main.py clean                        # 2. làm sạch -> data/processed/ + SQLite
    python main.py stats                        # 3. đọc lại CSV -> thống kê Pandas
    python main.py search --team arsenal --status FINISHED --sort goals --desc --limit 10
    python main.py sql                          # 4. truy vấn SQL trên SQLite
    python main.py charts                       # 5. xuất biểu đồ Plotly tương tác -> output/*.html
"""
import argparse
import os
import sys
from collections import Counter
from datetime import datetime

import clean
import config
import database
import fetch_data
import sample_data
import search
import stats
import storage
from fetch_data import FetchError
from storage import StorageError


# ----------------------------- tiện ích hiển thị -----------------------------
def format_table(rows: list, columns: list) -> str:
    """columns: [(khóa, tiêu đề)]. Căn cột theo độ dài lớn nhất."""
    if not rows:
        return "(không có dữ liệu)"
    cells = [[str(r.get(k, "")) for k, _ in columns] for r in rows]
    widths = [max(len(h), *(len(c[i]) for c in cells)) for i, (_, h) in enumerate(columns)]
    line = lambda vals: "  ".join(v.ljust(w) for v, w in zip(vals, widths))
    out = [line([h for _, h in columns]), "  ".join("-" * w for w in widths)]
    out += [line(c) for c in cells]
    return "\n".join(out)


def match_rows(matches: list) -> list:
    return [{
        "date": m.match_date.isoformat(), "md": m.matchday if m.matchday is not None else "",
        "home": m.home_team,
        "score": f"{m.home_score}-{m.away_score}" if m.is_finished else "-",
        "away": m.away_team, "status": m.status, "goals": m.total_goals if m.is_finished else "",
    } for m in matches]


MATCH_COLS = [("date", "Ngày"), ("md", "Vòng"), ("home", "Đội nhà"), ("score", "Tỷ số"),
              ("away", "Đội khách"), ("status", "Trạng thái"), ("goals", "Tổng bàn")]


def code_of(args) -> str:
    return "DEMO" if args.demo else args.comp


def csv_path(args) -> str:
    return storage.processed_path(code_of(args), "csv")


def parse_date(text: str):
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise argparse.ArgumentTypeError(f"ngày phải có dạng YYYY-MM-DD, nhận được {text!r}")


# ----------------------------- các bước pipeline -----------------------------
def step_fetch(args) -> None:
    """Bước 1: Thu thập dữ liệu (matches, teams, scorers) & xử lý lỗi nguồn dữ liệu."""
    code = code_of(args)
    if args.demo:
        m_data = sample_data.generate_sample_matches()
        t_data = sample_data.generate_sample_teams()
        s_data = sample_data.generate_sample_scorers()
        p_m = fetch_data.save_raw(m_data, code, "matches")
        fetch_data.save_raw(t_data, code, "teams")
        fetch_data.save_raw(s_data, code, "scorers")
        print(f"[fetch] DEMO: đã sinh {len(m_data['matches'])} trận, {len(t_data['teams'])} đội, {len(s_data['scorers'])} cầu thủ ghi bàn -> {p_m}")
        return
    try:
        fetch_data.fetch_all_and_save(code)
    except FetchError as e:
        print(f"[LỖI fetch] {e}")
        if os.path.exists(fetch_data.raw_path(code)):
            print(f"[fetch] Dùng dữ liệu thô đã lưu từ lần chạy trước: {fetch_data.raw_path(code)}")
        else:
            print("[fetch] Chưa có dữ liệu cũ để dùng. Thử: python main.py all --demo")
            raise SystemExit(1)


def step_clean(args) -> list:
    """Bước 2: Làm sạch JSON -> list[Match], list[Team], list[Player] -> lưu CSV/JSON & đồng bộ SQLite."""
    code = code_of(args)
    raw = fetch_data.load_raw(code, "matches")
    matches, rejects = clean.clean_matches(raw, competition_code=code)

    total = len(raw["matches"])
    print(f"[clean] Bản ghi thô: {total} | Hợp lệ: {len(matches)} | Bị loại: {len(rejects)}")
    for reason, n in Counter(r["reason"].split(":")[0] for r in rejects).most_common():
        print(f"         - {n} x {reason}")
    if not matches:
        raise ValueError("Không còn bản ghi hợp lệ nào sau khi làm sạch.")

    teams_from_matches = clean.clean_teams_from_matches(raw, competition_code=code)
    raw_teams = raw_scorers = None
    teams = teams_from_matches
    try:
        raw_teams = fetch_data.load_raw(code, "teams")
        teams_full, _ = clean.clean_teams(raw_teams, competition_code=code)
        if teams_full:
            teams = teams_full
    except FetchError:
        pass
    try:
        raw_scorers = fetch_data.load_raw(code, "scorers")
    except FetchError:
        pass
    players, _ = clean.clean_players(raw_teams, raw_scorers, competition_code=code)

    p_csv = storage.save_csv(matches, storage.processed_path(code, "csv"))
    p_json = storage.save_json(matches, storage.processed_path(code, "json"))
    p_rej = storage.save_rejects(rejects, os.path.join(config.PROCESSED_DIR, f"rejected_{code}.json"))
    db_counts = database.sync_competition_data(matches, teams=teams, players=players, competition_code=code)
    print(f"[save]  CSV : {p_csv}\n[save]  JSON: {p_json}\n[save]  Nhật ký bản ghi bị loại: {p_rej}")
    print(f"[db]    Đã đồng bộ vào SQLite ({config.DB_PATH}): "
          f"{db_counts['teams']} đội, {db_counts['players']} cầu thủ, {db_counts['matches']} trận.")
    return matches


def load_processed(args) -> list:
    """Đọc lại dữ liệu từ file CSV đã lưu."""
    matches = storage.load_csv(csv_path(args))
    print(f"[load]  Đã đọc lại {len(matches)} bản ghi từ {csv_path(args)}")
    return matches


def step_stats(matches: list) -> None:
    """Bước 3: Thống kê bằng Pandas."""
    print("\n=== 1. BẢNG XẾP HẠNG (tính bằng Pandas groupby) ===")
    print(format_table(stats.standings(matches), [
        ("pos", "#"), ("team", "Đội"), ("played", "Trận"), ("won", "T"), ("draw", "H"),
        ("lost", "B"), ("gf", "BT"), ("ga", "BB"), ("gd", "HS"), ("points", "Điểm")]))

    print("\n=== 2. PHONG ĐỘ 5 TRẬN GẦN NHẤT (W=thắng, D=hòa, L=thua; cũ -> mới) ===")
    print(format_table(stats.team_form(matches, 5),
                       [("team", "Đội"), ("form", "Phong độ"), ("points", "Điểm"), ("games", "Số trận")]))

    print("\n=== 3. LỢI THẾ SÂN NHÀ ===")
    ha = stats.home_advantage(matches)
    if ha["matches"] == 0:
        print("(chưa có trận nào kết thúc)")
    else:
        print(f"Số trận đã đá: {ha['matches']}")
        print(f"Đội nhà thắng {ha['home_win_pct']}% | Hòa {ha['draw_pct']}% | Đội khách thắng {ha['away_win_pct']}%")
        print(f"Trung bình {ha['avg_goals_per_match']} bàn/trận "
              f"(đội nhà {ha['avg_home_goals']}, đội khách {ha['avg_away_goals']})")

    print("\n=== 4. GHI BÀN TRUNG BÌNH: SÂN NHÀ vs SÂN KHÁCH ===")
    print(format_table(stats.home_away_split(matches), [
        ("team", "Đội"), ("home_avg_goals", "Sân nhà"), ("away_avg_goals", "Sân khách"), ("diff", "Chênh lệch")]))

    print("\n=== 5a. 5 TRẬN NHIỀU BÀN THẮNG NHẤT ===")
    print(format_table(match_rows(stats.top_matches(matches, "goals", 5)), MATCH_COLS))
    print("\n=== 5b. 5 TRẬN THẮNG CÁCH BIỆT LỚN NHẤT ===")
    print(format_table(match_rows(stats.top_matches(matches, "margin", 5)), MATCH_COLS))


def step_search(args) -> None:
    """Tìm kiếm / lọc + sắp xếp."""
    matches = load_processed(args)
    found = search.filter_matches(matches, team=args.team, status=args.status,
                                  date_from=args.date_from, date_to=args.date_to,
                                  matchday=args.matchday, min_goals=args.min_goals)
    found = search.sort_matches(found, by=args.sort, descending=args.desc)
    print(f"\nTìm thấy {len(found)}/{len(matches)} trận "
          f"(sắp xếp theo '{args.sort}', {'giảm' if args.desc else 'tăng'} dần):\n")
    print(format_table(match_rows(found[:args.limit]), MATCH_COLS))
    if len(found) > args.limit:
        print(f"... còn {len(found) - args.limit} trận nữa (tăng --limit để xem thêm)")


def run_all(args) -> None:
    print("[Bước 1/5] Thu thập dữ liệu (API / Demo)")
    step_fetch(args)
    print("\n[Bước 2/5] Làm sạch + chuyển sang cấu trúc Python + lưu CSV/JSON & SQLite")
    step_clean(args)
    print("\n[Bước 3/5] Đọc lại dữ liệu từ file CSV")
    matches = load_processed(args)
    print("\n[Bước 4/5] Thống kê bằng Pandas")
    step_stats(matches)
    print("\n[Bước 5/5] Tìm kiếm/lọc + sắp xếp - ví dụ: trận có ≥3 bàn, nhiều bàn nhất trước")
    found = search.sort_matches(search.filter_matches(matches, status="FINISHED", min_goals=3), "goals", True)
    print(format_table(match_rows(found[:5]), MATCH_COLS))
    print("\nHoàn tất. Mở giao diện web tương tác bằng: streamlit run app.py")


# ----------------------------- CLI -----------------------------
def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--comp", default=config.DEFAULT_COMPETITION, help="mã giải (PL, PD, SA, BL1, CL)")
    common.add_argument("--demo", action="store_true", help="dùng dữ liệu giả lập, không cần API/mạng")

    parser = argparse.ArgumentParser(description="Football Tracker - pipeline thu thập & phân tích dữ liệu bóng đá")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, helptext in [("all", "chạy toàn bộ pipeline"), ("fetch", "thu thập dữ liệu"),
                           ("clean", "làm sạch và lưu CSV/JSON + SQLite"), ("stats", "thống kê từ file CSV"),
                           ("sql", "nạp CSV vào SQLite và chạy truy vấn SQL"),
                           ("charts", "xuất biểu đồ Plotly HTML")]:
        sub.add_parser(name, parents=[common], help=helptext)

    s = sub.add_parser("search", parents=[common], help="tìm kiếm / lọc / sắp xếp trận đấu")
    s.add_argument("--team", help="tên đội (khớp một phần, không phân biệt hoa thường)")
    s.add_argument("--status", help="FINISHED, SCHEDULED, ...")
    s.add_argument("--from", dest="date_from", type=parse_date, help="từ ngày YYYY-MM-DD")
    s.add_argument("--to", dest="date_to", type=parse_date, help="đến ngày YYYY-MM-DD")
    s.add_argument("--matchday", type=int, help="vòng đấu")
    s.add_argument("--min-goals", type=int, help="tổng số bàn thắng tối thiểu")
    s.add_argument("--sort", default="date", choices=sorted(search.SORT_KEYS), help="tiêu chí sắp xếp")
    s.add_argument("--desc", action="store_true", help="sắp xếp giảm dần")
    s.add_argument("--limit", type=int, default=20, help="số dòng tối đa hiển thị")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "all":
            run_all(args)
        elif args.command == "fetch":
            step_fetch(args)
        elif args.command == "clean":
            step_clean(args)
        elif args.command == "stats":
            step_stats(load_processed(args))
        elif args.command == "search":
            step_search(args)
        elif args.command == "sql":
            import bonus_sql
            bonus_sql.run(csv_path(args))
        elif args.command == "charts":
            import charts
            charts.run(load_processed(args), code_of(args))
    except (FetchError, StorageError, ValueError) as e:
        print(f"[LỖI] {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
