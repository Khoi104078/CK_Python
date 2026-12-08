-- schema.sql - Cấu trúc cơ sở dữ liệu SQLite chuẩn hóa cho Football Tracker
-- Gồm 3 bảng liên kết khóa ngoại: teams, players, matches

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

CREATE INDEX IF NOT EXISTS idx_teams_comp ON teams(competition_code);
CREATE INDEX IF NOT EXISTS idx_players_team ON players(team_id);
CREATE INDEX IF NOT EXISTS idx_players_comp ON players(competition_code);
CREATE INDEX IF NOT EXISTS idx_matches_comp ON matches(competition_code);
CREATE INDEX IF NOT EXISTS idx_matches_date ON matches(match_date);
CREATE INDEX IF NOT EXISTS idx_matches_teams ON matches(home_team_id, away_team_id);
