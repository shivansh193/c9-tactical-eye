-- Normalized tables (PRD 2.1), loaded by ingest.py. Safe to re-run.
-- No foreign keys: they slow bulk loads; ingest tests and checks cover integrity.
CREATE TABLE IF NOT EXISTS teams (
    id VARCHAR PRIMARY KEY,
    name VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS players (
    id VARCHAR PRIMARY KEY,
    name VARCHAR NOT NULL,
    team_id VARCHAR
);

CREATE TABLE IF NOT EXISTS series (
    id VARCHAR PRIMARY KEY,
    event VARCHAR,
    stage VARCHAR,
    played_at TIMESTAMP
);

-- One map within a series. valid is GRID's own flag; filter on it for stats.
CREATE TABLE IF NOT EXISTS games (
    id VARCHAR PRIMARY KEY,
    series_id VARCHAR NOT NULL,
    game_number INTEGER,
    map VARCHAR NOT NULL,
    patch VARCHAR,
    min_x DOUBLE,
    min_y DOUBLE,
    max_x DOUBLE,
    max_y DOUBLE,
    valid BOOLEAN
);

CREATE TABLE IF NOT EXISTS rounds (
    id VARCHAR PRIMARY KEY,
    game_id VARCHAR NOT NULL,
    series_id VARCHAR NOT NULL,
    map VARCHAR NOT NULL,
    round_num INTEGER NOT NULL,
    atk_team_id VARCHAR,
    def_team_id VARCHAR,
    winner_team_id VARCHAR,
    win_condition VARCHAR,
    score_atk INTEGER,
    score_def INTEGER
);

CREATE TABLE IF NOT EXISTS team_rounds (
    round_id VARCHAR NOT NULL,
    team_id VARCHAR NOT NULL,
    side VARCHAR NOT NULL CHECK (side IN ('ATK', 'DEF')),
    loadout_value INTEGER,
    buy_type VARCHAR CHECK (buy_type IN ('full', 'force', 'eco', 'bonus')),
    PRIMARY KEY (round_id, team_id)
);

-- loadout, weapon, armor and credits are as of the end of buy time.
-- hits_* count bullets landed: headshot % is head / (head + body + leg).
CREATE TABLE IF NOT EXISTS player_rounds (
    round_id VARCHAR NOT NULL,
    player_id VARCHAR NOT NULL,
    team_id VARCHAR NOT NULL,
    agent VARCHAR,
    loadout_value INTEGER,
    weapon VARCHAR,
    armor INTEGER,
    credits_remaining INTEGER,
    alive_at_end BOOLEAN,
    kills INTEGER,
    deaths INTEGER,
    assists INTEGER,
    hits_head INTEGER,
    hits_body INTEGER,
    hits_leg INTEGER,
    damage_dealt INTEGER,
    first_kill BOOLEAN,
    first_death BOOLEAN,
    kast BOOLEAN,
    ult_points INTEGER,
    PRIMARY KEY (round_id, player_id)
);

-- For 'kill', player is the killer at (x, y) and victim at (victim_x, victim_y).
-- 'death' is a self-kill or team-kill. Coordinates are centimetres.
-- timestamp_ms counts from the end of buy time.
CREATE TABLE IF NOT EXISTS events (
    id VARCHAR PRIMARY KEY,
    round_id VARCHAR NOT NULL,
    type VARCHAR NOT NULL CHECK (type IN ('kill', 'death', 'plant', 'defuse', 'ability_cast')),
    player_id VARCHAR,
    victim_id VARCHAR,
    x DOUBLE,
    y DOUBLE,
    victim_x DOUBLE,
    victim_y DOUBLE,
    timestamp_ms INTEGER,
    weapon VARCHAR,
    headshot BOOLEAN
);

-- cast_x/y/z and view are the caster's position and aim, not the landing spot.
-- Slot, z, view and quality come from the supplement and can be missing.
CREATE TABLE IF NOT EXISTS abilities (
    event_id VARCHAR PRIMARY KEY,
    agent VARCHAR,
    ability VARCHAR NOT NULL,
    ability_slot VARCHAR CHECK (ability_slot IN ('C', 'Q', 'E', 'X')),
    cast_x DOUBLE,
    cast_y DOUBLE,
    cast_z DOUBLE,
    view_x DOUBLE,
    view_y DOUBLE,
    view_z DOUBLE,
    cast_timestamp_ms INTEGER,
    quality VARCHAR
);
