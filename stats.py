"""
stats.py - Phân tích và tổng hợp thống kê bóng đá bằng thư viện Pandas (groupby, merge, pivot_table).

Bao gồm:
1. Bảng xếp hạng (standings / standings_df) - có hỗ trợ lọc theo khoảng vòng đấu
2. Phong độ N trận gần nhất (team_form)
3. Lợi thế sân nhà (home_advantage)
4. Ghi bàn sân nhà vs sân khách (home_away_split - dùng groupby + merge)
5. Top trận đấu nổi bật (top_matches)
6. Diễn biến điểm & thứ hạng theo vòng (standings_progression_df)
7. Phân bố tỷ số & tổng bàn thắng (scoreline_distribution_df)
8. Ma trận kết quả đối đầu (results_matrix_df - dùng pivot_table)
9. So sánh 2 đội bóng & đối đầu H2H (team_comparison, head_to_head_df)
10. So sánh 2 cầu thủ (player_comparison)
"""
from collections import defaultdict
from typing import Optional

import pandas as pd

import clean


def _finished(matches: list) -> list:
    return [m for m in matches if getattr(m, "is_finished", False)]


def _finished_df(matches: list,
                 min_matchday: Optional[int] = None,
                 max_matchday: Optional[int] = None) -> pd.DataFrame:
    df = clean.matches_to_dataframe(matches)
    if df.empty:
        return df
    mask = (df["status"] == "FINISHED") & df["home_score"].notna() & df["away_score"].notna()
    df = df.loc[mask].copy()
    if min_matchday is not None:
        df = df.loc[df["matchday"].fillna(0) >= min_matchday]
    if max_matchday is not None:
        df = df.loc[df["matchday"].fillna(0) <= max_matchday]
    if df.empty:
        return df
    df["home_score"] = df["home_score"].astype(int)
    df["away_score"] = df["away_score"].astype(int)
    df["total_goals"] = df["home_score"] + df["away_score"]
    df["goal_diff"] = df["home_score"] - df["away_score"]
    return df


def _team_perspective_df(df_done: pd.DataFrame) -> pd.DataFrame:
    """Duỗi phẳng mỗi trận thành 2 dòng (góc nhìn đội nhà và góc nhìn đội khách)."""
    if df_done.empty:
        return pd.DataFrame(columns=[
            "match_id", "matchday", "match_date", "team_id", "team", "opponent",
            "is_home", "gf", "ga", "won", "draw", "lost", "points", "wdl", "clean_sheet",
        ])

    home = pd.DataFrame({
        "match_id": df_done["match_id"].values,
        "matchday": df_done["matchday"].values,
        "match_date": df_done["match_date"].values,
        "team_id": df_done["home_team_id"].values if "home_team_id" in df_done.columns else None,
        "team": df_done["home_team"].values,
        "opponent": df_done["away_team"].values,
        "is_home": True,
        "gf": df_done["home_score"].values,
        "ga": df_done["away_score"].values,
    })
    away = pd.DataFrame({
        "match_id": df_done["match_id"].values,
        "matchday": df_done["matchday"].values,
        "match_date": df_done["match_date"].values,
        "team_id": df_done["away_team_id"].values if "away_team_id" in df_done.columns else None,
        "team": df_done["away_team"].values,
        "opponent": df_done["home_team"].values,
        "is_home": False,
        "gf": df_done["away_score"].values,
        "ga": df_done["home_score"].values,
    })
    both = pd.concat([home, away], ignore_index=True)
    both["won"] = (both["gf"] > both["ga"]).astype(int)
    both["draw"] = (both["gf"] == both["ga"]).astype(int)
    both["lost"] = (both["gf"] < both["ga"]).astype(int)
    both["points"] = both["won"] * 3 + both["draw"]
    both["clean_sheet"] = (both["ga"] == 0).astype(int)
    both["wdl"] = both.apply(
        lambda r: "W" if r["won"] else ("D" if r["draw"] else "L"), axis=1
    )
    return both


# 1. Bảng xếp hạng (Pandas groupby) ------------------------------------------
def standings_df(matches: list,
                 min_matchday: Optional[int] = None,
                 max_matchday: Optional[int] = None) -> pd.DataFrame:
    df_done = _finished_df(matches, min_matchday=min_matchday, max_matchday=max_matchday)
    if df_done.empty:
        return pd.DataFrame(columns=["pos", "team_id", "team", "played", "won", "draw", "lost", "gf", "ga", "gd", "points"])

    tdf = _team_perspective_df(df_done)
    # Nếu mọi dòng đều có team_id, nhóm theo team_id để đảm bảo nhận diện chuẩn; nếu không, nhóm theo tên
    if tdf["team_id"].notna().all():
        agg = (
            tdf.groupby("team_id", as_index=False)
            .agg(
                team=("team", "first"),
                played=("match_id", "count"),
                won=("won", "sum"),
                draw=("draw", "sum"),
                lost=("lost", "sum"),
                gf=("gf", "sum"),
                ga=("ga", "sum"),
                points=("points", "sum"),
            )
        )
    else:
        agg = (
            tdf.groupby("team", as_index=False)
            .agg(
                team_id=("team_id", "first"),
                played=("match_id", "count"),
                won=("won", "sum"),
                draw=("draw", "sum"),
                lost=("lost", "sum"),
                gf=("gf", "sum"),
                ga=("ga", "sum"),
                points=("points", "sum"),
            )
        )
    agg["gd"] = agg["gf"] - agg["ga"]
    agg = agg.sort_values(
        by=["points", "gd", "gf", "team"],
        ascending=[False, False, False, True],
    ).reset_index(drop=True)
    agg.insert(0, "pos", range(1, len(agg) + 1))
    return agg[["pos", "team_id", "team", "played", "won", "draw", "lost", "gf", "ga", "gd", "points"]]


def standings(matches: list,
              min_matchday: Optional[int] = None,
              max_matchday: Optional[int] = None) -> list:
    df = standings_df(matches, min_matchday=min_matchday, max_matchday=max_matchday)
    if df.empty:
        return []
    return df.to_dict(orient="records")


def pure_python_standings(matches: list) -> list:
    """Bản Python thuần giữ lại để đối chiếu kiểm thử chéo với Pandas và SQL."""
    table = defaultdict(lambda: {"played": 0, "won": 0, "draw": 0, "lost": 0, "gf": 0, "ga": 0})
    for m in _finished(matches):
        for team, gf, ga in ((m.home_team, m.home_score, m.away_score),
                             (m.away_team, m.away_score, m.home_score)):
            row = table[team]
            row["played"] += 1
            row["gf"] += gf
            row["ga"] += ga
            if gf > ga:
                row["won"] += 1
            elif gf == ga:
                row["draw"] += 1
            else:
                row["lost"] += 1
    rows = [{"team": team, **r, "gd": r["gf"] - r["ga"], "points": 3 * r["won"] + r["draw"]}
            for team, r in table.items()]
    rows.sort(key=lambda r: (-r["points"], -r["gd"], -r["gf"], r["team"]))
    for i, r in enumerate(rows, start=1):
        r["pos"] = i
    return rows


# 2. Phong độ N trận gần nhất ------------------------------------------------
def team_form(matches: list, n: int = 5) -> list:
    df_done = _finished_df(matches)
    if df_done.empty:
        return []
    tdf = _team_perspective_df(df_done).sort_values(["match_date", "match_id"])
    last_n = tdf.groupby("team", as_index=False, group_keys=False).tail(n)
    agg = (
        last_n.groupby("team", as_index=False)
        .agg(
            form=("wdl", lambda s: "".join(s)),
            points=("points", "sum"),
            games=("match_id", "count"),
        )
        .sort_values(by=["points", "team"], ascending=[False, True])
        .reset_index(drop=True)
    )
    return agg.to_dict(orient="records")


# 3. Lợi thế sân nhà ---------------------------------------------------------
def home_advantage(matches: list) -> dict:
    df_done = _finished_df(matches)
    if df_done.empty:
        return {"matches": 0}
    total = int(len(df_done))
    counts = df_done["result"].value_counts()
    return {
        "matches": total,
        "home_wins": int(counts.get("H", 0)),
        "draws": int(counts.get("D", 0)),
        "away_wins": int(counts.get("A", 0)),
        "home_win_pct": round(100 * counts.get("H", 0) / total, 1),
        "draw_pct": round(100 * counts.get("D", 0) / total, 1),
        "away_win_pct": round(100 * counts.get("A", 0) / total, 1),
        "total_goals": int(df_done["total_goals"].sum()),
        "avg_goals_per_match": round(float(df_done["total_goals"].mean()), 2),
        "avg_home_goals": round(float(df_done["home_score"].mean()), 2),
        "avg_away_goals": round(float(df_done["away_score"].mean()), 2),
    }


# 4. Sân nhà vs sân khách (Pandas groupby + merge) ---------------------------
def home_away_split(matches: list) -> list:
    df_done = _finished_df(matches)
    if df_done.empty:
        return []
    home_avg = (
        df_done.groupby("home_team", as_index=False)["home_score"]
        .mean()
        .rename(columns={"home_team": "team", "home_score": "home_avg_goals"})
    )
    away_avg = (
        df_done.groupby("away_team", as_index=False)["away_score"]
        .mean()
        .rename(columns={"away_team": "team", "away_score": "away_avg_goals"})
    )
    merged = pd.merge(home_avg, away_avg, on="team", how="outer").fillna(0.0)
    merged["home_avg_goals"] = merged["home_avg_goals"].round(2)
    merged["away_avg_goals"] = merged["away_avg_goals"].round(2)
    merged["diff"] = (merged["home_avg_goals"] - merged["away_avg_goals"]).round(2)
    merged = merged.sort_values(by=["diff", "team"], ascending=[False, True]).reset_index(drop=True)
    return merged.to_dict(orient="records")


# 5. Trận đáng chú ý ---------------------------------------------------------
def top_matches(matches: list, by: str = "goals", n: int = 5) -> list:
    done = _finished(matches)
    if by == "goals":
        key = lambda m: m.total_goals
    elif by == "margin":
        key = lambda m: abs(m.home_score - m.away_score)
    else:
        raise ValueError("by phải là 'goals' hoặc 'margin'")
    return sorted(done, key=key, reverse=True)[:n]


# 6. Diễn biến điểm & thứ hạng theo vòng đấu ---------------------------------
def standings_progression_df(matches: list) -> pd.DataFrame:
    df_done = _finished_df(matches)
    if df_done.empty:
        return pd.DataFrame(columns=["matchday", "team", "points", "cum_points", "cum_gd", "rank"])
    tdf = _team_perspective_df(df_done)
    tdf = tdf.loc[tdf["matchday"].notna()].copy()
    if tdf.empty:
        return pd.DataFrame(columns=["matchday", "team", "points", "cum_points", "cum_gd", "rank"])
    tdf["matchday"] = tdf["matchday"].astype(int)
    tdf["gd"] = tdf["gf"] - tdf["ga"]

    by_md = (
        tdf.groupby(["team", "matchday"], as_index=False)
        .agg(points=("points", "sum"), gd=("gd", "sum"), gf=("gf", "sum"))
        .sort_values(["team", "matchday"])
    )
    by_md["cum_points"] = by_md.groupby("team")["points"].cumsum()
    by_md["cum_gd"] = by_md.groupby("team")["gd"].cumsum()
    by_md["cum_gf"] = by_md.groupby("team")["gf"].cumsum()

    # Tính thứ hạng tại từng vòng đấu
    by_md = by_md.sort_values(
        by=["matchday", "cum_points", "cum_gd", "cum_gf", "team"],
        ascending=[True, False, False, False, True],
    )
    by_md["rank"] = by_md.groupby("matchday").cumcount() + 1
    return by_md.reset_index(drop=True)


# 7. Phân bố tỷ số & tổng bàn thắng -----------------------------------------
def scoreline_distribution_df(matches: list, top_n: int = 12) -> pd.DataFrame:
    df_done = _finished_df(matches)
    if df_done.empty:
        return pd.DataFrame(columns=["scoreline", "count"])
    df_done["scoreline"] = df_done["home_score"].astype(str) + "-" + df_done["away_score"].astype(str)
    dist = (
        df_done.groupby("scoreline", as_index=False)["match_id"]
        .count()
        .rename(columns={"match_id": "count"})
        .sort_values(["count", "scoreline"], ascending=[False, True])
        .head(top_n)
        .reset_index(drop=True)
    )
    return dist


# 8. Ma trận kết quả giữa các đội (Pandas pivot_table) -----------------------
def results_matrix(matches: list) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Trả về (diff_matrix, text_matrix) dùng pd.pivot_table:
    - diff_matrix: hiệu số bàn thắng (đội nhà - đội khách)
    - text_matrix: chuỗi tỷ số hiển thị trong ô (ví dụ '2-1')
    """
    df_done = _finished_df(matches)
    if df_done.empty:
        return pd.DataFrame(), pd.DataFrame()
    df_done["score_str"] = df_done["home_score"].astype(str) + "-" + df_done["away_score"].astype(str)
    diff_matrix = pd.pivot_table(
        df_done, index="home_team", columns="away_team", values="goal_diff", aggfunc="mean"
    )
    text_matrix = pd.pivot_table(
        df_done, index="home_team", columns="away_team", values="score_str",
        aggfunc=lambda s: " / ".join(s.astype(str)),
    ).fillna("")
    return diff_matrix, text_matrix


# 9. Lịch sử trận đấu của 1 đội & So sánh 2 đội ------------------------------
def team_timeline_df(matches: list, team_name: str) -> pd.DataFrame:
    df_done = _finished_df(matches)
    if df_done.empty or not team_name:
        return pd.DataFrame()
    tdf = _team_perspective_df(df_done)
    sub = tdf.loc[tdf["team"] == team_name].sort_values(["match_date", "match_id"]).copy()
    if sub.empty:
        return sub
    sub["cum_points"] = sub["points"].cumsum()
    sub["venue"] = sub["is_home"].map({True: "Sân nhà", False: "Sân khách"})
    sub["score"] = sub["gf"].astype(str) + "-" + sub["ga"].astype(str)
    return sub.reset_index(drop=True)


def head_to_head_df(matches: list, team_a: str, team_b: str) -> pd.DataFrame:
    df_done = _finished_df(matches)
    if df_done.empty:
        return df_done
    mask = (
        ((df_done["home_team"] == team_a) & (df_done["away_team"] == team_b))
        | ((df_done["home_team"] == team_b) & (df_done["away_team"] == team_a))
    )
    return df_done.loc[mask].sort_values("match_date", ascending=False).reset_index(drop=True)


def _single_team_profile(tdf_team: pd.DataFrame, team_name: str) -> dict:
    if tdf_team.empty:
        return {
            "team": team_name, "played": 0, "won": 0, "draw": 0, "lost": 0,
            "points": 0, "ppg": 0.0, "win_pct": 0.0, "gf": 0, "ga": 0, "gd": 0,
            "avg_gf": 0.0, "avg_ga": 0.0, "clean_sheets": 0, "clean_sheet_pct": 0.0,
            "home_ppg": 0.0, "away_ppg": 0.0, "form": "",
        }
    played = int(len(tdf_team))
    won = int(tdf_team["won"].sum())
    draw = int(tdf_team["draw"].sum())
    lost = int(tdf_team["lost"].sum())
    pts = int(tdf_team["points"].sum())
    gf = int(tdf_team["gf"].sum())
    ga = int(tdf_team["ga"].sum())
    cs = int(tdf_team["clean_sheet"].sum())
    home_rows = tdf_team.loc[tdf_team["is_home"]]
    away_rows = tdf_team.loc[~tdf_team["is_home"]]
    form_str = "".join(tdf_team.sort_values(["match_date", "match_id"]).tail(5)["wdl"])
    return {
        "team": team_name,
        "played": played,
        "won": won,
        "draw": draw,
        "lost": lost,
        "points": pts,
        "ppg": round(pts / played, 2),
        "win_pct": round(100 * won / played, 1),
        "gf": gf,
        "ga": ga,
        "gd": gf - ga,
        "avg_gf": round(gf / played, 2),
        "avg_ga": round(ga / played, 2),
        "clean_sheets": cs,
        "clean_sheet_pct": round(100 * cs / played, 1),
        "home_ppg": round(float(home_rows["points"].mean()), 2) if not home_rows.empty else 0.0,
        "away_ppg": round(float(away_rows["points"].mean()), 2) if not away_rows.empty else 0.0,
        "form": form_str,
    }


def team_comparison(matches: list, team_a: str, team_b: str) -> dict:
    df_done = _finished_df(matches)
    tdf = _team_perspective_df(df_done)
    prof_a = _single_team_profile(tdf.loc[tdf["team"] == team_a], team_a)
    prof_b = _single_team_profile(tdf.loc[tdf["team"] == team_b], team_b)
    h2h = head_to_head_df(matches, team_a, team_b)

    a_wins = b_wins = draws = 0
    for _, row in h2h.iterrows():
        if row["home_score"] == row["away_score"]:
            draws += 1
        elif (row["home_team"] == team_a and row["home_score"] > row["away_score"]) or (
            row["away_team"] == team_a and row["away_score"] > row["home_score"]
        ):
            a_wins += 1
        else:
            b_wins += 1

    return {
        "team_a": prof_a,
        "team_b": prof_b,
        "h2h": {
            "total": int(len(h2h)),
            "a_wins": a_wins,
            "draws": draws,
            "b_wins": b_wins,
            "matches": h2h,
        },
    }


# 10. Thống kê & so sánh cầu thủ ---------------------------------------------
def player_comparison(player_a: dict, player_b: dict) -> dict:
    def _enrich(p: dict) -> dict:
        played = int(p.get("matches_played") or 0)
        goals = int(p.get("goals") or 0)
        assists = int(p.get("assists") or 0)
        contrib = goals + assists
        return {
            **p,
            "goals": goals,
            "assists": assists,
            "matches_played": played,
            "goal_contributions": contrib,
            "goals_per_match": round(goals / played, 2) if played else 0.0,
            "assists_per_match": round(assists / played, 2) if played else 0.0,
            "contributions_per_match": round(contrib / played, 2) if played else 0.0,
        }

    return {"player_a": _enrich(player_a), "player_b": _enrich(player_b)}
