"""
clean.py - Làm sạch JSON thô và chuyển thành cấu trúc Python chuẩn (Match, Team, Player).

- Làm sạch trận đấu: chuẩn hóa chuỗi, ép kiểu, chuẩn hóa ngày, giữ home_team_id/away_team_id,
  loại trùng ID, ghi nhận bản ghi lỗi kèm lý do vào `rejects`.
- Làm sạch đội bóng từ endpoint /teams hoặc rút trích tự động từ dữ liệu trận đấu.
- Làm sạch & hợp nhất danh sách cầu thủ từ /teams (squad) và /scorers.
- Hỗ trợ chuyển đổi sang Pandas DataFrame để phục vụ phân tích.
"""
from datetime import datetime
from typing import Optional

import pandas as pd

from models import Match, Player, Team

VALID_STATUS = {"SCHEDULED", "TIMED", "IN_PLAY", "PAUSED", "FINISHED",
                "POSTPONED", "SUSPENDED", "CANCELLED", "AWARDED"}


def _clean_text(value) -> str:
    """Bỏ khoảng trắng đầu/cuối và gộp khoảng trắng thừa ở giữa."""
    return " ".join(str(value or "").split())


def _clean_score(value):
    """None -> None; '2' hoặc 2 -> 2; chữ / số âm -> ValueError."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return None
    if isinstance(value, bool):
        raise ValueError(f"tỷ số sai định dạng: {value!r}")
    try:
        number = int(str(value).strip())
    except ValueError:
        raise ValueError(f"tỷ số không phải số nguyên: {value!r}")
    if number < 0:
        raise ValueError(f"tỷ số âm: {number}")
    return number


def _team_name(team) -> str:
    if not isinstance(team, dict):
        return ""
    return _clean_text(team.get("shortName") or team.get("name"))


def _team_id(team) -> Optional[int]:
    if not isinstance(team, dict):
        return None
    try:
        tid = team.get("id")
        return int(tid) if tid is not None else None
    except (TypeError, ValueError):
        return None


def _clean_one_match(raw: dict, competition_code: str = "") -> Match:
    """Làm sạch 1 bản ghi trận đấu. Raise ValueError (kèm lý do) nếu không cứu được."""
    if not isinstance(raw, dict):
        raise ValueError("bản ghi không phải đối tượng")

    # id
    try:
        match_id = int(raw["id"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("thiếu hoặc sai 'id'")

    # đội bóng (ưu tiên nhận diện bằng team_id khi có)
    home_raw, away_raw = raw.get("homeTeam"), raw.get("awayTeam")
    home, away = _team_name(home_raw), _team_name(away_raw)
    home_id, away_id = _team_id(home_raw), _team_id(away_raw)
    if not home:
        raise ValueError("thiếu tên đội nhà")
    if not away:
        raise ValueError("thiếu tên đội khách")
    if (home_id is not None and away_id is not None and home_id == away_id) or (home.lower() == away.lower()):
        raise ValueError("đội nhà trùng đội khách")

    # ngày (chuẩn hóa về kiểu date)
    try:
        match_date = datetime.strptime(str(raw["utcDate"])[:10], "%Y-%m-%d").date()
    except (KeyError, ValueError):
        raise ValueError(f"ngày sai định dạng: {raw.get('utcDate')!r}")

    # trạng thái
    status = _clean_text(raw.get("status")).upper()
    if status not in VALID_STATUS:
        raise ValueError(f"trạng thái lạ: {raw.get('status')!r}")

    # vòng đấu
    try:
        matchday = int(raw["matchday"]) if raw.get("matchday") is not None else None
    except (TypeError, ValueError):
        matchday = None

    # tỷ số: chỉ giữ khi trận đã kết thúc
    score = (raw.get("score") or {}).get("fullTime") or {}
    home_score, away_score = _clean_score(score.get("home")), _clean_score(score.get("away"))
    if status == "FINISHED":
        if home_score is None or away_score is None:
            raise ValueError("trận FINISHED nhưng thiếu tỷ số")
    else:
        home_score = away_score = None

    return Match(
        match_id=match_id,
        matchday=matchday,
        match_date=match_date,
        home_team=home,
        away_team=away,
        status=status,
        home_score=home_score,
        away_score=away_score,
        home_team_id=home_id,
        away_team_id=away_id,
        competition_code=competition_code,
        source="api",
    )


def clean_matches(raw: dict, competition_code: str = ""):
    """
    raw: JSON thô của API.
    Trả về (matches, rejects):
        matches: list[Match] đã sạch, không trùng, sắp theo ngày
        rejects: list[dict] gồm {'match_id', 'reason'} cho từng bản ghi bị loại
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("matches"), list):
        raise ValueError("Dữ liệu thô sai định dạng: thiếu danh sách 'matches'.")

    comp_code = competition_code or _clean_text((raw.get("competition") or {}).get("code"))
    matches, rejects, seen = [], [], set()
    for item in raw["matches"]:
        rid = item.get("id") if isinstance(item, dict) else None
        try:
            match = _clean_one_match(item, competition_code=comp_code)
            if match.match_id in seen:
                raise ValueError("trùng id với bản ghi trước")
            seen.add(match.match_id)
            matches.append(match)
        except ValueError as e:
            rejects.append({"match_id": rid, "reason": str(e)})

    matches.sort(key=lambda m: (m.match_date, m.match_id))
    return matches, rejects


def clean_teams_from_matches(raw: dict, competition_code: str = "") -> list[Team]:
    """Rút trích danh sách Team chuẩn từ homeTeam/awayTeam trong JSON matches (dùng team_id làm khóa)."""
    if not isinstance(raw, dict) or not isinstance(raw.get("matches"), list):
        return []
    comp_code = competition_code or _clean_text((raw.get("competition") or {}).get("code"))
    by_id = {}
    for item in raw["matches"]:
        if not isinstance(item, dict):
            continue
        for side in ("homeTeam", "awayTeam"):
            t = item.get(side)
            tid = _team_id(t)
            name = _clean_text((t or {}).get("name")) if isinstance(t, dict) else ""
            short_name = _team_name(t)
            if tid is None or not short_name:
                continue
            if tid not in by_id:
                by_id[tid] = Team(
                    team_id=tid,
                    name=name or short_name,
                    short_name=short_name,
                    tla=_clean_text(t.get("tla")),
                    crest=_clean_text(t.get("crest")),
                    competition_code=comp_code,
                    source="api",
                )
    return sorted(by_id.values(), key=lambda x: x.short_name.lower())


def clean_teams(raw: dict, competition_code: str = "") -> tuple[list[Team], list[dict]]:
    """Làm sạch danh sách đội từ endpoint /competitions/{code}/teams."""
    if not isinstance(raw, dict) or not isinstance(raw.get("teams"), list):
        raise ValueError("Dữ liệu thô sai định dạng: thiếu danh sách 'teams'.")

    comp_code = competition_code or _clean_text((raw.get("competition") or {}).get("code"))
    teams, rejects, seen = [], [], set()
    for item in raw["teams"]:
        rid = item.get("id") if isinstance(item, dict) else None
        try:
            if not isinstance(item, dict):
                raise ValueError("bản ghi đội không phải đối tượng")
            tid = _team_id(item)
            if tid is None:
                raise ValueError("thiếu hoặc sai 'id' đội")
            if tid in seen:
                raise ValueError("trùng team_id")
            name = _clean_text(item.get("name"))
            short_name = _team_name(item) or name
            if not name and not short_name:
                raise ValueError("thiếu tên đội")
            founded = None
            if item.get("founded") is not None:
                try:
                    founded = int(item["founded"])
                except (TypeError, ValueError):
                    founded = None
            seen.add(tid)
            teams.append(Team(
                team_id=tid,
                name=name or short_name,
                short_name=short_name,
                tla=_clean_text(item.get("tla")),
                crest=_clean_text(item.get("crest")),
                venue=_clean_text(item.get("venue")),
                founded=founded,
                competition_code=comp_code,
                source="api",
            ))
        except ValueError as e:
            rejects.append({"team_id": rid, "reason": str(e)})
    teams.sort(key=lambda x: x.short_name.lower())
    return teams, rejects


def clean_players(teams_raw: Optional[dict] = None,
                  scorers_raw: Optional[dict] = None,
                  competition_code: str = "") -> tuple[list[Player], list[dict]]:
    """
    Làm sạch và hợp nhất dữ liệu cầu thủ từ /teams (squad) và /scorers (thống kê bàn thắng/kiến tạo).
    """
    comp_code = competition_code
    if not comp_code:
        for src in (teams_raw, scorers_raw):
            if isinstance(src, dict):
                comp_code = _clean_text((src.get("competition") or {}).get("code"))
                if comp_code:
                    break

    by_id: dict[int, Player] = {}
    rejects: list[dict] = []

    # 1. Lấy danh sách đội hình (squad) từ teams_raw
    if isinstance(teams_raw, dict) and isinstance(teams_raw.get("teams"), list):
        for team in teams_raw["teams"]:
            if not isinstance(team, dict):
                continue
            tid = _team_id(team)
            tname = _team_name(team)
            for p in team.get("squad") or []:
                pid = p.get("id") if isinstance(p, dict) else None
                try:
                    if not isinstance(p, dict) or pid is None:
                        raise ValueError("thiếu thông tin hoặc id cầu thủ")
                    player_id = int(pid)
                    name = _clean_text(p.get("name"))
                    if not name:
                        raise ValueError("thiếu tên cầu thủ")
                    shirt = None
                    if p.get("shirtNumber") is not None:
                        try:
                            shirt = int(p["shirtNumber"])
                        except (TypeError, ValueError):
                            shirt = None
                    by_id[player_id] = Player(
                        player_id=player_id,
                        name=name,
                        team_id=tid,
                        team_name=tname,
                        position=_clean_text(p.get("position")),
                        nationality=_clean_text(p.get("nationality")),
                        date_of_birth=_clean_text(p.get("dateOfBirth"))[:10],
                        shirt_number=shirt,
                        competition_code=comp_code,
                        source="api",
                    )
                except (TypeError, ValueError) as e:
                    rejects.append({"player_id": pid, "reason": str(e)})

    # 2. Bổ sung / cập nhật thống kê ghi bàn & kiến tạo từ scorers_raw
    if isinstance(scorers_raw, dict) and isinstance(scorers_raw.get("scorers"), list):
        for row in scorers_raw["scorers"]:
            if not isinstance(row, dict):
                continue
            p_info = row.get("player") or {}
            t_info = row.get("team") or {}
            pid = p_info.get("id")
            try:
                if pid is None:
                    raise ValueError("thiếu player_id trong scorers")
                player_id = int(pid)
                name = _clean_text(p_info.get("name"))
                if not name:
                    raise ValueError("thiếu tên cầu thủ trong scorers")
                goals = max(0, int(row.get("goals") or 0))
                assists = max(0, int(row.get("assists") or 0))
                played = max(0, int(row.get("playedMatches") or 0))
                tid = _team_id(t_info)
                tname = _team_name(t_info)
                pos = _clean_text(p_info.get("position") or p_info.get("section"))
                nat = _clean_text(p_info.get("nationality"))
                dob = _clean_text(p_info.get("dateOfBirth"))[:10]

                if player_id in by_id:
                    existing = by_id[player_id]
                    existing.goals = goals
                    existing.assists = assists
                    existing.matches_played = played
                    if not existing.position and pos:
                        existing.position = pos
                    if not existing.nationality and nat:
                        existing.nationality = nat
                    if existing.team_id is None and tid is not None:
                        existing.team_id = tid
                        existing.team_name = tname
                else:
                    by_id[player_id] = Player(
                        player_id=player_id,
                        name=name,
                        team_id=tid,
                        team_name=tname,
                        position=pos,
                        nationality=nat,
                        date_of_birth=dob,
                        goals=goals,
                        assists=assists,
                        matches_played=played,
                        competition_code=comp_code,
                        source="api",
                    )
            except (TypeError, ValueError) as e:
                rejects.append({"player_id": pid, "reason": str(e)})

    players = sorted(by_id.values(), key=lambda x: (-x.goals, -x.assists, x.name.lower()))
    return players, rejects


def matches_to_dataframe(matches: list) -> pd.DataFrame:
    """Chuyển danh sách Match (hoặc dict) sang Pandas DataFrame đã chuẩn hóa kiểu dữ liệu."""
    rows = [m.to_dict() if hasattr(m, "to_dict") else dict(m) for m in matches]
    if not rows:
        return pd.DataFrame(columns=[
            "match_id", "matchday", "match_date", "home_team", "away_team",
            "status", "home_score", "away_score", "result", "total_goals",
            "home_team_id", "away_team_id",
        ])
    df = pd.DataFrame(rows)
    df["match_date"] = pd.to_datetime(df["match_date"], errors="coerce")
    for col in ("match_id", "matchday", "home_score", "away_score", "total_goals", "home_team_id", "away_team_id"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df
