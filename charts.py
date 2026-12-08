"""
charts.py - Trực quan hóa tương tác bằng Plotly cho Streamlit & xuất file HTML.

Các biểu đồ gồm:
1. Bảng xếp hạng (thanh ngang tương tác)
2. Diễn biến điểm số / thứ hạng qua các vòng đấu
3. Phong độ theo thời gian của một đội
4. Phân bố tỷ số phổ biến
5. Heatmap kết quả đối đầu giữa các đội
6. Ghi bàn trung bình sân nhà vs sân khách
7. Top ghi bàn & kiến tạo
8. Biểu đồ Radar & Cột nhóm so sánh 2 đội bóng
9. Biểu đồ so sánh 2 cầu thủ
"""
import os
from typing import Optional

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

import config
import stats

PALETTE = ["#1D4ED8", "#EA580C", "#059669", "#DC2626", "#7C3AED", "#D97706", "#0891B2", "#DB2777"]


def _style(fig: go.Figure, title: str, height: int = 420) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, font=dict(size=16)),
        template="plotly_white",
        height=height,
        margin=dict(l=20, r=20, t=55, b=30),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


def fig_standings_bar(standings_df: pd.DataFrame) -> go.Figure:
    if standings_df.empty:
        return _style(go.Figure(), "Bảng xếp hạng (chưa có dữ liệu)")
    df = standings_df.sort_values(["points", "gd"], ascending=[True, True])
    fig = px.bar(
        df,
        x="points",
        y="team",
        orientation="h",
        color="gd",
        color_continuous_scale="Tealgrn",
        text="points",
        hover_data=["pos", "played", "won", "draw", "lost", "gf", "ga", "gd"],
        labels={"points": "Điểm", "team": "Đội bóng", "gd": "Hiệu số"},
    )
    fig.update_traces(textposition="outside")
    return _style(fig, "Bảng xếp hạng theo điểm số", height=max(380, 28 * len(df)))


def fig_points_progression(prog_df: pd.DataFrame,
                           selected_teams: Optional[list[str]] = None,
                           metric: str = "cum_points") -> go.Figure:
    if prog_df.empty:
        return _style(go.Figure(), "Diễn biến theo vòng đấu (chưa có dữ liệu)")
    df = prog_df.copy()
    if selected_teams:
        df = df.loc[df["team"].isin(selected_teams)]
    y_label = "Điểm tích lũy" if metric == "cum_points" else "Thứ hạng"
    title = "Diễn biến điểm số qua các vòng đấu" if metric == "cum_points" else "Diễn biến thứ hạng qua các vòng đấu"
    fig = px.line(
        df,
        x="matchday",
        y=metric,
        color="team",
        markers=True,
        color_discrete_sequence=PALETTE,
        hover_data=["points", "cum_points", "cum_gd", "rank"],
        labels={"matchday": "Vòng đấu", metric: y_label, "team": "Đội bóng"},
    )
    fig.update_xaxes(dtick=1)
    if metric == "rank":
        fig.update_yaxes(autorange="reversed", dtick=1)
    return _style(fig, title, height=440)


def fig_form_timeline(timeline_df: pd.DataFrame, team_name: str) -> go.Figure:
    if timeline_df.empty:
        return _style(go.Figure(), f"Phong độ theo thời gian — {team_name}")
    df = timeline_df.copy()
    df["label"] = df.apply(
        lambda r: f"V{int(r['matchday']) if pd.notna(r['matchday']) else '?'} vs {r['opponent']} ({r['score']})",
        axis=1,
    )
    color_map = {"W": "#10B981", "D": "#F59E0B", "L": "#EF4444"}
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=df["label"],
        y=df["gf"],
        name="Bàn thắng",
        marker_color=[color_map.get(w, "#64748B") for w in df["wdl"]],
        text=df["wdl"],
        textposition="outside",
        hovertemplate="%{x}<br>Bàn thắng: %{y}<br>Kết quả: %{text}<extra></extra>",
    ))
    fig.add_trace(go.Scatter(
        x=df["label"],
        y=df["ga"],
        name="Bàn thua",
        mode="lines+markers",
        line=dict(color="#1E293B", width=2, dash="dot"),
        hovertemplate="%{x}<br>Bàn thua: %{y}<extra></extra>",
    ))
    fig.update_xaxes(tickangle=-35)
    fig.update_yaxes(title_text="Số bàn thắng / thua")
    return _style(fig, f"Phong độ & hiệu suất ghi bàn theo thời gian — {team_name}", height=430)


def fig_score_distribution(score_df: pd.DataFrame) -> go.Figure:
    if score_df.empty:
        return _style(go.Figure(), "Phân bố tỷ số (chưa có dữ liệu)")
    fig = px.bar(
        score_df,
        x="scoreline",
        y="count",
        text="count",
        color="count",
        color_continuous_scale="Blues",
        labels={"scoreline": "Tỷ số (Nhà - Khách)", "count": "Số trận"},
    )
    fig.update_traces(textposition="outside")
    fig.update_layout(coloraxis_showscale=False)
    return _style(fig, "Phân bố tỷ số phổ biến nhất", height=380)


def fig_results_heatmap(diff_matrix: pd.DataFrame, text_matrix: pd.DataFrame) -> go.Figure:
    if diff_matrix.empty:
        return _style(go.Figure(), "Heatmap kết quả đối đầu (chưa có dữ liệu)")
    text_vals = text_matrix.reindex(index=diff_matrix.index, columns=diff_matrix.columns).fillna("").values
    fig = go.Figure(data=go.Heatmap(
        z=diff_matrix.values,
        x=list(diff_matrix.columns),
        y=list(diff_matrix.index),
        text=text_vals,
        texttemplate="%{text}",
        colorscale="RdYlGn",
        zmid=0,
        hovertemplate="Đội nhà: %{y}<br>Đội khách: %{x}<br>Tỷ số: %{text}<br>Hiệu số: %{z}<extra></extra>",
        colorbar=dict(title="Hiệu số"),
    ))
    fig.update_xaxes(tickangle=-40, title="Đội khách")
    fig.update_yaxes(title="Đội nhà", autorange="reversed")
    return _style(fig, "Heatmap kết quả giữa các đội (Đội nhà vs Đội khách)",
                  height=max(460, 26 * len(diff_matrix)))


def fig_home_away_split(split_list: list[dict]) -> go.Figure:
    if not split_list:
        return _style(go.Figure(), "Ghi bàn sân nhà vs sân khách")
    df = pd.DataFrame(split_list)
    fig = go.Figure(data=[
        go.Bar(name="Sân nhà", x=df["team"], y=df["home_avg_goals"], marker_color="#2563EB"),
        go.Bar(name="Sân khách", x=df["team"], y=df["away_avg_goals"], marker_color="#F97316"),
    ])
    fig.update_layout(barmode="group")
    fig.update_xaxes(tickangle=-35)
    fig.update_yaxes(title_text="Bàn thắng TB / trận")
    return _style(fig, "Ghi bàn trung bình: Sân nhà vs Sân khách", height=420)


def fig_top_scorers(players_list: list[dict], top_n: int = 10) -> go.Figure:
    if not players_list:
        return _style(go.Figure(), "Top cầu thủ ghi bàn (chưa có dữ liệu)")
    df = pd.DataFrame(players_list)
    df = df.loc[(df["goals"] > 0) | (df["assists"] > 0)].sort_values(
        by=["goals", "assists", "name"], ascending=[False, False, True]
    ).head(top_n)
    if df.empty:
        return _style(go.Figure(), "Top cầu thủ ghi bàn (chưa có dữ liệu thống kê bàn thắng)")
    df = df.iloc[::-1]
    labels = df["name"] + " (" + df["team_name"].fillna("") + ")"
    fig = go.Figure(data=[
        go.Bar(name="Bàn thắng", y=labels, x=df["goals"], orientation="h",
               marker_color="#2563EB", text=df["goals"], textposition="inside"),
        go.Bar(name="Kiến tạo", y=labels, x=df["assists"], orientation="h",
               marker_color="#10B981", text=df["assists"], textposition="inside"),
    ])
    fig.update_layout(barmode="stack")
    fig.update_xaxes(title_text="Số bàn thắng & kiến tạo")
    return _style(fig, f"Top {len(df)} cầu thủ ghi bàn & kiến tạo", height=max(360, 34 * len(df)))


def fig_team_comparison_radar(prof_a: dict, prof_b: dict) -> go.Figure:
    categories = ["Tỷ lệ thắng (%)", "Bàn thắng/trận", "Phòng ngự chắc",
                  "Điểm TB sân nhà", "Điểm TB sân khách", "Giữ sạch lưới (%)"]

    def _norm_vals(p: dict) -> list[float]:
        # Quy đổi về thang 0-100 để hiển thị cân đối trên radar
        return [
            min(100.0, p["win_pct"]),
            min(100.0, p["avg_gf"] * 30.0),
            max(0.0, min(100.0, 100.0 - p["avg_ga"] * 28.0)),
            min(100.0, p["home_ppg"] / 3.0 * 100.0),
            min(100.0, p["away_ppg"] / 3.0 * 100.0),
            min(100.0, p["clean_sheet_pct"]),
        ]

    def _raw_vals(p: dict) -> list[str]:
        return [
            f"{p['win_pct']}%",
            f"{p['avg_gf']} bàn/trận",
            f"Thủng lưới {p['avg_ga']} bàn/trận",
            f"{p['home_ppg']} điểm/trận",
            f"{p['away_ppg']} điểm/trận",
            f"{p['clean_sheet_pct']}%",
        ]

    fig = go.Figure()
    for prof, color, fill in (
        (prof_a, "#2563EB", "rgba(37, 99, 235, 0.22)"),
        (prof_b, "#EA580C", "rgba(234, 88, 12, 0.22)"),
    ):
        vals = _norm_vals(prof)
        raw = _raw_vals(prof)
        fig.add_trace(go.Scatterpolar(
            r=vals + [vals[0]],
            theta=categories + [categories[0]],
            fill="toself",
            fillcolor=fill,
            line=dict(color=color, width=2),
            name=prof["team"],
            text=raw + [raw[0]],
            hovertemplate="%{theta}: <b>%{text}</b><extra>" + prof["team"] + "</extra>",
        ))

    fig.update_layout(polar=dict(radialaxis=dict(visible=True, range=[0, 100])))
    return _style(fig, f"Biểu đồ Radar: {prof_a['team']} vs {prof_b['team']}", height=440)


def fig_team_comparison_bar(prof_a: dict, prof_b: dict) -> go.Figure:
    metrics = ["Điểm/trận", "Bàn thắng/trận", "Bàn thua/trận", "Sân nhà PPG", "Sân khách PPG"]
    vals_a = [prof_a["ppg"], prof_a["avg_gf"], prof_a["avg_ga"], prof_a["home_ppg"], prof_a["away_ppg"]]
    vals_b = [prof_b["ppg"], prof_b["avg_gf"], prof_b["avg_ga"], prof_b["home_ppg"], prof_b["away_ppg"]]
    fig = go.Figure(data=[
        go.Bar(name=prof_a["team"], x=metrics, y=vals_a, marker_color="#2563EB", text=vals_a, textposition="outside"),
        go.Bar(name=prof_b["team"], x=metrics, y=vals_b, marker_color="#EA580C", text=vals_b, textposition="outside"),
    ])
    fig.update_layout(barmode="group")
    return _style(fig, "So sánh chỉ số trung bình mỗi trận", height=420)


def fig_player_comparison(player_a: dict, player_b: dict) -> go.Figure:
    metrics = ["Số trận", "Bàn thắng", "Kiến tạo", "Tổng đóng góp"]
    vals_a = [player_a["matches_played"], player_a["goals"], player_a["assists"], player_a["goal_contributions"]]
    vals_b = [player_b["matches_played"], player_b["goals"], player_b["assists"], player_b["goal_contributions"]]
    fig = go.Figure(data=[
        go.Bar(name=player_a["name"], x=metrics, y=vals_a, marker_color="#059669", text=vals_a, textposition="outside"),
        go.Bar(name=player_b["name"], x=metrics, y=vals_b, marker_color="#7C3AED", text=vals_b, textposition="outside"),
    ])
    fig.update_layout(barmode="group")
    return _style(fig, f"So sánh cầu thủ: {player_a['name']} vs {player_b['name']}", height=400)


def run(matches: list, code: str) -> None:
    """Xuất các biểu đồ Plotly tương tác ra file HTML khi chạy từ CLI."""
    os.makedirs(config.OUTPUT_DIR, exist_ok=True)
    p1 = os.path.join(config.OUTPUT_DIR, f"standings_{code}.html")
    p2 = os.path.join(config.OUTPUT_DIR, f"home_away_{code}.html")
    p3 = os.path.join(config.OUTPUT_DIR, f"progression_{code}.html")

    fig_standings_bar(stats.standings_df(matches)).write_html(p1)
    fig_home_away_split(stats.home_away_split(matches)).write_html(p2)
    fig_points_progression(stats.standings_progression_df(matches)).write_html(p3)
    print(f"[charts] Đã lưu biểu đồ Plotly tương tác:\n  - {p1}\n  - {p2}\n  - {p3}")
