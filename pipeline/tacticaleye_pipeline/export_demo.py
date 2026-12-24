"""Export team-level API aggregates for the static public demo."""

import argparse
import json
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qsl, urlencode, urlsplit

import duckdb
from fastapi.testclient import TestClient

from tacticaleye_api.main import app
from .config import db_path

SIDES = (None, "ATK", "DEF")
LAYERS = ("kills", "deaths", "first_kills", "plants", "abilities")
BUYS = ("full", "force", "bonus", "eco")

PREDICT_SCENARIOS = {
    "standard": {
        "atk_loadout": 4200, "def_loadout": 4200,
        "atk_score": 3, "def_score": 3, "atk_streak": 1,
        "atk_operators": 0, "def_operators": 0,
        "atk_ult_points": 20, "def_ult_points": 20,
    },
    "attack_economy": {
        "atk_loadout": 1800, "def_loadout": 4200,
        "atk_score": 2, "def_score": 5, "atk_streak": -2,
        "atk_operators": 0, "def_operators": 1,
        "atk_ult_points": 10, "def_ult_points": 20,
    },
    "attack_advantage": {
        "atk_loadout": 5000, "def_loadout": 3500,
        "atk_score": 6, "def_score": 2, "atk_streak": 3,
        "atk_operators": 1, "def_operators": 0,
        "atk_ult_points": 30, "def_ult_points": 15,
    },
}

_EXECUTE_FIELDS = (
    "name", "site", "rounds", "share", "wins", "planted", "site_agreement",
    "median_plant_seconds", "by_buy", "areas", "utility",
)


def snapshot_relative_path(path: str) -> Path:
    """Map an API path to its deterministic JSON file below ``public/snapshot``."""
    parsed = urlsplit(path)
    route = PurePosixPath(parsed.path.lstrip("/"))
    if parsed.scheme or parsed.netloc or not route.parts or any(
        part in {".", ".."} for part in route.parts
    ):
        raise ValueError("Expected an absolute API path without traversal components")

    query = parse_qsl(parsed.query, keep_blank_values=False)
    if len({key for key, _ in query}) != len(query):
        raise ValueError("Repeated query parameters are not supported")
    encoded = urlencode(sorted(query)).replace("%", "~")
    name = route.name + (f"__{encoded}" if encoded else "") + ".json"
    return route.parent / name


def suppress_small_heatmap_cells(payload: dict) -> dict:
    """Return a heatmap with cells supported by fewer than two events removed."""
    result = dict(payload)
    result["cells"] = [cell for cell in payload["cells"] if cell[2] >= 2]
    return result


def aggregate_clusters(payload: list[dict]) -> list[dict]:
    """Drop spots seen in one round: their position and timing describe that round alone."""
    return [cluster for cluster in payload if cluster["rounds"] >= 2]


def aggregate_executes(payload: dict) -> dict:
    """Keep repeated-pattern aggregates, not individual event paths or examples."""
    return {
        "executes": [
            {key: execute[key] for key in _EXECUTE_FIELDS}
            for execute in payload["executes"]
        ],
        "attack_rounds": payload["attack_rounds"],
        "analysed": payload["analysed"],
        "assigned": payload["assigned"],
    }


def aggregate_anti_strat(payload: list[dict]) -> list[dict]:
    """Exclude opening-duel cards, which identify individual players."""
    return [tendency for tendency in payload if tendency["kind"] != "opening"]


def aggregate_self_scout(payload: dict) -> dict:
    """Exclude player-named opening-duel choices from the team summary."""
    result = dict(payload)
    result["choices"] = [choice for choice in payload["choices"] if choice["kind"] != "opening"]
    result["changes"] = [
        change for change in payload["changes"]
        if change["title"] != "Who is in the opening duel"
    ]
    return result


def aggregate_operators(payload: list[dict]) -> list[dict]:
    """List only players with enough data (the API's enough_data, 12 rounds)."""
    return [op for op in payload if op.get("enough_data")]


def aggregate_operator_profile(payload: dict) -> dict:
    """Drop single-event details: median kill time under 2 kills, 1-count timing bins, and small spots."""
    result = dict(payload)
    if result.get("kills", 0) < 2:
        result["median_kill_seconds"] = None
    if "timing_histogram" in result:
        result["timing_histogram"] = [
            0 if count == 1 else count for count in result["timing_histogram"]
        ]
    if "spots" in result:
        result["spots"] = [
            spot for spot in result["spots"] if spot.get("kills", 0) >= 2
        ]
    return result


def vct_americas_team_ids() -> set[str]:
    """Find teams that have a valid map in a VCT Americas series."""
    path = db_path()
    if not path.exists():
        raise RuntimeError("Database is missing; load the pipeline before exporting")
    with duckdb.connect(str(path), read_only=True) as db:
        rows = db.execute("""
            SELECT DISTINCT tr.team_id
            FROM team_rounds tr
            JOIN rounds r ON r.id = tr.round_id
            JOIN games g ON g.id = r.game_id AND g.valid
            JOIN series s ON s.id = r.series_id
            WHERE lower(coalesce(s.event, '')) LIKE '%vct americas%'
        """).fetchall()
    return {row[0] for row in rows}


def _api_path(endpoint: str, params: dict[str, str] | None = None) -> str:
    if not params:
        return endpoint
    return f"{endpoint}?{urlencode(sorted(params.items()))}"


def _api_json(client: TestClient, endpoint: str, params: dict[str, str] | None = None):
    response = client.get(_api_path(endpoint, params))
    if response.status_code != 200:
        raise RuntimeError(f"API request {endpoint} failed with status {response.status_code}")
    return response.json()


def _save(files: dict[Path, bytes], endpoint: str, params: dict[str, str] | None, payload) -> None:
    relative = snapshot_relative_path(_api_path(endpoint, params))
    if relative in files:
        raise RuntimeError("Duplicate snapshot path")
    files[relative] = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def build_snapshot(client: TestClient | None = None) -> dict[Path, bytes]:
    """Collect only the bounded, team-level API responses used by the demo."""
    owns_client = client is None
    client = client or TestClient(app)
    try:
        all_teams = _api_json(client, "/teams")
        league_ids = vct_americas_team_ids()
        eligible = [
            team for team in all_teams
            if team["name"].strip().casefold() in {"cloud9", "cloud9 gc"}
            or team["id"] in league_ids
        ]
        if not any(team["name"].strip().casefold() == "cloud9" for team in eligible):
            raise RuntimeError("Cloud9 is not present in the loaded database")
        teams_by_id = {team["id"]: team for team in eligible}
        api_maps = _api_json(client, "/maps")
        all_map_names = [info["name"] for info in api_maps]
        files: dict[Path, bytes] = {}

        maps_by_team: dict[str, list[str]] = {}
        for team_id in teams_by_id:
            team_maps = []
            for map_name in all_map_names:
                base = {"map": map_name, "team_id": team_id, "layer": "kills"}
                probe = _api_json(client, "/heatmap", base)
                if probe["rounds"] == 0:
                    continue
                team_maps.append(map_name)

                for layer in LAYERS:
                    for side in SIDES:
                        params = {"map": map_name, "team_id": team_id, "layer": layer}
                        if side:
                            params["side"] = side
                        if layer == "kills" and side is None:
                            heat = probe
                        else:
                            heat = _api_json(client, "/heatmap", params)
                        _save(files, "/heatmap", params, suppress_small_heatmap_cells(heat))

                for side in SIDES:
                    filters = {"map": map_name, "team_id": team_id}
                    if side:
                        filters["side"] = side
                    _save(files, "/utility-clusters", filters,
                          aggregate_clusters(_api_json(client, "/utility-clusters", filters)))
                    _save(files, "/anti-strat", filters,
                          aggregate_anti_strat(_api_json(client, "/anti-strat", filters)))
                    _save(files, "/self-scout", filters,
                          aggregate_self_scout(_api_json(client, "/self-scout", filters)))
                    ops = aggregate_operators(_api_json(client, "/operators", filters))
                    _save(files, "/operators", filters, ops)
                    for op in ops:
                        profile_filters = {**filters, "player_id": op["player_id"]}
                        _save(files, "/operator-profile", profile_filters,
                              aggregate_operator_profile(_api_json(client, "/operator-profile", profile_filters)))

                filters = {"map": map_name, "team_id": team_id}
                _save(files, "/executes", filters,
                      aggregate_executes(_api_json(client, "/executes", filters)))
                for side in ("ATK", "DEF"):
                    for buy in BUYS:
                        plan = {"map": map_name, "team_id": team_id, "side": side, "buy_type": buy}
                        _save(files, "/round-plan", plan,
                              _api_json(client, "/round-plan", plan))
            maps_by_team[team_id] = team_maps

        maps_by_team = {team_id: names for team_id, names in maps_by_team.items() if names}
        eligible = [team for team in eligible if team["id"] in maps_by_team]
        if not any(team["name"].strip().casefold() == "cloud9" for team in eligible):
            raise RuntimeError("Cloud9 has no valid maps in the loaded database")
        used_maps = {name for names in maps_by_team.values() for name in names}
        if not used_maps:
            raise RuntimeError("No valid team/map data is available for the public demo")
        _save(files, "/teams", None, eligible)
        map_infos = [info for info in api_maps if info["name"] in used_maps]
        _save(files, "/maps", None, map_infos)
        for team_id, names in maps_by_team.items():
            team_infos = [info for info in api_maps if info["name"] in names]
            _save(files, "/maps", {"team_id": team_id}, team_infos)

        _save(files, "/model", None, _api_json(client, "/model"))
        for map_name in sorted(used_maps):
            for state in PREDICT_SCENARIOS.values():
                params = {"map": map_name, **{key: str(value) for key, value in state.items()}}
                _save(files, "/predict-round", params,
                      _api_json(client, "/predict-round", params))

        return files
    finally:
        if owns_client:
            client.close()


def write_snapshot(files: dict[Path, bytes], output: Path) -> tuple[int, int]:
    """Write into an empty directory and return JSON file count and total bytes."""
    if output.exists() and any(output.iterdir()):
        raise RuntimeError("Snapshot destination must be empty; move aside any previous export first")
    output.mkdir(parents=True, exist_ok=True)
    total_bytes = 0
    for relative, content in files.items():
        destination = output / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        total_bytes += len(content)
    return len(files), total_bytes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path,
        default=Path(__file__).resolve().parents[2] / "dashboard" / "public" / "snapshot",
    )
    args = parser.parse_args()
    count, size = write_snapshot(build_snapshot(), args.output)
    print(f"Snapshot: {count} JSON files, {size} bytes total")


if __name__ == "__main__":
    main()