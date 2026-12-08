"""
test_pipeline.py - Kiểm thử tự động toàn bộ hệ thống. Chạy: python -m unittest -v

Bao gồm kiểm thử:
- Làm sạch dữ liệu trận đấu, đội bóng, cầu thủ (clean.py)
- Lưu/đọc CSV, JSON và xử lý file lỗi (storage.py)
- Tìm kiếm, lọc, sắp xếp (search.py)
- Phân tích Pandas & đối chiếu chéo Python thuần vs SQL (stats.py, bonus_sql.py)
- Cơ sở dữ liệu SQLite: schema, khóa ngoại, CRUD 3 bảng, bảo toàn dữ liệu manual khi sync API (database.py)
- Sinh biểu đồ Plotly tương tác (charts.py)
- Thu thập API & xử lý lỗi mạng/HTTP/JSON (fetch_data.py - mock không cần mạng)
"""
import os
import tempfile
import unittest
from datetime import date
from unittest import mock

import plotly.graph_objects as go
import requests

import bonus_sql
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
from storage import StorageError


def demo_matches():
    matches, rejects = clean.clean_matches(sample_data.generate_sample_matches())
    return matches, rejects


class TestClean(unittest.TestCase):
    def test_counts_and_reasons(self):
        matches, rejects = demo_matches()
        self.assertEqual(len(matches), 56)        # 56 trận gốc (kể cả 2 trận "bẩn nhưng cứu được")
        self.assertEqual(len(rejects), 9)         # 9 bản ghi lỗi cài sẵn
        reasons = " | ".join(r["reason"] for r in rejects)
        for expected in ["trùng id", "thiếu tỷ số", "thiếu tên đội nhà", "ngày sai định dạng",
                         "không phải số", "tỷ số âm", "trạng thái lạ", "thiếu hoặc sai 'id'",
                         "đội nhà trùng đội khách"]:
            self.assertIn(expected, reasons)

    def test_normalization(self):
        raw = sample_data.generate_sample_matches()
        matches, _ = clean.clean_matches(raw)
        by_id = {m.match_id: m for m in matches}
        dirty = raw["matches"][1]                                    # id 1001: tên thừa khoảng trắng, tỷ số là chuỗi
        self.assertEqual(by_id[1001].home_team, dirty["homeTeam"]["name"])      # gộp khoảng trắng
        self.assertIsInstance(by_id[1001].home_score, int)                       # "2" -> 2
        self.assertIsInstance(by_id[1001].away_score, int)
        self.assertEqual(by_id[1002].status, "FINISHED")                         # "finished " -> "FINISHED"
        self.assertIsNotNone(by_id[1001].home_team_id)
        self.assertIsNotNone(by_id[1001].away_team_id)

    def test_unfinished_have_no_score(self):
        matches, _ = demo_matches()
        scheduled = [m for m in matches if m.status == "SCHEDULED"]
        self.assertTrue(scheduled)
        self.assertTrue(all(m.home_score is None and m.total_goals is None for m in scheduled))

    def test_bad_top_level(self):
        with self.assertRaises(ValueError):
            clean.clean_matches({"oops": 1})
        with self.assertRaises(ValueError):
            clean.clean_matches([1, 2, 3])

    def test_clean_teams_and_players(self):
        raw_teams = sample_data.generate_sample_teams()
        raw_scorers = sample_data.generate_sample_scorers()
        teams, t_rej = clean.clean_teams(raw_teams, competition_code="DEMO")
        players, p_rej = clean.clean_players(raw_teams, raw_scorers, competition_code="DEMO")
        self.assertEqual(len(teams), 8)
        self.assertEqual(t_rej, [])
        self.assertEqual(len(players), 24)
        self.assertEqual(p_rej, [])
        self.assertTrue(any(p.goals > 0 for p in players))


class TestStorage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.matches, _ = demo_matches()

    def tearDown(self):
        self.tmp.cleanup()

    def test_csv_roundtrip(self):
        path = storage.save_csv(self.matches, os.path.join(self.tmp.name, "m.csv"))
        loaded = storage.load_csv(path)
        self.assertEqual([m.to_dict() for m in loaded], [m.to_dict() for m in self.matches])

    def test_json_roundtrip(self):
        path = storage.save_json(self.matches, os.path.join(self.tmp.name, "m.json"))
        loaded = storage.load_json(path)
        self.assertEqual([m.to_dict() for m in loaded], [m.to_dict() for m in self.matches])

    def test_missing_and_broken_files(self):
        with self.assertRaises(StorageError):
            storage.load_csv(os.path.join(self.tmp.name, "khong_ton_tai.csv"))
        bad_json = os.path.join(self.tmp.name, "bad.json")
        with open(bad_json, "w", encoding="utf-8") as f:
            f.write("{không phải json")
        with self.assertRaises(StorageError):
            storage.load_json(bad_json)

    def test_missing_columns(self):
        path = os.path.join(self.tmp.name, "thieu_cot.csv")
        with open(path, "w", encoding="utf-8") as f:
            f.write("a,b\n1,2\n")
        with self.assertRaises(StorageError):
            storage.load_csv(path)

    def test_bad_rows_are_skipped(self):
        path = storage.save_csv(self.matches[:3], os.path.join(self.tmp.name, "m.csv"))
        with open(path, "a", encoding="utf-8") as f:
            f.write("xyz,1,ngay-sai,A,B,FINISHED,1,0,H,1\n")
        loaded = storage.load_csv(path)
        self.assertEqual(len(loaded), 3)


class TestSearchSort(unittest.TestCase):
    def setUp(self):
        self.matches, _ = demo_matches()

    def test_filter_team_case_insensitive(self):
        found = search.filter_matches(self.matches, team="  SAO vàng ")
        self.assertTrue(found)
        self.assertTrue(all("sao vàng" in (m.home_team + m.away_team).lower() for m in found))

    def test_filter_combined(self):
        found = search.filter_matches(self.matches, status="finished", min_goals=4, matchday=None)
        self.assertTrue(all(m.is_finished and m.total_goals >= 4 for m in found))
        none = search.filter_matches(self.matches, team="không có đội này")
        self.assertEqual(none, [])

    def test_sort(self):
        by_goals = search.sort_matches(search.filter_matches(self.matches, status="FINISHED"), "goals", True)
        goals = [m.total_goals for m in by_goals]
        self.assertEqual(goals, sorted(goals, reverse=True))
        by_date = search.sort_matches(self.matches, "date")
        self.assertEqual([m.match_date for m in by_date], sorted(m.match_date for m in by_date))
        with self.assertRaises(ValueError):
            search.sort_matches(self.matches, "khong_co")


class TestStats(unittest.TestCase):
    def setUp(self):
        self.matches, _ = demo_matches()

    def test_standings_consistency(self):
        finished = [m for m in self.matches if m.is_finished]
        table = stats.standings(self.matches)
        self.assertEqual(sum(r["played"] for r in table), 2 * len(finished))
        self.assertEqual(sum(r["gf"] for r in table), sum(r["ga"] for r in table))
        for r in table:
            self.assertEqual(r["played"], r["won"] + r["draw"] + r["lost"])
            self.assertEqual(r["points"], 3 * r["won"] + r["draw"])

    def test_home_advantage_sums_to_100(self):
        ha = stats.home_advantage(self.matches)
        self.assertAlmostEqual(ha["home_win_pct"] + ha["draw_pct"] + ha["away_win_pct"], 100, delta=0.2)

    def test_empty_input(self):
        self.assertEqual(stats.standings([]), [])
        self.assertEqual(stats.home_advantage([])["matches"], 0)

    def test_python_standings_match_sql_standings(self):
        """Ba cách tính độc lập (Pandas vs Python thuần vs SQL) phải ra cùng kết quả."""
        with tempfile.TemporaryDirectory() as tmp:
            conn = bonus_sql.build_database(self.matches, os.path.join(tmp, "t.db"))
            sql_rows = conn.execute(bonus_sql.STANDINGS_SQL).fetchall()
            conn.close()
        pd_rows = stats.standings(self.matches)
        py_rows = stats.pure_python_standings(self.matches)
        self.assertEqual([(r["team"], r["points"], r["gd"]) for r in pd_rows],
                         [(r["team"], r["points"], r["gd"]) for r in sql_rows])
        self.assertEqual([(r["team"], r["points"], r["gd"]) for r in pd_rows],
                         [(r["team"], r["points"], r["gd"]) for r in py_rows])

    def test_analytics_and_comparison(self):
        st_sub = stats.standings_df(self.matches, min_matchday=1, max_matchday=3)
        self.assertTrue((st_sub["played"] <= 3).all())

        prog = stats.standings_progression_df(self.matches)
        self.assertFalse(prog.empty)
        self.assertIn("rank", prog.columns)

        diff_mat, text_mat = stats.results_matrix(self.matches)
        self.assertFalse(diff_mat.empty)
        self.assertFalse(text_mat.empty)

        comp = stats.team_comparison(self.matches, sample_data.TEAMS[0], sample_data.TEAMS[1])
        self.assertEqual(comp["team_a"]["team"], sample_data.TEAMS[0])
        self.assertGreater(comp["team_a"]["played"], 0)

    def test_plotly_charts_generate(self):
        teams, _ = clean.clean_teams(sample_data.generate_sample_teams(), "DEMO")
        players, _ = clean.clean_players(sample_data.generate_sample_teams(), sample_data.generate_sample_scorers(), "DEMO")
        st_df = stats.standings_df(self.matches)
        prog_df = stats.standings_progression_df(self.matches)
        score_df = stats.scoreline_distribution_df(self.matches)
        diff_mat, text_mat = stats.results_matrix(self.matches)
        tl_df = stats.team_timeline_df(self.matches, sample_data.TEAMS[0])
        comp = stats.team_comparison(self.matches, sample_data.TEAMS[0], sample_data.TEAMS[1])
        p_cmp = stats.player_comparison(players[0].to_dict(), players[1].to_dict())

        figs = [
            charts.fig_standings_bar(st_df),
            charts.fig_points_progression(prog_df, [t.short_name for t in teams[:3]]),
            charts.fig_form_timeline(tl_df, sample_data.TEAMS[0]),
            charts.fig_score_distribution(score_df),
            charts.fig_results_heatmap(diff_mat, text_mat),
            charts.fig_home_away_split(stats.home_away_split(self.matches)),
            charts.fig_top_scorers([p.to_dict() for p in players]),
            charts.fig_team_comparison_radar(comp["team_a"], comp["team_b"]),
            charts.fig_team_comparison_bar(comp["team_a"], comp["team_b"]),
            charts.fig_player_comparison(p_cmp["player_a"], p_cmp["player_b"]),
        ]
        for f in figs:
            self.assertIsInstance(f, go.Figure)


class TestDatabaseCRUD(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test.db")
        database.init_db(self.db_path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_teams_players_matches_crud(self):
        # Create teams
        t1 = database.create_team("Hà Nội FC", "Hà Nội", "HAN", "Hàng Đẫy", 2006, competition_code="DEMO", db_path=self.db_path)
        t2 = database.create_team("Hải Phòng FC", "Hải Phòng", "HPG", "Lạch Tray", 1952, competition_code="DEMO", db_path=self.db_path)
        self.assertEqual(len(database.list_teams("DEMO", db_path=self.db_path)), 2)

        # Update team
        database.update_team(t1, "CLB Hà Nội", "Hà Nội Mới", "HNM", "Mỹ Đình", 2006, db_path=self.db_path)
        self.assertEqual(database.get_team(t1, db_path=self.db_path)["short_name"], "Hà Nội Mới")

        # Create & Update player (FK to team)
        pid = database.create_player("Nguyễn Văn Quyết", team_id=t1, position="Offence",
                                     nationality="Vietnam", shirt_number=10, goals=5, assists=4,
                                     matches_played=8, competition_code="DEMO", db_path=self.db_path)
        players = database.list_players("DEMO", team_id=t1, db_path=self.db_path)
        self.assertEqual(len(players), 1)
        self.assertEqual(players[0]["team_name"], "Hà Nội Mới")

        database.update_player(pid, "Nguyễn Văn Quyết", team_id=t1, position="Offence",
                               nationality="Vietnam", shirt_number=10, goals=7, assists=5,
                               matches_played=9, db_path=self.db_path)
        self.assertEqual(database.get_player(pid, db_path=self.db_path)["goals"], 7)

        # Create & Update match
        mid = database.create_match(date(2026, 9, 20), "Hà Nội Mới", "Hải Phòng",
                                    status="FINISHED", matchday=1, home_score=2, away_score=1,
                                    home_team_id=t1, away_team_id=t2, competition_code="DEMO", db_path=self.db_path)
        self.assertEqual(database.get_match(mid, db_path=self.db_path)["home_score"], 2)

        # Validation error: same team
        with self.assertRaises(ValueError):
            database.create_match(date(2026, 9, 21), "Hà Nội Mới", "Hà Nội Mới",
                                  home_team_id=t1, away_team_id=t1, competition_code="DEMO", db_path=self.db_path)

        # Delete
        self.assertTrue(database.delete_match(mid, db_path=self.db_path))
        self.assertTrue(database.delete_player(pid, db_path=self.db_path))
        self.assertTrue(database.delete_team(t2, db_path=self.db_path))
        self.assertEqual(len(database.list_teams("DEMO", db_path=self.db_path)), 1)

    def test_sync_preserves_manual_records(self):
        matches, _ = demo_matches()
        teams, _ = clean.clean_teams(sample_data.generate_sample_teams(), "DEMO")
        players, _ = clean.clean_players(sample_data.generate_sample_teams(), sample_data.generate_sample_scorers(), "DEMO")

        database.sync_competition_data(matches, teams, players, "DEMO", db_path=self.db_path)
        manual_tid = database.create_team("Đội Nhập Tay FC", "Đội Nhập Tay", "DNT", competition_code="DEMO", db_path=self.db_path)

        # Sync lần 2 không làm mất bản ghi manual
        database.sync_competition_data(matches, teams, players, "DEMO", db_path=self.db_path)
        self.assertIsNotNone(database.get_team(manual_tid, db_path=self.db_path))

    def test_rename_team_then_resync_keeps_name_in_matches(self):
        from models import Match, Team
        t1 = Team(team_id=57, name="Arsenal FC", short_name="Arsenal", tla="ARS", competition_code="PL")
        t2 = Team(team_id=58, name="Aston Villa FC", short_name="Aston Villa", tla="AVL", competition_code="PL")
        m1 = Match(match_id=5001, matchday=1, match_date=date(2026, 8, 21),
                   home_team="Arsenal", away_team="Aston Villa", status="FINISHED",
                   home_score=2, away_score=0, home_team_id=57, away_team_id=58, competition_code="PL")
        database.sync_competition_data([m1], [t1, t2], [], "PL", db_path=self.db_path)

        # Đổi tên đội 57 -> Gunners rồi đồng bộ lại dữ liệu gốc từ API
        database.update_team(57, "Arsenal FC", "Gunners", "ARS", db_path=self.db_path)
        database.sync_competition_data([m1], [t1, t2], [], "PL", db_path=self.db_path)

        loaded_matches = database.list_matches("PL", db_path=self.db_path)
        self.assertEqual(loaded_matches[0].home_team, "Gunners")
        self.assertEqual(database.get_team(57, db_path=self.db_path)["short_name"], "Gunners")

    def test_duplicate_team_name_and_cascade_delete(self):
        t1 = database.create_team("Arsenal FC", "Arsenal", "ARS", competition_code="PL", db_path=self.db_path)
        t2 = database.create_team("Chelsea FC", "Chelsea", "CHE", competition_code="PL", db_path=self.db_path)
        with self.assertRaises(ValueError):
            database.create_team("arsenal fc", "arsenal", "ARS", competition_code="PL", db_path=self.db_path)
        with self.assertRaises(ValueError):
            database.update_team(t2, "Arsenal FC", "arsenal", "ARS", db_path=self.db_path)

        database.create_match(date(2026, 9, 1), "Arsenal", "Chelsea", "FINISHED", 1, 1, 0,
                              home_team_id=t1, away_team_id=t2, competition_code="PL", db_path=self.db_path)
        with self.assertRaises(ValueError):
            database.delete_team(t1, cascade_matches=False, db_path=self.db_path)
        self.assertTrue(database.delete_team(t1, cascade_matches=True, db_path=self.db_path))
        self.assertEqual(database.list_matches("PL", db_path=self.db_path), [])

    def test_legacy_db_migration_preserves_matches(self):
        import sqlite3
        legacy_db = os.path.join(self.tmp.name, "legacy.db")
        conn = sqlite3.connect(legacy_db)
        conn.execute("""
            CREATE TABLE matches (
                match_id INTEGER PRIMARY KEY,
                matchday INTEGER,
                match_date TEXT NOT NULL,
                home_team TEXT NOT NULL,
                away_team TEXT NOT NULL,
                status TEXT NOT NULL,
                home_score INTEGER,
                away_score INTEGER
            );
        """)
        conn.execute("INSERT INTO matches VALUES (1, 1, '2026-08-21', 'Arsenal', 'Chelsea', 'FINISHED', 2, 1);")
        conn.commit()
        conn.close()

        database.init_db(legacy_db)
        migrated = database.list_matches("PL", db_path=legacy_db)
        self.assertEqual(len(migrated), 1)
        self.assertEqual(migrated[0].home_team, "Arsenal")


def fake_response(status=200, json_data=None, json_error=False, headers=None):
    resp = mock.Mock()
    resp.status_code = status
    resp.headers = headers or {}
    if json_error:
        resp.json.side_effect = ValueError("not json")
    else:
        resp.json.return_value = json_data
    return resp


@mock.patch("fetch_data.time.sleep", lambda s: None)
@mock.patch.object(config, "API_KEY", "key-gia")
class TestFetchErrors(unittest.TestCase):
    GOOD = {"matches": [{"id": 1}]}

    def test_no_api_key(self):
        with mock.patch.object(config, "API_KEY", ""):
            with self.assertRaises(FetchError) as ctx:
                fetch_data.fetch_matches("PL")
        self.assertIn("API key", str(ctx.exception))

    @mock.patch("fetch_data.requests.get")
    def test_success(self, get):
        get.return_value = fake_response(200, self.GOOD)
        self.assertEqual(fetch_data.fetch_matches("PL"), self.GOOD)

    @mock.patch("fetch_data.requests.get")
    def test_fetch_teams_and_scorers(self, get):
        get.return_value = fake_response(200, {"teams": [{"id": 57, "name": "Arsenal FC"}]})
        self.assertIn("teams", fetch_data.fetch_teams("PL"))
        get.return_value = fake_response(200, {"scorers": [{"player": {"id": 1, "name": "Saka"}, "goals": 10}]})
        self.assertIn("scorers", fetch_data.fetch_scorers("PL"))

    @mock.patch("fetch_data.requests.get")
    def test_auth_and_not_found_do_not_retry(self, get):
        for status in (401, 403, 404):
            get.reset_mock()
            get.return_value = fake_response(status)
            with self.assertRaises(FetchError):
                fetch_data.fetch_matches("PL")
            self.assertEqual(get.call_count, 1)

    @mock.patch("fetch_data.requests.get")
    def test_rate_limit_then_success(self, get):
        get.side_effect = [fake_response(429, headers={"Retry-After": "1"}), fake_response(200, self.GOOD)]
        self.assertEqual(fetch_data.fetch_matches("PL"), self.GOOD)
        self.assertEqual(get.call_count, 2)

    @mock.patch("fetch_data.requests.get")
    def test_timeout_exhausts_retries(self, get):
        get.side_effect = requests.exceptions.Timeout()
        with self.assertRaises(FetchError) as ctx:
            fetch_data.fetch_matches("PL")
        self.assertEqual(get.call_count, config.MAX_RETRIES)
        self.assertIn("hết thời gian", str(ctx.exception))

    @mock.patch("fetch_data.requests.get")
    def test_ssl_error_message(self, get):
        get.side_effect = requests.exceptions.SSLError("cert")
        with self.assertRaises(FetchError) as ctx:
            fetch_data.fetch_matches("PL")
        self.assertIn("SSL", str(ctx.exception))

    @mock.patch("fetch_data.requests.get")
    def test_server_error_retries(self, get):
        get.return_value = fake_response(503)
        with self.assertRaises(FetchError):
            fetch_data.fetch_matches("PL")
        self.assertEqual(get.call_count, config.MAX_RETRIES)

    @mock.patch("fetch_data.requests.get")
    def test_bad_payloads(self, get):
        cases = [fake_response(200, json_error=True),            # không phải JSON
                 fake_response(200, ["a", "list"]),              # sai kiểu
                 fake_response(200, {"khong_co": 1}),            # thiếu 'matches'
                 fake_response(200, {"matches": "abc"}),         # 'matches' sai kiểu
                 fake_response(200, {"matches": []})]            # rỗng
        for resp in cases:
            get.return_value = resp
            with self.assertRaises(FetchError):
                fetch_data.fetch_matches("PL")


class TestStreamlitApp(unittest.TestCase):
    def test_all_pages_render_without_error(self):
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file("app.py", default_timeout=20)
        at.run()
        self.assertFalse(at.exception)
        pages = list(at.sidebar.radio[0].options)
        self.assertEqual(len(pages), 5)
        for comp in ("PL", "DEMO"):
            if comp in at.sidebar.selectbox[0].options:
                at.sidebar.selectbox[0].set_value(comp).run()
                for page_name in pages:
                    at.sidebar.radio[0].set_value(page_name).run()
                    self.assertFalse(at.exception, f"Lỗi khi mở trang {page_name} ({comp}): {at.exception}")

    def test_api_key_not_prefilled_in_browser_input(self):
        from streamlit.testing.v1 import AppTest

        with mock.patch.object(config, "API_KEY", "secret-key-khong-duoc-lo"):
            at = AppTest.from_file("app.py", default_timeout=20)
            at.run()
            self.assertFalse(at.exception)
            for ti in at.sidebar.text_input:
                self.assertEqual(ti.value, "")


if __name__ == "__main__":
    unittest.main()
