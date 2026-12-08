"""
bonus_sql.py - Truy vấn phân tích SQL trên SQLite (tương thích CLI & kiểm tra chéo với Pandas/Python).

Sử dụng schema chuẩn từ database.py (teams, players, matches).
Học được: JOIN-free CTE, UNION ALL, GROUP BY + CASE, window function ROW_NUMBER.
"""
import os
import sqlite3

import config
import database
import storage

# Bảng xếp hạng bằng SQL: "duỗi phẳng" mỗi trận thành 2 dòng (góc nhìn đội nhà + đội khách)
STANDINGS_SQL = """
WITH t AS (
    SELECT home_team AS team, home_score AS gf, away_score AS ga FROM matches WHERE status = 'FINISHED'
    UNION ALL
    SELECT away_team,         away_score,       home_score       FROM matches WHERE status = 'FINISHED'
)
SELECT team,
       COUNT(*)                                             AS played,
       SUM(gf > ga)                                         AS won,
       SUM(gf = ga)                                         AS draw,
       SUM(gf < ga)                                         AS lost,
       SUM(gf)                                              AS gf,
       SUM(ga)                                              AS ga,
       SUM(gf) - SUM(ga)                                    AS gd,
       SUM(CASE WHEN gf > ga THEN 3 WHEN gf = ga THEN 1 ELSE 0 END) AS points
FROM t
GROUP BY team
ORDER BY points DESC, gd DESC, gf DESC, team
"""

# Phong độ 3 trận gần nhất bằng window function
FORM_SQL = """
WITH t AS (
    SELECT home_team AS team, match_date, match_id,
           CASE WHEN home_score > away_score THEN 3 WHEN home_score = away_score THEN 1 ELSE 0 END AS pts
    FROM matches WHERE status = 'FINISHED'
    UNION ALL
    SELECT away_team, match_date, match_id,
           CASE WHEN away_score > home_score THEN 3 WHEN away_score = home_score THEN 1 ELSE 0 END
    FROM matches WHERE status = 'FINISHED'
),
ranked AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY team ORDER BY match_date DESC, match_id DESC) AS rn FROM t
)
SELECT team, SUM(pts) AS form_points
FROM ranked WHERE rn <= 3
GROUP BY team ORDER BY form_points DESC, team
"""

BIGGEST_WIN_SQL = """
SELECT match_date, home_team, away_team, home_score, away_score,
       ABS(home_score - away_score) AS margin
FROM matches WHERE status = 'FINISHED'
ORDER BY margin DESC, match_date LIMIT 5
"""


def _filter_comp(sql: str, comp: str) -> str:
    return sql.replace("status = 'FINISHED'", f"status = 'FINISHED' AND competition_code = '{comp}'")


def build_database(matches: list, db_path: str = config.DB_PATH,
                   competition_code: str = "PL") -> sqlite3.Connection:
    """Nạp danh sách Match vào SQLite theo schema chuẩn và trả về connection để truy vấn."""
    database.sync_competition_data(matches, competition_code=competition_code, db_path=db_path)
    return database.get_connection(db_path)


def _show(title: str, rows) -> None:
    print(f"\n=== {title} ===")
    for r in rows:
        print("  ".join(f"{k}={r[k]}" for k in r.keys()))


def run(csv_file: str) -> None:
    matches = storage.load_csv(csv_file)
    base = os.path.basename(csv_file)
    comp = "DEMO" if "DEMO" in base else (base.split("_")[-1].split(".")[0] if "_" in base else "PL")
    conn = build_database(matches, competition_code=comp)
    print(f"[sql] Đã đồng bộ {len(matches)} trận ({comp}) vào {config.DB_PATH}")
    _show(f"SQL ({comp}): BẢNG XẾP HẠNG", conn.execute(_filter_comp(STANDINGS_SQL, comp)).fetchall())
    _show(f"SQL ({comp}): PHONG ĐỘ 3 TRẬN GẦN NHẤT (window function)", conn.execute(_filter_comp(FORM_SQL, comp)).fetchall())
    _show(f"SQL ({comp}): 5 TRẬN THẮNG ĐẬM NHẤT", conn.execute(_filter_comp(BIGGEST_WIN_SQL, comp)).fetchall())
    conn.close()
