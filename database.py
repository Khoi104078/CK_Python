"""
database.py - Tầng cơ sở dữ liệu SQLite chuẩn hóa (3 bảng: teams, players, matches).

Cung cấp:
- Khởi tạo schema từ schema.sql + migrate an toàn từ DB cũ (ALTER TABLE, KHÔNG làm mất dữ liệu)
- Đồng bộ (Upsert) dữ liệu từ API mà vẫn BẢO TOÀN bản ghi nhập tay / sửa tay (source='manual')
- Luôn JOIN bảng teams theo team_id khi đọc matches để tên đội & logo luôn nhất quán
- Chống trùng tên đội bóng trong cùng giải đấu và bảo vệ toàn vẹn tham chiếu khi xóa
- Đầy đủ thao tác CRUD (Thêm, Xem, Sửa, Xóa, Tìm kiếm/Lọc) cho cả 3 bảng
"""
import os
import sqlite3
from datetime import date, datetime
from typing import Optional

import config
from models import Match, Player, Team

_FALLBACK_SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS teams (
    team_id          INTEGER PRIMARY KEY,
    name             TEXT NOT NULL,
    short_name       TEXT NOT NULL,
    tla              TEXT DEFAULT '',
    crest            TEXT DEFAULT '',
    venue            TEXT DEFAULT '',
    founded          INTEGER,
    competition_code TEXT NOT NULL DEFAULT 'PL',
    source           TEXT NOT NULL DEFAULT 'api' CHECK (source IN ('api', 'manual')),
    updated_at       TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS players (
    player_id        INTEGER PRIMARY KEY,
    team_id          INTEGER REFERENCES teams(team_id) ON DELETE SET NULL ON UPDATE CASCADE,
    name             TEXT NOT NULL,
    position         TEXT DEFAULT '',
    nationality      TEXT DEFAULT '',
    date_of_birth    TEXT DEFAULT '',
    shirt_number     INTEGER,
    goals            INTEGER NOT NULL DEFAULT 0 CHECK (goals >= 0),
    assists          INTEGER NOT NULL DEFAULT 0 CHECK (assists >= 0),
    matches_played   INTEGER NOT NULL DEFAULT 0 CHECK (matches_played >= 0),
    competition_code TEXT NOT NULL DEFAULT 'PL',
    source           TEXT NOT NULL DEFAULT 'api' CHECK (source IN ('api', 'manual')),
    updated_at       TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS matches (
    match_id         INTEGER PRIMARY KEY,
    matchday         INTEGER,
    match_date       TEXT NOT NULL,
    home_team_id     INTEGER REFERENCES teams(team_id) ON DELETE SET NULL ON UPDATE CASCADE,
    away_team_id     INTEGER REFERENCES teams(team_id) ON DELETE SET NULL ON UPDATE CASCADE,
    home_team        TEXT NOT NULL,
    away_team        TEXT NOT NULL,
    status           TEXT NOT NULL,
    home_score       INTEGER CHECK (home_score IS NULL OR home_score >= 0),
    away_score       INTEGER CHECK (away_score IS NULL OR away_score >= 0),
    competition_code TEXT NOT NULL DEFAULT 'PL',
    source           TEXT NOT NULL DEFAULT 'api' CHECK (source IN ('api', 'manual')),
    updated_at       TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def get_connection(db_path: str = config.DB_PATH) -> sqlite3.Connection:
    parent = os.path.dirname(os.path.abspath(db_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _migrate_legacy_matches_if_needed(conn: sqlite3.Connection) -> None:
    """Nâng cấp bảng matches cũ (nếu có) bằng ALTER TABLE, giữ nguyên toàn bộ bản ghi cũ."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(matches)").fetchall()}
    if not cols:
        return

    # Đảm bảo bảng teams tồn tại trước khi thêm cột khóa ngoại
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS teams (
            team_id          INTEGER PRIMARY KEY,
            name             TEXT NOT NULL,
            short_name       TEXT NOT NULL,
            tla              TEXT DEFAULT '',
            crest            TEXT DEFAULT '',
            venue            TEXT DEFAULT '',
            founded          INTEGER,
            competition_code TEXT NOT NULL DEFAULT 'PL',
            source           TEXT NOT NULL DEFAULT 'api',
            updated_at       TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )

    migrations = [
        ("home_team_id", "INTEGER REFERENCES teams(team_id) ON DELETE SET NULL ON UPDATE CASCADE"),
        ("away_team_id", "INTEGER REFERENCES teams(team_id) ON DELETE SET NULL ON UPDATE CASCADE"),
        ("competition_code", "TEXT NOT NULL DEFAULT 'PL'"),
        ("source", "TEXT NOT NULL DEFAULT 'api'"),
        ("updated_at", "TEXT NOT NULL DEFAULT ''"),
    ]
    for col_name, col_def in migrations:
        if col_name not in cols:
            conn.execute(f"ALTER TABLE matches ADD COLUMN {col_name} {col_def};")
    if "updated_at" not in cols:
        conn.execute("UPDATE matches SET updated_at = datetime('now') WHERE updated_at = '';")
    conn.commit()


def init_db(db_path: str = config.DB_PATH) -> None:
    """Khởi tạo DB theo schema.sql; tự nâng cấp an toàn nếu gặp DB phiên bản cũ."""
    conn = get_connection(db_path)
    try:
        _migrate_legacy_matches_if_needed(conn)
        if os.path.exists(config.SCHEMA_PATH):
            with open(config.SCHEMA_PATH, encoding="utf-8") as f:
                conn.executescript(f.read())
        else:
            conn.executescript(_FALLBACK_SCHEMA)
        conn.commit()
    finally:
        conn.close()


def _next_manual_id(conn: sqlite3.Connection, table: str, id_col: str, floor: int = 1_000_000) -> int:
    row = conn.execute(f"SELECT COALESCE(MAX({id_col}), 0) AS mx FROM {table}").fetchone()
    return max(int(row["mx"]) + 1, floor)


def _norm_comp(code: Optional[str]) -> str:
    return (code or config.DEFAULT_COMPETITION).strip().upper()


def _ensure_unique_team_name(conn: sqlite3.Connection,
                             name_clean: str,
                             short_clean: str,
                             comp: str,
                             exclude_team_id: Optional[int] = None) -> None:
    """Không cho phép tạo/sửa đội bóng trùng tên trong cùng giải đấu."""
    sql = """
    SELECT team_id, short_name FROM teams
    WHERE competition_code = ?
      AND (
          LOWER(TRIM(short_name)) = LOWER(?)
          OR LOWER(TRIM(name)) = LOWER(?)
          OR LOWER(TRIM(short_name)) = LOWER(?)
      )
    """
    params: list = [comp, short_clean, name_clean, name_clean]
    if exclude_team_id is not None:
        sql += " AND team_id != ?"
        params.append(int(exclude_team_id))
    dup = conn.execute(sql, params).fetchone()
    if dup:
        raise ValueError(f"Đội bóng '{short_clean}' đã tồn tại trong giải {comp} (ID: {dup['team_id']}).")


# ==================== ĐỒNG BỘ DỮ LIỆU TỪ PIPELINE ====================

def sync_competition_data(matches: list[Match],
                          teams: Optional[list[Team]] = None,
                          players: Optional[list[Player]] = None,
                          competition_code: str = config.DEFAULT_COMPETITION,
                          db_path: str = config.DB_PATH) -> dict:
    """
    Đồng bộ dữ liệu đã làm sạch vào SQLite.
    Các bản ghi người dùng tự thêm hoặc chỉnh sửa (source='manual') được giữ nguyên,
    và tên đội hiển thị trong matches luôn lấy theo tên chuẩn trong bảng teams.
    """
    init_db(db_path)
    comp = _norm_comp(competition_code)
    teams_list = list(teams or [])
    players_list = list(players or [])

    conn = get_connection(db_path)
    try:
        known_team_ids = {t.team_id for t in teams_list}
        for r in conn.execute("SELECT team_id FROM teams").fetchall():
            known_team_ids.add(int(r["team_id"]))

        for m in matches:
            for tid, tname in ((m.home_team_id, m.home_team), (m.away_team_id, m.away_team)):
                if tid is not None and tid not in known_team_ids:
                    teams_list.append(Team(
                        team_id=tid, name=tname, short_name=tname,
                        competition_code=comp, source="api",
                    ))
                    known_team_ids.add(tid)

        # 1. Upsert Teams (không ghi đè bản ghi manual)
        for t in teams_list:
            conn.execute(
                """
                INSERT INTO teams (team_id, name, short_name, tla, crest, venue, founded, competition_code, source, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'api', datetime('now'))
                ON CONFLICT(team_id) DO UPDATE SET
                    name = excluded.name,
                    short_name = excluded.short_name,
                    tla = CASE WHEN excluded.tla != '' THEN excluded.tla ELSE teams.tla END,
                    crest = CASE WHEN excluded.crest != '' THEN excluded.crest ELSE teams.crest END,
                    venue = CASE WHEN excluded.venue != '' THEN excluded.venue ELSE teams.venue END,
                    founded = COALESCE(excluded.founded, teams.founded),
                    competition_code = excluded.competition_code,
                    updated_at = datetime('now')
                WHERE teams.source != 'manual'
                """,
                (t.team_id, t.name, t.short_name, t.tla, t.crest, t.venue, t.founded, t.competition_code or comp),
            )

        # Ánh xạ team_id -> short_name chuẩn hiện tại trong DB (giữ tên đã sửa manual nếu có)
        canonical_names = {
            int(r["team_id"]): r["short_name"]
            for r in conn.execute("SELECT team_id, short_name FROM teams").fetchall()
        }

        # 2. Upsert Players
        for p in players_list:
            pid_team = p.team_id if p.team_id in known_team_ids else None
            conn.execute(
                """
                INSERT INTO players (
                    player_id, team_id, name, position, nationality, date_of_birth,
                    shirt_number, goals, assists, matches_played, competition_code, source, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'api', datetime('now'))
                ON CONFLICT(player_id) DO UPDATE SET
                    team_id = COALESCE(excluded.team_id, players.team_id),
                    name = excluded.name,
                    position = CASE WHEN excluded.position != '' THEN excluded.position ELSE players.position END,
                    nationality = CASE WHEN excluded.nationality != '' THEN excluded.nationality ELSE players.nationality END,
                    date_of_birth = CASE WHEN excluded.date_of_birth != '' THEN excluded.date_of_birth ELSE players.date_of_birth END,
                    shirt_number = COALESCE(excluded.shirt_number, players.shirt_number),
                    goals = excluded.goals,
                    assists = excluded.assists,
                    matches_played = excluded.matches_played,
                    competition_code = excluded.competition_code,
                    updated_at = datetime('now')
                WHERE players.source != 'manual'
                """,
                (p.player_id, pid_team, p.name, p.position, p.nationality, p.date_of_birth,
                 p.shirt_number, p.goals, p.assists, p.matches_played, p.competition_code or comp),
            )

        # 3. Upsert Matches (dùng tên chuẩn từ canonical_names nếu có team_id)
        for m in matches:
            hid = m.home_team_id if m.home_team_id in known_team_ids else None
            aid = m.away_team_id if m.away_team_id in known_team_ids else None
            h_name = canonical_names.get(hid, m.home_team) if hid is not None else m.home_team
            a_name = canonical_names.get(aid, m.away_team) if aid is not None else m.away_team
            conn.execute(
                """
                INSERT INTO matches (
                    match_id, matchday, match_date, home_team_id, away_team_id,
                    home_team, away_team, status, home_score, away_score,
                    competition_code, source, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'api', datetime('now'))
                ON CONFLICT(match_id) DO UPDATE SET
                    matchday = excluded.matchday,
                    match_date = excluded.match_date,
                    home_team_id = COALESCE(excluded.home_team_id, matches.home_team_id),
                    away_team_id = COALESCE(excluded.away_team_id, matches.away_team_id),
                    home_team = excluded.home_team,
                    away_team = excluded.away_team,
                    status = excluded.status,
                    home_score = excluded.home_score,
                    away_score = excluded.away_score,
                    competition_code = excluded.competition_code,
                    updated_at = datetime('now')
                WHERE matches.source != 'manual'
                """,
                (m.match_id, m.matchday, m.match_date.isoformat(), hid, aid,
                 h_name, a_name, m.status, m.home_score, m.away_score,
                 m.competition_code or comp),
            )

        conn.commit()
        return {
            "teams": len(teams_list),
            "players": len(players_list),
            "matches": len(matches),
        }
    finally:
        conn.close()


# ==================== CRUD: TEAMS (ĐỘI BÓNG) ====================

def create_team(name: str,
                short_name: str = "",
                tla: str = "",
                venue: str = "",
                founded: Optional[int] = None,
                crest: str = "",
                competition_code: str = config.DEFAULT_COMPETITION,
                team_id: Optional[int] = None,
                source: str = "manual",
                db_path: str = config.DB_PATH) -> int:
    name_clean = " ".join(str(name).split())
    if not name_clean:
        raise ValueError("Tên đội bóng không được để trống.")
    short_clean = " ".join(str(short_name or name_clean).split())
    comp = _norm_comp(competition_code)
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        _ensure_unique_team_name(conn, name_clean, short_clean, comp)
        tid = int(team_id) if team_id is not None else _next_manual_id(conn, "teams", "team_id")
        conn.execute(
            """
            INSERT INTO teams (team_id, name, short_name, tla, crest, venue, founded, competition_code, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (tid, name_clean, short_clean, tla.strip().upper()[:5], crest.strip(),
             venue.strip(), founded, comp, source),
        )
        conn.commit()
        return tid
    finally:
        conn.close()


def list_teams(competition_code: Optional[str] = None,
               query: str = "",
               db_path: str = config.DB_PATH) -> list[dict]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        sql = """
        SELECT t.*,
               (SELECT COUNT(*) FROM players p WHERE p.team_id = t.team_id) AS player_count
        FROM teams t
        WHERE 1=1
        """
        params: list = []
        if competition_code:
            comp = _norm_comp(competition_code)
            sql += """
            AND (
                t.competition_code = ?
                OR t.team_id IN (SELECT home_team_id FROM matches WHERE competition_code = ? AND home_team_id IS NOT NULL)
                OR t.team_id IN (SELECT away_team_id FROM matches WHERE competition_code = ? AND away_team_id IS NOT NULL)
            )
            """
            params.extend([comp, comp, comp])
        if query and query.strip():
            like = f"%{query.strip()}%"
            sql += " AND (t.name LIKE ? OR t.short_name LIKE ? OR t.tla LIKE ? OR t.venue LIKE ?)"
            params.extend([like, like, like, like])
        sql += " ORDER BY t.short_name COLLATE NOCASE"
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def get_team(team_id: int, db_path: str = config.DB_PATH) -> Optional[dict]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM teams WHERE team_id = ?", (int(team_id),)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def update_team(team_id: int,
                name: str,
                short_name: str,
                tla: str = "",
                venue: str = "",
                founded: Optional[int] = None,
                crest: str = "",
                db_path: str = config.DB_PATH) -> bool:
    name_clean = " ".join(str(name).split())
    short_clean = " ".join(str(short_name or name_clean).split())
    if not name_clean:
        raise ValueError("Tên đội bóng không được để trống.")
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        existing = conn.execute("SELECT competition_code FROM teams WHERE team_id = ?", (int(team_id),)).fetchone()
        if not existing:
            return False
        _ensure_unique_team_name(conn, name_clean, short_clean, existing["competition_code"], exclude_team_id=team_id)

        cur = conn.execute(
            """
            UPDATE teams
            SET name = ?, short_name = ?, tla = ?, venue = ?, founded = ?, crest = ?,
                source = 'manual', updated_at = datetime('now')
            WHERE team_id = ?
            """,
            (name_clean, short_clean, tla.strip().upper()[:5], venue.strip(),
             founded, crest.strip(), int(team_id)),
        )
        conn.execute("UPDATE matches SET home_team = ? WHERE home_team_id = ?", (short_clean, int(team_id)))
        conn.execute("UPDATE matches SET away_team = ? WHERE away_team_id = ?", (short_clean, int(team_id)))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def delete_team(team_id: int, cascade_matches: bool = False, db_path: str = config.DB_PATH) -> bool:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        tid = int(team_id)
        cnt_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM matches WHERE home_team_id = ? OR away_team_id = ?",
            (tid, tid),
        ).fetchone()
        match_count = int(cnt_row["cnt"]) if cnt_row else 0
        if match_count > 0:
            if not cascade_matches:
                raise ValueError(
                    f"Đội này đang có {match_count} trận đấu liên quan. "
                    "Hãy tích 'Xóa kèm các trận đấu liên quan' hoặc xóa trận trước."
                )
            conn.execute("DELETE FROM matches WHERE home_team_id = ? OR away_team_id = ?", (tid, tid))

        cur = conn.execute("DELETE FROM teams WHERE team_id = ?", (tid,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


# ==================== CRUD: PLAYERS (CẦU THỦ) ====================

def create_player(name: str,
                  team_id: Optional[int] = None,
                  position: str = "",
                  nationality: str = "",
                  date_of_birth: str = "",
                  shirt_number: Optional[int] = None,
                  goals: int = 0,
                  assists: int = 0,
                  matches_played: int = 0,
                  competition_code: str = config.DEFAULT_COMPETITION,
                  player_id: Optional[int] = None,
                  source: str = "manual",
                  db_path: str = config.DB_PATH) -> int:
    name_clean = " ".join(str(name).split())
    if not name_clean:
        raise ValueError("Tên cầu thủ không được để trống.")
    if goals < 0 or assists < 0 or matches_played < 0:
        raise ValueError("Số bàn thắng, kiến tạo và số trận không được âm.")
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        pid = int(player_id) if player_id is not None else _next_manual_id(conn, "players", "player_id")
        conn.execute(
            """
            INSERT INTO players (
                player_id, team_id, name, position, nationality, date_of_birth,
                shirt_number, goals, assists, matches_played, competition_code, source
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (pid, team_id, name_clean, position.strip(), nationality.strip(),
             date_of_birth.strip(), shirt_number, int(goals), int(assists),
             int(matches_played), _norm_comp(competition_code), source),
        )
        conn.commit()
        return pid
    finally:
        conn.close()


def list_players(competition_code: Optional[str] = None,
                 team_id: Optional[int] = None,
                 position: Optional[str] = None,
                 query: str = "",
                 db_path: str = config.DB_PATH) -> list[dict]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        sql = """
        SELECT p.*,
               COALESCE(t.short_name, t.name, '(Chưa gán đội)') AS team_name,
               COALESCE(t.tla, '') AS team_tla
        FROM players p
        LEFT JOIN teams t ON p.team_id = t.team_id
        WHERE 1=1
        """
        params: list = []
        if competition_code:
            sql += " AND p.competition_code = ?"
            params.append(_norm_comp(competition_code))
        if team_id is not None:
            sql += " AND p.team_id = ?"
            params.append(int(team_id))
        if position and position.strip() and position != "Tất cả":
            sql += " AND LOWER(p.position) LIKE ?"
            params.append(f"%{position.strip().lower()}%")
        if query and query.strip():
            like = f"%{query.strip()}%"
            sql += " AND (p.name LIKE ? OR p.nationality LIKE ? OR COALESCE(t.short_name, '') LIKE ?)"
            params.extend([like, like, like])
        sql += " ORDER BY p.goals DESC, p.assists DESC, p.name COLLATE NOCASE"
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def get_player(player_id: int, db_path: str = config.DB_PATH) -> Optional[dict]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT p.*, COALESCE(t.short_name, t.name, '') AS team_name
            FROM players p
            LEFT JOIN teams t ON p.team_id = t.team_id
            WHERE p.player_id = ?
            """,
            (int(player_id),),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def update_player(player_id: int,
                  name: str,
                  team_id: Optional[int] = None,
                  position: str = "",
                  nationality: str = "",
                  date_of_birth: str = "",
                  shirt_number: Optional[int] = None,
                  goals: int = 0,
                  assists: int = 0,
                  matches_played: int = 0,
                  db_path: str = config.DB_PATH) -> bool:
    name_clean = " ".join(str(name).split())
    if not name_clean:
        raise ValueError("Tên cầu thủ không được để trống.")
    if goals < 0 or assists < 0 or matches_played < 0:
        raise ValueError("Số bàn thắng, kiến tạo và số trận không được âm.")
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            """
            UPDATE players
            SET name = ?, team_id = ?, position = ?, nationality = ?, date_of_birth = ?,
                shirt_number = ?, goals = ?, assists = ?, matches_played = ?,
                source = 'manual', updated_at = datetime('now')
            WHERE player_id = ?
            """,
            (name_clean, team_id, position.strip(), nationality.strip(), date_of_birth.strip(),
             shirt_number, int(goals), int(assists), int(matches_played), int(player_id)),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def delete_player(player_id: int, db_path: str = config.DB_PATH) -> bool:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        cur = conn.execute("DELETE FROM players WHERE player_id = ?", (int(player_id),))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


# ==================== CRUD: MATCHES (TRẬN ĐẤU) ====================

_MATCH_JOIN_SELECT = """
SELECT m.match_id,
       m.matchday,
       m.match_date,
       m.home_team_id,
       m.away_team_id,
       COALESCE(ht.short_name, ht.name, m.home_team) AS home_team,
       COALESCE(at.short_name, at.name, m.away_team) AS away_team,
       m.status,
       m.home_score,
       m.away_score,
       m.competition_code,
       m.source,
       m.updated_at
FROM matches m
LEFT JOIN teams ht ON m.home_team_id = ht.team_id
LEFT JOIN teams at ON m.away_team_id = at.team_id
"""


def _validate_match_inputs(match_date_val, home_team: str, away_team: str,
                           status: str, home_score: Optional[int], away_score: Optional[int],
                           home_team_id: Optional[int] = None, away_team_id: Optional[int] = None):
    h_name = " ".join(str(home_team).split())
    a_name = " ".join(str(away_team).split())
    if not h_name or not a_name:
        raise ValueError("Tên đội nhà và đội khách không được để trống.")
    if (home_team_id is not None and away_team_id is not None and home_team_id == away_team_id) or (h_name.lower() == a_name.lower()):
        raise ValueError("Đội nhà không được trùng với đội khách.")

    d_str = match_date_val.isoformat() if isinstance(match_date_val, date) else str(match_date_val)[:10]
    datetime.strptime(d_str, "%Y-%m-%d")

    st_clean = status.strip().upper()
    if st_clean == "FINISHED":
        if home_score is None or away_score is None:
            raise ValueError("Trận đã kết thúc (FINISHED) phải nhập đủ tỷ số.")
        if home_score < 0 or away_score < 0:
            raise ValueError("Tỷ số không được là số âm.")
    else:
        home_score = None
        away_score = None
    return d_str, h_name, a_name, st_clean, home_score, away_score


def create_match(match_date_val,
                 home_team: str,
                 away_team: str,
                 status: str = "SCHEDULED",
                 matchday: Optional[int] = 1,
                 home_score: Optional[int] = None,
                 away_score: Optional[int] = None,
                 home_team_id: Optional[int] = None,
                 away_team_id: Optional[int] = None,
                 competition_code: str = config.DEFAULT_COMPETITION,
                 match_id: Optional[int] = None,
                 source: str = "manual",
                 db_path: str = config.DB_PATH) -> int:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        if home_team_id is not None:
            row = conn.execute("SELECT short_name FROM teams WHERE team_id = ?", (int(home_team_id),)).fetchone()
            if row:
                home_team = row["short_name"]
        if away_team_id is not None:
            row = conn.execute("SELECT short_name FROM teams WHERE team_id = ?", (int(away_team_id),)).fetchone()
            if row:
                away_team = row["short_name"]

        d_str, h_name, a_name, st_clean, hs, as_ = _validate_match_inputs(
            match_date_val, home_team, away_team, status, home_score, away_score, home_team_id, away_team_id
        )
        mid = int(match_id) if match_id is not None else _next_manual_id(conn, "matches", "match_id")
        conn.execute(
            """
            INSERT INTO matches (
                match_id, matchday, match_date, home_team_id, away_team_id,
                home_team, away_team, status, home_score, away_score, competition_code, source
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (mid, matchday, d_str, home_team_id, away_team_id, h_name, a_name,
             st_clean, hs, as_, _norm_comp(competition_code), source),
        )
        conn.commit()
        return mid
    finally:
        conn.close()


def list_matches(competition_code: Optional[str] = None,
                 status: Optional[str] = None,
                 query: str = "",
                 db_path: str = config.DB_PATH) -> list[Match]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        sql = _MATCH_JOIN_SELECT + " WHERE 1=1"
        params: list = []
        if competition_code:
            sql += " AND m.competition_code = ?"
            params.append(_norm_comp(competition_code))
        if status and status != "Tất cả":
            sql += " AND m.status = ?"
            params.append(status.strip().upper())
        if query and query.strip():
            like = f"%{query.strip()}%"
            sql += " AND (COALESCE(ht.short_name, ht.name, m.home_team) LIKE ? OR COALESCE(at.short_name, at.name, m.away_team) LIKE ?)"
            params.extend([like, like])
        sql += " ORDER BY m.match_date ASC, m.match_id ASC"
        rows = conn.execute(sql, params).fetchall()
        return [Match.from_dict(dict(r)) for r in rows]
    finally:
        conn.close()


def list_match_dicts(competition_code: Optional[str] = None,
                     status: Optional[str] = None,
                     query: str = "",
                     db_path: str = config.DB_PATH) -> list[dict]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        sql = _MATCH_JOIN_SELECT + " WHERE 1=1"
        params: list = []
        if competition_code:
            sql += " AND m.competition_code = ?"
            params.append(_norm_comp(competition_code))
        if status and status != "Tất cả":
            sql += " AND m.status = ?"
            params.append(status.strip().upper())
        if query and query.strip():
            like = f"%{query.strip()}%"
            sql += " AND (COALESCE(ht.short_name, ht.name, m.home_team) LIKE ? OR COALESCE(at.short_name, at.name, m.away_team) LIKE ?)"
            params.extend([like, like])
        sql += " ORDER BY m.match_date DESC, m.match_id DESC"
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def get_match(match_id: int, db_path: str = config.DB_PATH) -> Optional[dict]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        row = conn.execute(_MATCH_JOIN_SELECT + " WHERE m.match_id = ?", (int(match_id),)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def update_match(match_id: int,
                 match_date_val,
                 home_team: str,
                 away_team: str,
                 status: str,
                 matchday: Optional[int] = None,
                 home_score: Optional[int] = None,
                 away_score: Optional[int] = None,
                 home_team_id: Optional[int] = None,
                 away_team_id: Optional[int] = None,
                 db_path: str = config.DB_PATH) -> bool:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        if home_team_id is not None:
            row = conn.execute("SELECT short_name FROM teams WHERE team_id = ?", (int(home_team_id),)).fetchone()
            if row:
                home_team = row["short_name"]
        if away_team_id is not None:
            row = conn.execute("SELECT short_name FROM teams WHERE team_id = ?", (int(away_team_id),)).fetchone()
            if row:
                away_team = row["short_name"]

        d_str, h_name, a_name, st_clean, hs, as_ = _validate_match_inputs(
            match_date_val, home_team, away_team, status, home_score, away_score, home_team_id, away_team_id
        )
        cur = conn.execute(
            """
            UPDATE matches
            SET matchday = ?, match_date = ?, home_team_id = ?, away_team_id = ?,
                home_team = ?, away_team = ?, status = ?, home_score = ?, away_score = ?,
                source = 'manual', updated_at = datetime('now')
            WHERE match_id = ?
            """,
            (matchday, d_str, home_team_id, away_team_id, h_name, a_name,
             st_clean, hs, as_, int(match_id)),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def delete_match(match_id: int, db_path: str = config.DB_PATH) -> bool:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        cur = conn.execute("DELETE FROM matches WHERE match_id = ?", (int(match_id),))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def list_competitions_in_db(db_path: str = config.DB_PATH) -> list[str]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT DISTINCT competition_code FROM matches ORDER BY competition_code").fetchall()
        return [r["competition_code"] for r in rows if r["competition_code"]]
    finally:
        conn.close()
