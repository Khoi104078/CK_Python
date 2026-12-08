"""
app.py - Ứng dụng web tương tác Streamlit cho đề tài Phân tích Dữ liệu Thể thao (Football Tracker).

Chạy ứng dụng:
    streamlit run app.py
"""
import hashlib
import io
from datetime import date

import pandas as pd
import streamlit as st

import charts
import clean
import config
import database
import fetch_data
import sample_data
import search
import stats
import storage
from fetch_data import FetchError

st.set_page_config(
    page_title="Football Tracker — Phân Tích Dữ Liệu Thể Thao",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded",
)

POSITIONS = ["Goalkeeper", "Defence", "Midfielder", "Offence", "Khác"]
MATCH_STATUSES = ["FINISHED", "SCHEDULED", "TIMED", "IN_PLAY", "PAUSED", "POSTPONED", "CANCELLED"]


# ==================== KHỞI TẠO & ĐỒNG BỘ DỮ LIỆU ====================

def _load_demo_into_db() -> dict:
    raw_matches = sample_data.generate_sample_matches()
    raw_teams = sample_data.generate_sample_teams()
    raw_scorers = sample_data.generate_sample_scorers()

    fetch_data.save_raw(raw_matches, "DEMO", "matches")
    fetch_data.save_raw(raw_teams, "DEMO", "teams")
    fetch_data.save_raw(raw_scorers, "DEMO", "scorers")

    matches, match_rejects = clean.clean_matches(raw_matches, competition_code="DEMO")
    teams, _ = clean.clean_teams(raw_teams, competition_code="DEMO")
    players, _ = clean.clean_players(raw_teams, raw_scorers, competition_code="DEMO")

    storage.save_csv(matches, storage.processed_path("DEMO", "csv"))
    storage.save_json(matches, storage.processed_path("DEMO", "json"))
    storage.save_rejects(match_rejects, storage.processed_path("DEMO", "json", prefix="rejected"))

    counts = database.sync_competition_data(matches, teams=teams, players=players, competition_code="DEMO")
    return {"counts": counts, "rejects": match_rejects}


def _sync_from_local_raw_if_present(comp: str) -> bool:
    try:
        raw_matches = fetch_data.load_raw(comp, "matches")
    except FetchError:
        return False

    matches, match_rejects = clean.clean_matches(raw_matches, competition_code=comp)
    teams_from_matches = clean.clean_teams_from_matches(raw_matches, competition_code=comp)

    raw_teams = raw_scorers = None
    try:
        raw_teams = fetch_data.load_raw(comp, "teams")
        teams_full, _ = clean.clean_teams(raw_teams, competition_code=comp)
        teams = teams_full or teams_from_matches
    except FetchError:
        teams = teams_from_matches

    try:
        raw_scorers = fetch_data.load_raw(comp, "scorers")
    except FetchError:
        pass

    players, _ = clean.clean_players(raw_teams, raw_scorers, competition_code=comp)
    storage.save_csv(matches, storage.processed_path(comp, "csv"))
    storage.save_json(matches, storage.processed_path(comp, "json"))
    storage.save_rejects(match_rejects, storage.processed_path(comp, "json", prefix="rejected"))
    database.sync_competition_data(matches, teams=teams, players=players, competition_code=comp)
    return True


@st.cache_resource
def bootstrap_app() -> None:
    """Đảm bảo DB luôn có dữ liệu sẵn khi khởi động lần đầu (kể cả khi chưa có API key)."""
    database.init_db()
    existing = set(database.list_competitions_in_db())
    if "DEMO" not in existing:
        _load_demo_into_db()
    for comp in config.COMPETITIONS:
        if comp not in existing:
            _sync_from_local_raw_if_present(comp)


@st.cache_data(ttl=120, show_spinner=False)
def cached_fetch_from_api(comp: str, key_hash: str, _api_key: str) -> dict:
    """
    Cache kết quả gọi API trong 120 giây để tránh vượt giới hạn 10 request/phút của free tier.
    Tham số _api_key không bị hash vào cache key để đảm bảo bảo mật.
    """
    return fetch_data.fetch_all_and_save(comp, api_key=_api_key)


def sync_api_to_db(comp: str, api_key: str) -> dict:
    key_hash = hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:12]
    payload = cached_fetch_from_api(comp, key_hash, api_key)
    raw_matches = payload["matches"]
    raw_teams = payload.get("teams")
    raw_scorers = payload.get("scorers")

    matches, match_rejects = clean.clean_matches(raw_matches, competition_code=comp)
    teams_from_matches = clean.clean_teams_from_matches(raw_matches, competition_code=comp)
    teams = teams_from_matches
    if raw_teams:
        teams_full, _ = clean.clean_teams(raw_teams, competition_code=comp)
        if teams_full:
            teams = teams_full
    players, _ = clean.clean_players(raw_teams, raw_scorers, competition_code=comp)

    storage.save_csv(matches, storage.processed_path(comp, "csv"))
    storage.save_json(matches, storage.processed_path(comp, "json"))
    storage.save_rejects(match_rejects, storage.processed_path(comp, "json", prefix="rejected"))

    counts = database.sync_competition_data(matches, teams=teams, players=players, competition_code=comp)
    return {"counts": counts, "rejects": match_rejects}


def _df_to_csv_bytes(df: pd.DataFrame) -> bytes:
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


# ==================== SIDEBAR ====================

bootstrap_app()

COMP_OPTIONS = {**config.COMPETITIONS, "DEMO": "Dữ liệu giả lập (Demo)"}
available_in_db = database.list_competitions_in_db()
default_comp = "PL" if "PL" in available_in_db else "DEMO"
comp_keys = list(COMP_OPTIONS.keys())

with st.sidebar:
    st.title("⚽ Football Tracker")
    st.caption("Hệ thống Thu thập, Phân tích & Quản lý Dữ liệu Bóng đá")

    selected_comp = st.selectbox(
        "Giải đấu đang xem",
        options=comp_keys,
        index=comp_keys.index(default_comp) if default_comp in comp_keys else 0,
        format_func=lambda c: f"{c} — {COMP_OPTIONS[c]}",
    )

    page = st.radio(
        "Chức năng",
        [
            "📊 Dashboard Tổng Quan",
            "🏆 Bảng Xếp Hạng & Hiệu Suất",
            "🛠️ Quản Lý Dữ Liệu (CRUD)",
            "🔍 Tra Cứu & Lọc",
            "⚖️ So Sánh Đội & Cầu Thủ",
        ],
    )

    st.divider()
    st.subheader("🔄 Cập nhật dữ liệu")
    server_key = config.resolve_api_key()
    admin_pin = config.resolve_admin_pin()
    api_key_input = st.text_input(
        "API Key riêng (tùy chọn)",
        value="",
        type="password",
        placeholder="Nhập key của bạn (hoặc dùng key server)",
    )
    if server_key:
        st.caption("🔑 Server đã cấu hình sẵn API key (ẩn bảo mật).")
    pin_input = ""
    if admin_pin and not api_key_input.strip():
        pin_input = st.text_input(
            "Mã PIN quản trị",
            value="",
            type="password",
            placeholder="Nhập PIN để dùng key của server",
        )

    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        btn_api = st.button("🌐 Lấy API", width="stretch", disabled=(selected_comp == "DEMO"))
    with col_btn2:
        btn_demo = st.button("🧪 Nạp Demo", width="stretch")

    if btn_api:
        effective_key = api_key_input.strip() or server_key
        if not api_key_input.strip() and admin_pin and pin_input != admin_pin:
            st.error("Mã PIN quản trị không đúng. Vui lòng nhập PIN hoặc dùng API key riêng của bạn.")
        elif not effective_key:
            st.error("Chưa có API key. Vui lòng nhập API key của bạn hoặc cấu hình trong `.streamlit/secrets.toml`.")
        else:
            with st.spinner(f"Đang gọi API giải {selected_comp}..."):
                try:
                    res = sync_api_to_db(selected_comp, effective_key)
                    c = res["counts"]
                    st.success(f"Đã đồng bộ {selected_comp}: {c['teams']} đội, {c['players']} cầu thủ, {c['matches']} trận.")
                    st.session_state["last_rejects"] = res["rejects"]
                except FetchError as e:
                    st.error(f"Lỗi API: {e}")

    if btn_demo:
        with st.spinner("Đang nạp dữ liệu mẫu DEMO..."):
            res = _load_demo_into_db()
            c = res["counts"]
            st.success(f"Đã nạp DEMO: {c['teams']} đội, {c['players']} cầu thủ, {c['matches']} trận (loại {len(res['rejects'])} bản ghi lỗi).")
            st.session_state["last_rejects"] = res["rejects"]

# Tải dữ liệu hiện tại của giải đang chọn từ SQLite
matches = database.list_matches(competition_code=selected_comp)
teams = database.list_teams(competition_code=selected_comp)
players = database.list_players(competition_code=selected_comp)

with st.sidebar:
    st.caption(f"SQLite (`{selected_comp}`): **{len(teams)}** đội | **{len(players)}** cầu thủ | **{len(matches)}** trận")
    with st.expander("ℹ️ Nguồn dữ liệu & Làm sạch"):
        st.markdown(
            "- **API:** `api.football-data.org/v4` (`/matches`, `/teams`, `/scorers`)\n"
            "- **CSDL:** SQLite `data/football.db` (bảo toàn dữ liệu nhập tay)\n"
            "- **Cache:** 120s (`@st.cache_data`) tránh vượt giới hạn 10 req/phút."
        )
        rejects_preview = st.session_state.get("last_rejects")
        if rejects_preview is not None:
            st.write(f"Bản ghi lỗi bị loại lần gần nhất: **{len(rejects_preview)}**")
            if rejects_preview:
                st.json(rejects_preview[:10])


# ==================== TRANG 1: DASHBOARD TỔNG QUAN ====================

if page == "📊 Dashboard Tổng Quan":
    st.header(f"📊 Dashboard Tổng Quan — {COMP_OPTIONS[selected_comp]} ({selected_comp})")

    if not matches:
        st.info(f"Chưa có dữ liệu cho giải **{selected_comp}**. Nhấn **🌐 Lấy API** ở thanh bên trái để thu thập hoặc chọn **DEMO**.")
        st.stop()

    ha = stats.home_advantage(matches)
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Tổng số trận", len(matches), f"{ha['matches']} đã đá")
    k2.metric("Tổng bàn thắng", ha.get("total_goals", 0), f"{ha.get('avg_goals_per_match', 0)} bàn/trận")
    k3.metric("Thắng sân nhà", f"{ha.get('home_win_pct', 0)}%", f"Hòa {ha.get('draw_pct', 0)}% | Khách {ha.get('away_win_pct', 0)}%")
    k4.metric("Số đội bóng", len(teams))
    k5.metric("Số cầu thủ", len(players))

    if not players and selected_comp != "DEMO":
        st.info(
            f"Giải **{selected_comp}** mới có dữ liệu trận đấu & đội bóng từ file JSON cục bộ. "
            "Nhấn **🌐 Lấy API** (với API key) để tải thêm danh sách cầu thủ & vua phá lưới, "
            "hoặc chọn giải **DEMO** để xem đầy đủ dữ liệu cầu thủ."
        )

    c1, c2 = st.columns(2)
    with c1:
        st.plotly_chart(charts.fig_score_distribution(stats.scoreline_distribution_df(matches)), width="stretch")
    with c2:
        st.plotly_chart(charts.fig_home_away_split(stats.home_away_split(matches)), width="stretch")

    c3, c4 = st.columns(2)
    with c3:
        st_df = stats.standings_df(matches)
        top6 = st_df["team"].head(6).tolist() if not st_df.empty else []
        prog_df = stats.standings_progression_df(matches)
        st.plotly_chart(charts.fig_points_progression(prog_df, selected_teams=top6), width="stretch")
    with c4:
        st.plotly_chart(charts.fig_top_scorers(players, top_n=10), width="stretch")

    st.subheader("🔥 Trận đấu nổi bật")
    t1, t2 = st.columns(2)
    with t1:
        st.markdown("**Top 5 trận nhiều bàn thắng nhất**")
        top_g = stats.top_matches(matches, by="goals", n=5)
        st.dataframe(pd.DataFrame([
            {"Ngày": m.match_date.isoformat(), "Vòng": m.matchday, "Đội nhà": m.home_team,
             "Tỷ số": f"{m.home_score}-{m.away_score}", "Đội khách": m.away_team, "Tổng bàn": m.total_goals}
            for m in top_g
        ]), width="stretch", hide_index=True)
    with t2:
        st.markdown("**Top 5 trận thắng cách biệt lớn nhất**")
        top_m = stats.top_matches(matches, by="margin", n=5)
        st.dataframe(pd.DataFrame([
            {"Ngày": m.match_date.isoformat(), "Vòng": m.matchday, "Đội nhà": m.home_team,
             "Tỷ số": f"{m.home_score}-{m.away_score}", "Đội khách": m.away_team,
             "Cách biệt": abs(m.home_score - m.away_score)}
            for m in top_m
        ]), width="stretch", hide_index=True)


# ==================== TRANG 2: BẢNG XẾP HẠNG & HIỆU SUẤT ====================

elif page == "🏆 Bảng Xếp Hạng & Hiệu Suất":
    st.header(f"🏆 Bảng Xếp Hạng & Hiệu Suất — {COMP_OPTIONS[selected_comp]}")

    if not matches:
        st.info("Chưa có dữ liệu trận đấu cho giải này.")
        st.stop()

    matchdays = sorted({m.matchday for m in matches if m.is_finished and m.matchday is not None})
    if matchdays:
        min_md, max_md = min(matchdays), max(matchdays)
        if min_md < max_md:
            md_range = st.slider(
                "Lọc theo khoảng vòng đấu",
                min_value=int(min_md),
                max_value=int(max_md),
                value=(int(min_md), int(max_md)),
            )
        else:
            md_range = (int(min_md), int(max_md))
    else:
        md_range = (None, None)

    st_df = stats.standings_df(matches, min_matchday=md_range[0], max_matchday=md_range[1])

    col_tbl, col_bar = st.columns([1.25, 1])
    with col_tbl:
        st.subheader("Bảng xếp hạng")
        if not st_df.empty:
            crest_by_id = {t["team_id"]: t.get("crest", "") for t in teams}
            crest_by_name = {t["short_name"]: t.get("crest", "") for t in teams}
            disp_df = st_df.copy()
            logos = disp_df["team_id"].map(crest_by_id).fillna(disp_df["team"].map(crest_by_name)).fillna("")
            disp_df = disp_df.drop(columns=["team_id"], errors="ignore")
            disp_df.insert(1, "Logo", logos)
            disp_df = disp_df.rename(columns={
                "pos": "#", "team": "Đội bóng", "played": "Trận", "won": "T",
                "draw": "H", "lost": "B", "gf": "BT", "ga": "BB", "gd": "HS", "points": "Điểm",
            })
            has_logos = bool(disp_df["Logo"].str.len().sum() > 0)
            if not has_logos:
                disp_df = disp_df.drop(columns=["Logo"])
                st.dataframe(disp_df, width="stretch", hide_index=True)
            else:
                st.dataframe(
                    disp_df,
                    width="stretch",
                    hide_index=True,
                    column_config={"Logo": st.column_config.ImageColumn("Logo", width="small")},
                )
        else:
            st.warning("Không có trận đấu đã kết thúc trong khoảng vòng này.")

    with col_bar:
        st.subheader("Biểu đồ điểm số")
        st.plotly_chart(charts.fig_standings_bar(st_df), width="stretch")

    tab_prog, tab_form, tab_heat = st.tabs([
        "📈 Diễn biến qua các vòng",
        "⏱️ Phong độ theo thời gian",
        "🟩 Heatmap kết quả",
    ])

    with tab_prog:
        prog_df = stats.standings_progression_df(matches)
        all_teams = st_df["team"].tolist() if not st_df.empty else []
        p_col1, p_col2 = st.columns([2, 1])
        with p_col1:
            picked_teams = st.multiselect("Chọn các đội cần theo dõi", options=all_teams, default=all_teams[:6])
        with p_col2:
            metric_choice = st.radio("Chỉ số hiển thị", ["Điểm tích lũy", "Thứ hạng"], horizontal=True)
        metric_key = "cum_points" if metric_choice == "Điểm tích lũy" else "rank"
        st.plotly_chart(charts.fig_points_progression(prog_df, selected_teams=picked_teams, metric=metric_key), width="stretch")

    with tab_form:
        f_col1, f_col2 = st.columns([1, 1.4])
        with f_col1:
            st.markdown("**Phong độ 5 trận gần nhất (cũ → mới)**")
            form_list = stats.team_form(matches, n=5)
            if form_list:
                form_df = pd.DataFrame(form_list).rename(columns={
                    "team": "Đội", "form": "Phong độ", "points": "Điểm (5 trận)", "games": "Số trận",
                })
                st.dataframe(form_df, width="stretch", hide_index=True)
        with f_col2:
            team_opts = [r["team"] for r in form_list] if form_list else []
            if team_opts:
                chosen_team = st.selectbox("Xem chi tiết phong độ theo thời gian của đội", team_opts)
                tl_df = stats.team_timeline_df(matches, chosen_team)
                st.plotly_chart(charts.fig_form_timeline(tl_df, chosen_team), width="stretch")

    with tab_heat:
        diff_mat, text_mat = stats.results_matrix(matches)
        st.plotly_chart(charts.fig_results_heatmap(diff_mat, text_mat), width="stretch")


# ==================== TRANG 3: QUẢN LÝ DỮ LIỆU (CRUD) ====================

elif page == "🛠️ Quản Lý Dữ Liệu (CRUD)":
    st.header(f"🛠️ Quản Lý Cơ Sở Dữ Liệu SQLite — {selected_comp}")
    st.caption("Mọi thao tác Thêm / Xem / Sửa / Xóa đều lưu trực tiếp vào SQLite và được bảo toàn khi đồng bộ lại API.")

    tab_t, tab_p, tab_m = st.tabs(["🏟️ Đội bóng (teams)", "🏃 Cầu thủ (players)", "⚽ Trận đấu (matches)"])

    # --- TAB 1: TEAMS CRUD ---
    with tab_t:
        q_team = st.text_input("Tìm kiếm đội bóng (tên, mã TLA, sân vận động)", key="crud_q_team")
        teams_view = database.list_teams(competition_code=selected_comp, query=q_team)
        if teams_view:
            st.dataframe(
                pd.DataFrame(teams_view)[["team_id", "short_name", "name", "tla", "venue", "founded", "player_count", "source"]],
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("Chưa có đội bóng nào khớp điều kiện.")

        c_add, c_edit = st.columns(2)
        with c_add:
            with st.expander("➕ Thêm đội bóng mới", expanded=False):
                with st.form("form_add_team"):
                    t_name = st.text_input("Tên đầy đủ *", placeholder="VD: Hà Nội FC")
                    t_short = st.text_input("Tên ngắn", placeholder="VD: Hà Nội")
                    t_tla = st.text_input("Mã viết tắt (TLA)", max_chars=5, placeholder="VD: HAN")
                    t_venue = st.text_input("Sân vận động", placeholder="VD: Sân Hàng Đẫy")
                    t_founded = st.number_input("Năm thành lập", min_value=1800, max_value=2030, value=2006, step=1)
                    if st.form_submit_button("Lưu đội mới"):
                        try:
                            new_id = database.create_team(
                                name=t_name, short_name=t_short, tla=t_tla,
                                venue=t_venue, founded=int(t_founded), competition_code=selected_comp,
                            )
                            st.success(f"Đã thêm đội bóng mới (ID: {new_id}).")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Lỗi: {e}")

        with c_edit:
            with st.expander("✏️ Sửa / 🗑️ Xóa đội bóng", expanded=False):
                if teams_view:
                    team_map = {f"{t['short_name']} (ID: {t['team_id']})": t for t in teams_view}
                    sel_t_label = st.selectbox("Chọn đội bóng", list(team_map.keys()), key="sel_edit_team")
                    sel_t = team_map[sel_t_label]
                    with st.form("form_edit_team"):
                        e_name = st.text_input("Tên đầy đủ *", value=sel_t["name"])
                        e_short = st.text_input("Tên ngắn", value=sel_t["short_name"])
                        e_tla = st.text_input("Mã viết tắt", value=sel_t.get("tla") or "", max_chars=5)
                        e_venue = st.text_input("Sân vận động", value=sel_t.get("venue") or "")
                        e_founded_val = int(sel_t["founded"]) if sel_t.get("founded") else 2000
                        e_founded_val = max(1800, min(2030, e_founded_val))
                        e_founded = st.number_input("Năm thành lập", min_value=1800, max_value=2030,
                                                    value=e_founded_val, step=1)
                        if st.form_submit_button("💾 Cập nhật thông tin đội", width="stretch"):
                            try:
                                database.update_team(
                                    sel_t["team_id"], e_name, e_short, tla=e_tla,
                                    venue=e_venue, founded=int(e_founded), crest=sel_t.get("crest") or "",
                                )
                                st.success("Đã cập nhật thông tin đội bóng.")
                                st.rerun()
                            except Exception as e:
                                st.error(f"Lỗi: {e}")

                    st.divider()
                    confirm_del_t = st.checkbox(
                        f"⚠️ Tôi xác nhận muốn xóa đội '{sel_t['short_name']}'",
                        key=f"chk_del_t_{sel_t['team_id']}",
                    )
                    cascade_del_t = st.checkbox(
                        "Xóa kèm các trận đấu liên quan (tránh sót đội trong BXH)",
                        value=True,
                        key=f"chk_cas_t_{sel_t['team_id']}",
                    )
                    if st.button("🗑️ Xác nhận xóa đội", disabled=not confirm_del_t,
                                 key=f"btn_del_t_{sel_t['team_id']}", width="stretch"):
                        try:
                            database.delete_team(sel_t["team_id"], cascade_matches=cascade_del_t)
                            st.warning(f"Đã xóa đội {sel_t['short_name']}.")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Không thể xóa: {e}")

    # --- TAB 2: PLAYERS CRUD ---
    with tab_p:
        fp1, fp2, fp3 = st.columns([2, 1.2, 1.2])
        q_player = fp1.text_input("Tìm cầu thủ (tên, quốc tịch, đội)", key="crud_q_player")
        team_filter_opts = {"Tất cả": None, **{t["short_name"]: t["team_id"] for t in teams}}
        sel_filter_team = fp2.selectbox("Lọc theo đội", list(team_filter_opts.keys()), key="crud_f_team")
        sel_filter_pos = fp3.selectbox("Lọc theo vị trí", ["Tất cả"] + POSITIONS, key="crud_f_pos")

        players_view = database.list_players(
            competition_code=selected_comp,
            team_id=team_filter_opts[sel_filter_team],
            position=sel_filter_pos,
            query=q_player,
        )
        if players_view:
            st.dataframe(
                pd.DataFrame(players_view)[[
                    "player_id", "name", "team_name", "position", "nationality",
                    "shirt_number", "goals", "assists", "matches_played", "source",
                ]],
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("Chưa có cầu thủ nào khớp bộ lọc.")

        p_add, p_edit = st.columns(2)
        team_choices = {"(Chưa gán đội)": None, **{f"{t['short_name']} ({t['team_id']})": t["team_id"] for t in teams}}
        with p_add:
            with st.expander("➕ Thêm cầu thủ mới", expanded=False):
                with st.form("form_add_player"):
                    p_name = st.text_input("Họ và tên cầu thủ *", placeholder="VD: Nguyễn Xuân Son")
                    p_team_lbl = st.selectbox("Đội bóng", list(team_choices.keys()))
                    pc1, pc2 = st.columns(2)
                    p_pos = pc1.selectbox("Vị trí", POSITIONS)
                    p_nat = pc2.text_input("Quốc tịch", value="Vietnam")
                    pc3, pc4, pc5, pc6 = st.columns(4)
                    p_num = pc3.number_input("Số áo", min_value=1, max_value=99, value=10)
                    p_goals = pc4.number_input("Bàn thắng", min_value=0, value=0)
                    p_assists = pc5.number_input("Kiến tạo", min_value=0, value=0)
                    p_apps = pc6.number_input("Số trận", min_value=0, value=0)
                    if st.form_submit_button("Lưu cầu thủ mới"):
                        try:
                            new_pid = database.create_player(
                                name=p_name, team_id=team_choices[p_team_lbl], position=p_pos,
                                nationality=p_nat, shirt_number=int(p_num),
                                goals=int(p_goals), assists=int(p_assists), matches_played=int(p_apps),
                                competition_code=selected_comp,
                            )
                            st.success(f"Đã thêm cầu thủ mới (ID: {new_pid}).")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Lỗi: {e}")

        with p_edit:
            with st.expander("✏️ Sửa / 🗑️ Xóa cầu thủ", expanded=False):
                if players_view:
                    p_map = {f"{p['name']} — {p['team_name']} (ID: {p['player_id']})": p for p in players_view}
                    sel_p_lbl = st.selectbox("Chọn cầu thủ", list(p_map.keys()), key="sel_edit_player")
                    sel_p = p_map[sel_p_lbl]
                    rev_team = {v: k for k, v in team_choices.items()}
                    cur_team_lbl = rev_team.get(sel_p.get("team_id"), "(Chưa gán đội)")
                    pos_idx = POSITIONS.index(sel_p["position"]) if sel_p.get("position") in POSITIONS else len(POSITIONS) - 1
                    with st.form("form_edit_player"):
                        ep_name = st.text_input("Họ và tên *", value=sel_p["name"])
                        ep_team_lbl = st.selectbox("Đội bóng", list(team_choices.keys()),
                                                   index=list(team_choices.keys()).index(cur_team_lbl))
                        ec1, ec2 = st.columns(2)
                        ep_pos = ec1.selectbox("Vị trí", POSITIONS, index=pos_idx)
                        ep_nat = ec2.text_input("Quốc tịch", value=sel_p.get("nationality") or "")
                        ec3, ec4, ec5, ec6 = st.columns(4)
                        ep_num_val = int(sel_p["shirt_number"]) if sel_p.get("shirt_number") is not None else 10
                        ep_num_val = max(0, min(99, ep_num_val))
                        ep_num = ec3.number_input("Số áo", min_value=0, max_value=99, value=ep_num_val)
                        ep_goals = ec4.number_input("Bàn thắng", min_value=0, value=int(sel_p.get("goals") or 0))
                        ep_assists = ec5.number_input("Kiến tạo", min_value=0, value=int(sel_p.get("assists") or 0))
                        ep_apps = ec6.number_input("Số trận", min_value=0, value=int(sel_p.get("matches_played") or 0))
                        if st.form_submit_button("💾 Cập nhật cầu thủ", width="stretch"):
                            try:
                                database.update_player(
                                    sel_p["player_id"], ep_name, team_id=team_choices[ep_team_lbl],
                                    position=ep_pos, nationality=ep_nat,
                                    date_of_birth=sel_p.get("date_of_birth") or "",
                                    shirt_number=int(ep_num), goals=int(ep_goals),
                                    assists=int(ep_assists), matches_played=int(ep_apps),
                                )
                                st.success("Đã cập nhật cầu thủ.")
                                st.rerun()
                            except Exception as e:
                                st.error(f"Lỗi: {e}")

                    st.divider()
                    confirm_del_p = st.checkbox(
                        f"⚠️ Tôi xác nhận muốn xóa cầu thủ '{sel_p['name']}'",
                        key=f"chk_del_p_{sel_p['player_id']}",
                    )
                    if st.button("🗑️ Xác nhận xóa cầu thủ", disabled=not confirm_del_p,
                                 key=f"btn_del_p_{sel_p['player_id']}", width="stretch"):
                        database.delete_player(sel_p["player_id"])
                        st.warning(f"Đã xóa cầu thủ {sel_p['name']}.")
                        st.rerun()

    # --- TAB 3: MATCHES CRUD ---
    with tab_m:
        fm1, fm2 = st.columns([2, 1])
        q_match = fm1.text_input("Tìm trận đấu theo tên đội", key="crud_q_match")
        f_status = fm2.selectbox("Trạng thái", ["Tất cả"] + MATCH_STATUSES, key="crud_f_status")

        matches_view = database.list_match_dicts(competition_code=selected_comp, status=f_status, query=q_match)
        if matches_view:
            st.dataframe(
                pd.DataFrame(matches_view)[[
                    "match_id", "matchday", "match_date", "home_team", "away_team",
                    "home_score", "away_score", "status", "source",
                ]],
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("Chưa có trận đấu nào khớp điều kiện.")

        m_add, m_edit = st.columns(2)
        team_name_id = {t["short_name"]: t["team_id"] for t in teams}
        team_names_list = list(team_name_id.keys())

        with m_add:
            with st.expander("➕ Thêm trận đấu mới", expanded=False):
                if len(team_names_list) < 2:
                    st.info("Cần ít nhất 2 đội bóng trong bảng Đội bóng trước khi thêm trận đấu.")
                else:
                    with st.form("form_add_match"):
                        mc1, mc2 = st.columns(2)
                        m_home = mc1.selectbox("Đội nhà *", team_names_list, index=0)
                        m_away = mc2.selectbox("Đội khách *", team_names_list, index=1)
                        mc3, mc4, mc5 = st.columns(3)
                        m_date = mc3.date_input("Ngày thi đấu", value=date.today())
                        m_md = mc4.number_input("Vòng đấu", min_value=1, max_value=60, value=1)
                        m_status = mc5.selectbox("Trạng thái", MATCH_STATUSES, index=0)
                        mc6, mc7 = st.columns(2)
                        m_hs = mc6.number_input("Bàn thắng đội nhà", min_value=0, value=0)
                        m_as = mc7.number_input("Bàn thắng đội khách", min_value=0, value=0)
                        if st.form_submit_button("Lưu trận đấu mới", width="stretch"):
                            try:
                                new_mid = database.create_match(
                                    match_date_val=m_date,
                                    home_team=m_home,
                                    away_team=m_away,
                                    status=m_status,
                                    matchday=int(m_md),
                                    home_score=int(m_hs) if m_status == "FINISHED" else None,
                                    away_score=int(m_as) if m_status == "FINISHED" else None,
                                    home_team_id=team_name_id.get(m_home),
                                    away_team_id=team_name_id.get(m_away),
                                    competition_code=selected_comp,
                                )
                                st.success(f"Đã thêm trận đấu mới (ID: {new_mid}).")
                                st.rerun()
                            except Exception as e:
                                st.error(f"Lỗi: {e}")

        with m_edit:
            with st.expander("✏️ Sửa / 🗑️ Xóa trận đấu", expanded=False):
                if matches_view:
                    m_map = {
                        f"[{m['match_date']}] {m['home_team']} vs {m['away_team']} (ID: {m['match_id']})": m
                        for m in matches_view
                    }
                    sel_m_lbl = st.selectbox("Chọn trận đấu", list(m_map.keys()), key="sel_edit_match")
                    sel_m = m_map[sel_m_lbl]
                    edit_opts = list(team_names_list)
                    for fallback_name in (sel_m["home_team"], sel_m["away_team"]):
                        if fallback_name and fallback_name not in edit_opts:
                            edit_opts.append(fallback_name)
                    with st.form("form_edit_match"):
                        em1, em2 = st.columns(2)
                        em_home = em1.selectbox("Đội nhà *", edit_opts,
                                                index=edit_opts.index(sel_m["home_team"]))
                        em_away = em2.selectbox("Đội khách *", edit_opts,
                                                index=edit_opts.index(sel_m["away_team"]))
                        em3, em4, em5 = st.columns(3)
                        em_date = em3.date_input("Ngày thi đấu", value=pd.to_datetime(sel_m["match_date"]).date())
                        em_md_val = int(sel_m["matchday"]) if sel_m.get("matchday") is not None else 1
                        em_md_val = max(0, min(60, em_md_val))
                        em_md = em4.number_input("Vòng đấu", min_value=0, max_value=60, value=em_md_val)
                        st_idx = MATCH_STATUSES.index(sel_m["status"]) if sel_m["status"] in MATCH_STATUSES else 0
                        em_status = em5.selectbox("Trạng thái", MATCH_STATUSES, index=st_idx)
                        em6, em7 = st.columns(2)
                        em_hs = em6.number_input("Bàn thắng đội nhà", min_value=0,
                                                 value=int(sel_m["home_score"]) if sel_m["home_score"] is not None else 0)
                        em_as = em7.number_input("Bàn thắng đội khách", min_value=0,
                                                 value=int(sel_m["away_score"]) if sel_m["away_score"] is not None else 0)
                        if st.form_submit_button("💾 Cập nhật trận đấu", width="stretch"):
                            try:
                                new_hid = team_name_id[em_home] if em_home in team_name_id else (
                                    sel_m.get("home_team_id") if em_home == sel_m["home_team"] else None
                                )
                                new_aid = team_name_id[em_away] if em_away in team_name_id else (
                                    sel_m.get("away_team_id") if em_away == sel_m["away_team"] else None
                                )
                                database.update_match(
                                    sel_m["match_id"], em_date, em_home, em_away, em_status,
                                    matchday=int(em_md),
                                    home_score=int(em_hs) if em_status == "FINISHED" else None,
                                    away_score=int(em_as) if em_status == "FINISHED" else None,
                                    home_team_id=new_hid,
                                    away_team_id=new_aid,
                                )
                                st.success("Đã cập nhật trận đấu.")
                                st.rerun()
                            except Exception as e:
                                st.error(f"Lỗi: {e}")

                    st.divider()
                    confirm_del_m = st.checkbox(
                        f"⚠️ Tôi xác nhận muốn xóa trận ID {sel_m['match_id']} ({sel_m['home_team']} vs {sel_m['away_team']})",
                        key=f"chk_del_m_{sel_m['match_id']}",
                    )
                    if st.button("🗑️ Xác nhận xóa trận đấu", disabled=not confirm_del_m,
                                 key=f"btn_del_m_{sel_m['match_id']}", width="stretch"):
                        database.delete_match(sel_m["match_id"])
                        st.warning(f"Đã xóa trận đấu ID {sel_m['match_id']}.")
                        st.rerun()


# ==================== TRANG 4: TRA CỨU & LỌC ====================

elif page == "🔍 Tra Cứu & Lọc":
    st.header(f"🔍 Dashboard Tra Cứu & Lọc — {COMP_OPTIONS[selected_comp]}")

    s_tab_m, s_tab_p = st.tabs(["⚽ Tra cứu Trận đấu", "🏃 Tra cứu Cầu thủ & Đội bóng"])

    with s_tab_m:
        if not matches:
            st.info("Chưa có dữ liệu trận đấu.")
        else:
            c1, c2, c3, c4 = st.columns(4)
            q_team = c1.text_input("Tên đội (khớp một phần)", placeholder="VD: Arsenal, Sao...")
            q_status = c2.selectbox("Trạng thái", ["Tất cả"] + sorted({m.status for m in matches}))
            all_mds = sorted({m.matchday for m in matches if m.matchday is not None})
            q_md = c3.selectbox("Vòng đấu", ["Tất cả"] + all_mds)
            q_min_goals = c4.number_input("Số bàn tối thiểu", min_value=0, value=0, step=1)

            c5, c6, c7, c8 = st.columns(4)
            dates = [m.match_date for m in matches]
            d_min, d_max = min(dates), max(dates)
            q_from = c5.date_input("Từ ngày", value=d_min)
            q_to = c6.date_input("Đến ngày", value=d_max)
            sort_by = c7.selectbox("Sắp xếp theo", sorted(search.SORT_KEYS.keys()), index=0)
            sort_desc = c8.checkbox("Giảm dần", value=True)

            filtered = search.filter_matches(
                matches,
                team=q_team or None,
                status=None if q_status == "Tất cả" else q_status,
                date_from=q_from,
                date_to=q_to,
                matchday=None if q_md == "Tất cả" else int(q_md),
                min_goals=int(q_min_goals) if q_min_goals > 0 else None,
            )
            filtered = search.sort_matches(filtered, by=sort_by, descending=sort_desc)

            st.write(f"Tìm thấy **{len(filtered)} / {len(matches)}** trận đấu:")
            res_df = pd.DataFrame([
                {
                    "ID": m.match_id,
                    "Ngày": m.match_date.isoformat(),
                    "Vòng": m.matchday,
                    "Đội nhà": m.home_team,
                    "Tỷ số": f"{m.home_score}-{m.away_score}" if m.is_finished else "-",
                    "Đội khách": m.away_team,
                    "Trạng thái": m.status,
                    "Tổng bàn": m.total_goals if m.is_finished else None,
                }
                for m in filtered
            ])
            st.dataframe(res_df, width="stretch", hide_index=True)
            if not res_df.empty:
                st.download_button(
                    "📥 Tải kết quả (CSV)",
                    data=_df_to_csv_bytes(res_df),
                    file_name=f"search_matches_{selected_comp}.csv",
                    mime="text/csv",
                )

    with s_tab_p:
        sp1, sp2, sp3 = st.columns([2, 1, 1])
        pq = sp1.text_input("Từ khóa cầu thủ / quốc tịch / đội", placeholder="VD: Nguyễn, England...")
        p_pos = sp2.selectbox("Vị trí", ["Tất cả"] + POSITIONS, key="search_pos")
        min_g = sp3.number_input("Số bàn tối thiểu", min_value=0, value=0, key="search_min_g")

        p_found = database.list_players(competition_code=selected_comp, position=p_pos, query=pq)
        p_found = [p for p in p_found if (p.get("goals") or 0) >= min_g]
        st.write(f"Tìm thấy **{len(p_found)}** cầu thủ:")
        if p_found:
            pdf = pd.DataFrame(p_found)[[
                "name", "team_name", "position", "nationality", "shirt_number",
                "matches_played", "goals", "assists",
            ]].rename(columns={
                "name": "Cầu thủ", "team_name": "Đội bóng", "position": "Vị trí",
                "nationality": "Quốc tịch", "shirt_number": "Số áo",
                "matches_played": "Số trận", "goals": "Bàn thắng", "assists": "Kiến tạo",
            })
            st.dataframe(pdf, width="stretch", hide_index=True)
            st.download_button(
                "📥 Tải danh sách cầu thủ (CSV)",
                data=_df_to_csv_bytes(pdf),
                file_name=f"search_players_{selected_comp}.csv",
                mime="text/csv",
            )


# ==================== TRANG 5: SO SÁNH ĐỘI & CẦU THỦ ====================

elif page == "⚖️ So Sánh Đội & Cầu Thủ":
    st.header(f"⚖️ So Sánh Hiệu Suất — {COMP_OPTIONS[selected_comp]}")

    cmp_t, cmp_p = st.tabs(["🏟️ So sánh 2 Đội bóng", "🏃 So sánh 2 Cầu thủ"])

    with cmp_t:
        st_df = stats.standings_df(matches)
        team_names = st_df["team"].tolist() if not st_df.empty else [t["short_name"] for t in teams]
        if len(team_names) < 2:
            st.warning("Cần ít nhất 2 đội bóng có trận đã kết thúc để so sánh.")
        else:
            sc1, sc2 = st.columns(2)
            team_a = sc1.selectbox("Chọn Đội A", team_names, index=0)
            team_b = sc2.selectbox("Chọn Đội B", team_names, index=1 if len(team_names) > 1 else 0)

            if team_a == team_b:
                st.warning("Vui lòng chọn 2 đội bóng khác nhau để so sánh.")
            else:
                comp_res = stats.team_comparison(matches, team_a, team_b)
                pa, pb, h2h = comp_res["team_a"], comp_res["team_b"], comp_res["h2h"]

                st.subheader("🤝 Thành tích đối đầu trực tiếp (Head-to-Head)")
                h1, h2, h3, h4 = st.columns(4)
                h1.metric("Số trận gặp nhau", h2h["total"])
                h2.metric(f"{team_a} thắng", h2h["a_wins"])
                h3.metric("Hòa", h2h["draws"])
                h4.metric(f"{team_b} thắng", h2h["b_wins"])

                if not h2h["matches"].empty:
                    h2h_disp = pd.DataFrame([
                        {
                            "Ngày": str(r["match_date"])[:10],
                            "Vòng": int(r["matchday"]) if pd.notna(r["matchday"]) else "",
                            "Đội nhà": r["home_team"],
                            "Tỷ số": f"{int(r['home_score'])}-{int(r['away_score'])}",
                            "Đội khách": r["away_team"],
                        }
                        for _, r in h2h["matches"].iterrows()
                    ])
                    st.dataframe(h2h_disp, width="stretch", hide_index=True)

                st.subheader("📊 Bảng & Biểu đồ so sánh toàn diện")
                cmp_table = pd.DataFrame([
                    {"Chỉ số": "Số trận đã đá", team_a: str(pa["played"]), team_b: str(pb["played"])},
                    {"Chỉ số": "Thắng / Hòa / Thua", team_a: f"{pa['won']}/{pa['draw']}/{pa['lost']}", team_b: f"{pb['won']}/{pb['draw']}/{pb['lost']}"},
                    {"Chỉ số": "Tổng điểm (Điểm/trận)", team_a: f"{pa['points']} ({pa['ppg']})", team_b: f"{pb['points']} ({pb['ppg']})"},
                    {"Chỉ số": "Tỷ lệ thắng (%)", team_a: f"{pa['win_pct']}%", team_b: f"{pb['win_pct']}%"},
                    {"Chỉ số": "Bàn thắng / Bàn thua (HS)", team_a: f"{pa['gf']}/{pa['ga']} ({pa['gd']})", team_b: f"{pb['gf']}/{pb['ga']} ({pb['gd']})"},
                    {"Chỉ số": "TB ghi bàn / trận", team_a: str(pa["avg_gf"]), team_b: str(pb["avg_gf"])},
                    {"Chỉ số": "TB thủng lưới / trận", team_a: str(pa["avg_ga"]), team_b: str(pb["avg_ga"])},
                    {"Chỉ số": "Giữ sạch lưới (%)", team_a: f"{pa['clean_sheets']} ({pa['clean_sheet_pct']}%)", team_b: f"{pb['clean_sheets']} ({pb['clean_sheet_pct']}%)"},
                    {"Chỉ số": "Điểm TB sân nhà / sân khách", team_a: f"{pa['home_ppg']} / {pa['away_ppg']}", team_b: f"{pb['home_ppg']} / {pb['away_ppg']}"},
                    {"Chỉ số": "Phong độ 5 trận gần nhất", team_a: pa["form"] or "-", team_b: pb["form"] or "-"},
                ])
                st.dataframe(cmp_table, width="stretch", hide_index=True)

                ch1, ch2 = st.columns(2)
                with ch1:
                    st.plotly_chart(charts.fig_team_comparison_radar(pa, pb), width="stretch")
                with ch2:
                    st.plotly_chart(charts.fig_team_comparison_bar(pa, pb), width="stretch")

    with cmp_p:
        if len(players) < 2:
            st.info(
                f"Cần ít nhất 2 cầu thủ trong CSDL của giải **{selected_comp}** để so sánh. "
                "Bạn có thể cập nhật từ API, thêm cầu thủ ở trang Quản Lý, hoặc chọn giải **DEMO**."
            )
        else:
            p_opts = {f"{p['name']} ({p['team_name']} — {p['goals']}G/{p['assists']}A)": p for p in players}
            p_labels = list(p_opts.keys())
            pc1, pc2 = st.columns(2)
            lbl_a = pc1.selectbox("Chọn Cầu thủ A", p_labels, index=0)
            lbl_b = pc2.selectbox("Chọn Cầu thủ B", p_labels, index=1)

            if lbl_a == lbl_b:
                st.warning("Vui lòng chọn 2 cầu thủ khác nhau để so sánh.")
            else:
                res_p = stats.player_comparison(p_opts[lbl_a], p_opts[lbl_b])
                ea, eb = res_p["player_a"], res_p["player_b"]
                col_a = f"{ea['name']} ({ea['team_name']})" if ea["name"] == eb["name"] else ea["name"]
                col_b = f"{eb['name']} ({eb['team_name']})" if ea["name"] == eb["name"] else eb["name"]
                ptbl = pd.DataFrame([
                    {"Thuộc tính": "Đội bóng", col_a: str(ea["team_name"]), col_b: str(eb["team_name"])},
                    {"Thuộc tính": "Vị trí", col_a: str(ea.get("position") or "-"), col_b: str(eb.get("position") or "-")},
                    {"Thuộc tính": "Quốc tịch", col_a: str(ea.get("nationality") or "-"), col_b: str(eb.get("nationality") or "-")},
                    {"Thuộc tính": "Số trận thi đấu", col_a: str(ea["matches_played"]), col_b: str(eb["matches_played"])},
                    {"Thuộc tính": "Bàn thắng", col_a: str(ea["goals"]), col_b: str(eb["goals"])},
                    {"Thuộc tính": "Kiến tạo", col_a: str(ea["assists"]), col_b: str(eb["assists"])},
                    {"Thuộc tính": "Tổng đóng góp (G+A)", col_a: str(ea["goal_contributions"]), col_b: str(eb["goal_contributions"])},
                    {"Thuộc tính": "Hiệu suất bàn thắng / trận", col_a: str(ea["goals_per_match"]), col_b: str(eb["goals_per_match"])},
                    {"Thuộc tính": "Đóng góp bàn thắng / trận", col_a: str(ea["contributions_per_match"]), col_b: str(eb["contributions_per_match"])},
                ])
                pcol1, pcol2 = st.columns([1, 1.2])
                with pcol1:
                    st.dataframe(ptbl, width="stretch", hide_index=True)
                with pcol2:
                    st.plotly_chart(charts.fig_player_comparison(ea, eb), width="stretch")
