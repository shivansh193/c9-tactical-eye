"""Turn one series' GRID event feed into table rows.

The feed can undo earlier events ("!" actions) and replay rounds or whole maps,
so rows are collected per round and only emitted once the feed is read.
"""

from collections.abc import Iterable
from datetime import datetime

TRADE_WINDOW_MS = 5000
SIDES = {"attacker": "ATK", "defender": "DEF"}
SLOTS = {"GRENADE": "C", "ABILITY_1": "Q", "ABILITY_2": "E", "ULTIMATE": "X"}
# Best weapon carried, strongest first. Anything unlisted ranks after these.
WEAPONS = [
    "operator", "odin", "vandal", "phantom", "outlaw", "guardian", "bulldog",
    "judge", "ares", "spectre", "marshal", "bucky", "stinger",
    "sheriff", "ghost", "bandit", "frenzy", "shorty", "classic",
]


def buy_type(average_loadout: float, won_previous: bool) -> str:
    """PRD Layer 3 thresholds, applied to the team's average player loadout."""
    if average_loadout > 3900:
        return "full"
    if average_loadout < 1000:
        return "eco"
    return "bonus" if won_previous else "force"


def best_weapon(inventory: dict | None) -> str | None:
    names = [i["name"] for i in (inventory or {}).get("items", []) if i["name"].lower() != "melee"]
    if not names:
        return None
    return min(names, key=lambda n: WEAPONS.index(n.lower()) if n.lower() in WEAPONS else len(WEAPONS))


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _position(side: dict) -> tuple:
    p = (side.get("state") or {}).get("game", {}).get("position") or {}
    return p.get("x"), p.get("y")


def _new_round(number: int) -> dict:
    return {"num": number, "start": None, "zero": None, "buy": {}, "end": {},
            "winner": None, "win_type": None, "events": [], "hits": {}}


def _undo(events: list, **match) -> None:
    for i in range(len(events) - 1, -1, -1):
        if all(events[i].get(k) == v for k, v in match.items()):
            del events[i]
            return


def _read(envelopes: Iterable[dict]) -> dict:
    games: dict[str, dict] = {}
    game = rnd = None
    for envelope in envelopes:
        at = envelope["occurredAt"]
        for event in envelope["events"]:
            kind, actor, target = event["type"], event["actor"], event["target"]

            if kind == "game-started-round":
                state = actor["state"]
                game = games.setdefault(actor["id"], {"rounds": {}})
                game.update(map=state["map"]["name"], bounds=state["map"].get("bounds"),
                            number=state.get("sequenceNumber"),
                            patch=(state.get("titleVersion") or {}).get("name"))
                number = int(target["id"].rsplit("-", 1)[1])
                rnd = game["rounds"][number] = _new_round(number)
                rnd["start"] = at
                continue
            if kind == "series-!started-game":
                games.pop(target["id"], None)
                game = rnd = None
                continue
            if rnd is None:
                continue
            if kind == "game-!started-round":
                game["rounds"].pop(rnd["num"], None)
                rnd = None
                continue

            events = rnd["events"]
            if kind in ("round-ended-freezetime", "game-ended-round"):
                current = event["seriesState"]["games"][-1]
                if kind == "round-ended-freezetime":
                    rnd["zero"] = at
                    rnd["buy"] = {t["id"]: t for t in current["teams"]}
                else:
                    segment = current["segments"][-1]
                    rnd["end"] = {
                        "scores": {t["id"]: t.get("score") for t in current["teams"]},
                        "sides": {t["id"]: t.get("side") for t in segment["teams"]},
                        "players": {p["id"]: p for t in segment["teams"] for p in t["players"]},
                    }
            elif kind == "game-!ended-round":
                rnd["end"] = {}
            elif kind == "team-won-round":
                rnd["winner"] = actor["id"]
                rnd["win_type"] = actor["stateDelta"].get("round", {}).get("winType")
            elif kind == "team-!won-round":
                rnd["winner"] = rnd["win_type"] = None
            elif kind == "player-damaged-player":
                # Kills carry no headshot flag; the lethal hit does. It can arrive
                # before or after the kill event, so match them up at the end.
                # Health goes negative on overkill, and bodies can be hit again, so
                # take the hit that carries the victim from above zero to zero or less.
                health = (target.get("state") or {}).get("game", {}).get("currentHealth")
                change = target.get("stateDelta", {}).get("round", {}).get("currentHealth", 0)
                if health is not None and health <= 0 < health - change:
                    dealt = actor["stateDelta"].get("round", {}).get("damageDealtTargets", [])
                    rnd["hits"].setdefault((actor["id"], target["id"]), []).append(
                        any(d["target"]["name"] == "head" for d in dealt))
            elif kind in ("player-killed-player", "player-teamkilled-player",
                          "player-selfkilled-player"):
                enemy = kind == "player-killed-player"
                x, y = _position(actor) if enemy else (None, None)
                victim_x, victim_y = _position(target) if target.get("state") else _position(actor)
                weapons = actor.get("stateDelta", {}).get("round", {}).get("weaponKills") or {}
                events.append({
                    "id": event["id"], "at": at, "type": "kill" if enemy else "death",
                    "player": actor["id"], "victim": target["id"],
                    "x": x, "y": y, "victim_x": victim_x, "victim_y": victim_y,
                    "weapon": next(iter(weapons), None),
                    "headshot": None,
                })
            elif kind in ("player-!killed-player", "player-!teamkilled-player",
                          "player-!selfkilled-player"):
                _undo(events, player=actor["id"], victim=target["id"])
            elif kind in ("player-completed-plantBomb", "player-completed-defuseBomb"):
                x, y = _position(actor)
                events.append({"id": event["id"], "at": at, "player": actor["id"], "x": x, "y": y,
                               "type": "plant" if "plant" in kind else "defuse"})
            elif kind in ("player-!completed-plantBomb", "player-!completed-defuseBomb"):
                _undo(events, player=actor["id"], type="plant" if "plant" in kind else "defuse")
            elif kind == "player-used-ability":
                x, y = _position(actor)
                events.append({"id": event["id"], "at": at, "type": "ability_cast",
                               "player": actor["id"], "ability": target["id"], "x": x, "y": y})
            elif kind == "player-!used-ability":
                _undo(events, player=actor["id"], ability=target["id"])
    return games


def _kast(players: dict, team_of: dict, kills: list) -> dict[str, bool]:
    result = {}
    for pid, stats in players.items():
        death = next((k for k in kills if k["victim"] == pid), None)
        traded = death is not None and any(
            k["victim"] == death["player"]
            and team_of.get(k["player"]) == team_of.get(pid)
            and 0 <= (_time(k["at"]) - _time(death["at"])).total_seconds() * 1000 <= TRADE_WINDOW_MS
            for k in kills
        )
        result[pid] = bool(stats.get("kills") or stats.get("killAssistsGiven")
                           or stats.get("alive") or traded)
    return result


def parse_series(series_id: str, envelopes: Iterable[dict], casts: dict[str, dict]) -> dict:
    """Return {table name: [row dict, ...]} for every finished round."""
    out = {name: [] for name in
           ("games", "rounds", "team_rounds", "player_rounds", "events", "abilities")}
    for game_id, game in _read(envelopes).items():
        bounds = game["bounds"] or {"min": {}, "max": {}}
        out["games"].append({
            "id": game_id, "series_id": series_id, "game_number": game["number"],
            "map": game["map"], "patch": game["patch"],
            "min_x": bounds["min"].get("x"), "min_y": bounds["min"].get("y"),
            "max_x": bounds["max"].get("x"), "max_y": bounds["max"].get("y"),
        })
        previous_winner = None
        for number, rnd in sorted(game["rounds"].items()):
            if not rnd["winner"] or not rnd["end"]:
                continue  # abandoned or cut off by a feed gap
            _emit_round(out, series_id, game_id, game["map"], rnd, previous_winner, casts)
            # Sides swap at 13 and every overtime round, so momentum does not carry.
            previous_winner = None if number == 12 or number >= 24 else rnd["winner"]
    return out


def _emit_round(out, series_id, game_id, map_name, rnd, previous_winner, casts) -> None:
    round_id = f"{game_id}-{rnd['num']}"
    end, players = rnd["end"], rnd["end"]["players"]
    sides = {team: SIDES.get(side) for team, side in end["sides"].items()}
    by_side = {side: team for team, side in sides.items()}
    out["rounds"].append({
        "id": round_id, "game_id": game_id, "series_id": series_id, "map": map_name,
        "round_num": rnd["num"], "atk_team_id": by_side.get("ATK"),
        "def_team_id": by_side.get("DEF"), "winner_team_id": rnd["winner"],
        "win_condition": rnd["win_type"],
        "score_atk": end["scores"].get(by_side.get("ATK")),
        "score_def": end["scores"].get(by_side.get("DEF")),
    })

    kills = [e for e in rnd["events"] if e["type"] == "kill"]
    lethal = {pair: list(hits) for pair, hits in rnd["hits"].items()}
    for e in rnd["events"]:
        if e["type"] in ("kill", "death") and lethal.get((e["player"], e["victim"])):
            e["headshot"] = lethal[e["player"], e["victim"]].pop(0)
    bought, team_of = {}, {}
    for team_id, team in rnd["buy"].items():
        # Substitutes on the bench are listed too, marked inactive.
        active = [p for p in team["players"] if p.get("participationStatus") != "inactive"]
        loadout = sum(p.get("loadoutValue", 0) for p in active)
        out["team_rounds"].append({
            "round_id": round_id, "team_id": team_id, "side": sides.get(team_id),
            "loadout_value": loadout,
            "buy_type": buy_type(loadout / max(len(active), 1),
                                 team_id == previous_winner),
        })
        for p in active:
            bought[p["id"]], team_of[p["id"]] = p, team_id

    kast = _kast(players, team_of, kills)
    for pid, stats in players.items():
        if pid not in team_of:
            continue
        buy = bought[pid]
        hits = {d["target"]["name"]: d.get("occurrenceCount", 0)
                for d in stats.get("damageDealtTargets", [])}
        out["player_rounds"].append({
            "round_id": round_id, "player_id": pid, "team_id": team_of[pid],
            "agent": (buy.get("character") or {}).get("name"),
            "loadout_value": buy.get("loadoutValue"), "weapon": best_weapon(buy.get("inventory")),
            "armor": buy.get("currentArmor"), "credits_remaining": buy.get("money"),
            "alive_at_end": stats.get("alive"), "kills": stats.get("kills"),
            "deaths": stats.get("deaths"), "assists": stats.get("killAssistsGiven"),
            "hits_head": hits.get("head", 0), "hits_body": hits.get("body", 0),
            "hits_leg": hits.get("leg", 0), "damage_dealt": stats.get("damageDealt"),
            "first_kill": bool(kills) and kills[0]["player"] == pid,
            "first_death": bool(kills) and kills[0]["victim"] == pid,
            "kast": kast[pid], "ult_points": buy.get("ultimatePoints"),
        })

    zero = _time(rnd["zero"] or rnd["start"])
    for e in rnd["events"]:
        timestamp = round((_time(e["at"]) - zero).total_seconds() * 1000)
        out["events"].append({
            "id": e["id"], "round_id": round_id, "type": e["type"], "player_id": e.get("player"),
            "victim_id": e.get("victim"), "x": e.get("x"), "y": e.get("y"),
            "victim_x": e.get("victim_x"), "victim_y": e.get("victim_y"),
            "timestamp_ms": timestamp, "weapon": e.get("weapon"), "headshot": e.get("headshot"),
        })
        if e["type"] == "ability_cast":
            out["abilities"].append(_ability(e, timestamp, bought, casts.get(e["id"])))


def _ability(event: dict, timestamp: int, bought: dict, cast: dict | None) -> dict:
    cast = cast or {}
    frame = cast.get("interpolated")
    if cast.get("quality") == "gap_exceeded":  # supplement says use the nearer frame
        frames = [f for f in (cast.get("frame_before"), cast.get("frame_after")) if f]
        frame = min(frames, key=lambda f: abs(f["offset_ms"]), default=None)
    position = (frame or {}).get("position") or {}
    view = (frame or {}).get("view") or {}
    character = bought.get(event["player"], {}).get("character") or {}
    return {
        "event_id": event["id"], "agent": character.get("name"), "ability": event["ability"],
        "ability_slot": SLOTS.get(cast.get("slot")),
        "cast_x": position.get("x", event["x"]), "cast_y": position.get("y", event["y"]),
        "cast_z": position.get("z"), "view_x": view.get("x"), "view_y": view.get("y"),
        "view_z": view.get("z"), "cast_timestamp_ms": timestamp, "quality": cast.get("quality"),
    }
