"""
models.py - Cấu trúc dữ liệu Python cho Đội bóng, Cầu thủ và Trận đấu.

- Match : 12 thuộc tính (10 thuộc tính lưu trữ + 2 thuộc tính suy ra từ tỷ số)
- Team  : thông tin đội bóng (dùng team_id làm khóa nhận diện chuẩn)
- Player: thông tin cầu thủ + thống kê ghi bàn, kiến tạo, số trận
"""
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional

# Thứ tự cột khi ghi CSV cho bảng trận đấu (giữ 10 cột đầu tương thích ngược)
FIELDS = [
    "match_id", "matchday", "match_date", "home_team", "away_team",
    "status", "home_score", "away_score", "result", "total_goals",
    "home_team_id", "away_team_id",
]


def _to_int(value) -> Optional[int]:
    if value is None or str(value).strip() == "":
        return None
    return int(float(value)) if isinstance(value, str) and value.strip().endswith(".0") else int(value)


@dataclass
class Team:
    team_id: int
    name: str
    short_name: str
    tla: str = ""
    crest: str = ""
    venue: str = ""
    founded: Optional[int] = None
    competition_code: str = ""
    source: str = "api"

    def to_dict(self) -> dict:
        return {
            "team_id": self.team_id,
            "name": self.name,
            "short_name": self.short_name,
            "tla": self.tla,
            "crest": self.crest,
            "venue": self.venue,
            "founded": self.founded,
            "competition_code": self.competition_code,
            "source": self.source,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Team":
        try:
            name = str(d["name"]).strip()
            short_name = str(d.get("short_name") or name).strip()
            return cls(
                team_id=int(d["team_id"]),
                name=name,
                short_name=short_name,
                tla=str(d.get("tla") or "").strip(),
                crest=str(d.get("crest") or "").strip(),
                venue=str(d.get("venue") or "").strip(),
                founded=_to_int(d.get("founded")),
                competition_code=str(d.get("competition_code") or "").strip(),
                source=str(d.get("source") or "api").strip(),
            )
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError(f"dữ liệu đội bóng không hợp lệ: {e}") from e


@dataclass
class Player:
    player_id: int
    name: str
    team_id: Optional[int] = None
    team_name: str = ""
    position: str = ""
    nationality: str = ""
    date_of_birth: str = ""
    shirt_number: Optional[int] = None
    goals: int = 0
    assists: int = 0
    matches_played: int = 0
    competition_code: str = ""
    source: str = "api"

    @property
    def goal_contributions(self) -> int:
        return (self.goals or 0) + (self.assists or 0)

    def to_dict(self) -> dict:
        return {
            "player_id": self.player_id,
            "team_id": self.team_id,
            "team_name": self.team_name,
            "name": self.name,
            "position": self.position,
            "nationality": self.nationality,
            "date_of_birth": self.date_of_birth,
            "shirt_number": self.shirt_number,
            "goals": self.goals,
            "assists": self.assists,
            "matches_played": self.matches_played,
            "competition_code": self.competition_code,
            "source": self.source,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Player":
        try:
            return cls(
                player_id=int(d["player_id"]),
                name=str(d["name"]).strip(),
                team_id=_to_int(d.get("team_id")),
                team_name=str(d.get("team_name") or "").strip(),
                position=str(d.get("position") or "").strip(),
                nationality=str(d.get("nationality") or "").strip(),
                date_of_birth=str(d.get("date_of_birth") or "").strip(),
                shirt_number=_to_int(d.get("shirt_number")),
                goals=max(0, _to_int(d.get("goals")) or 0),
                assists=max(0, _to_int(d.get("assists")) or 0),
                matches_played=max(0, _to_int(d.get("matches_played")) or 0),
                competition_code=str(d.get("competition_code") or "").strip(),
                source=str(d.get("source") or "api").strip(),
            )
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError(f"dữ liệu cầu thủ không hợp lệ: {e}") from e


@dataclass
class Match:
    match_id: int
    matchday: Optional[int]
    match_date: date
    home_team: str
    away_team: str
    status: str
    home_score: Optional[int] = None
    away_score: Optional[int] = None
    home_team_id: Optional[int] = None
    away_team_id: Optional[int] = None
    competition_code: str = ""
    source: str = "api"

    # ----- 2 thuộc tính suy ra từ tỷ số -----
    @property
    def is_finished(self) -> bool:
        return (self.status == "FINISHED"
                and self.home_score is not None
                and self.away_score is not None)

    @property
    def result(self) -> Optional[str]:
        """'H' = đội nhà thắng, 'D' = hòa, 'A' = đội khách thắng, None = chưa đá."""
        if not self.is_finished:
            return None
        if self.home_score > self.away_score:
            return "H"
        if self.home_score < self.away_score:
            return "A"
        return "D"

    @property
    def total_goals(self) -> Optional[int]:
        return self.home_score + self.away_score if self.is_finished else None

    # ----- chuyển đổi qua lại với dict (để ghi/đọc CSV, JSON) -----
    def to_dict(self) -> dict:
        return {
            "match_id": self.match_id,
            "matchday": self.matchday,
            "match_date": self.match_date.isoformat(),
            "home_team": self.home_team,
            "away_team": self.away_team,
            "status": self.status,
            "home_score": self.home_score,
            "away_score": self.away_score,
            "result": self.result,
            "total_goals": self.total_goals,
            "home_team_id": self.home_team_id,
            "away_team_id": self.away_team_id,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Match":
        """Dựng lại Match từ dict (đọc từ CSV/JSON). Raise ValueError nếu dòng hỏng."""
        try:
            return cls(
                match_id=int(d["match_id"]),
                matchday=_to_int(d.get("matchday")),
                match_date=datetime.strptime(str(d["match_date"])[:10], "%Y-%m-%d").date(),
                home_team=str(d["home_team"]).strip(),
                away_team=str(d["away_team"]).strip(),
                status=str(d["status"]).strip(),
                home_score=_to_int(d.get("home_score")),
                away_score=_to_int(d.get("away_score")),
                home_team_id=_to_int(d.get("home_team_id")),
                away_team_id=_to_int(d.get("away_team_id")),
                competition_code=str(d.get("competition_code") or "").strip(),
                source=str(d.get("source") or "api").strip(),
            )
        except (KeyError, TypeError) as e:
            raise ValueError(f"thiếu cột/giá trị: {e}") from e
