"""Invented VALORANT matches, so the app can run in public with no licensed data.

Every team, player and number here is made up: the habits below were written by
hand, not measured from anything. The output has the same shape as a match feed,
so it goes through the same parser and importer as a real one.

    python -m tacticaleye_pipeline.sample          # builds data/sample/
"""

import argparse
import math
import random
from datetime import datetime, timedelta
from pathlib import Path

import orjson
import zstandard

from tacticaleye_api.callouts import CALLOUTS

from .config import ROOT

EVENT = "Sample league"
MAPS = ["Ascent", "Bind", "Haven", "Lotus"]
BOUNDS = {"min": {"x": -15000, "y": -15000}, "max": {"x": 15000, "y": 15000}}

AGENTS = {
    "omen": ["dark-cover", "paranoia"], "jett": ["cloudburst", "updraft"],
    "sova": ["recon-bolt", "owl-drone"], "killjoy": ["nanoswarm", "alarmbot"],
    "raze": ["paint-shells", "blast-pack"], "viper": ["poison-cloud", "snake-bite"],
    "skye": ["guiding-light", "trailblazer"], "cypher": ["cyber-cage", "trapwire"],
    "astra": ["nova-pulse", "gravity-well"], "fade": ["haunt", "prowler"],
}

# name: players, agents, strength, seconds to first contact, how often a player
# holds their usual utility spot, how often they force after a loss
TEAMS = {
    "Northwind": (["Vesper", "Kilo", "Juno", "Brisk", "Onyx"],
                  ["jett", "omen", "sova", "killjoy", "skye"], 0.25, 38, 0.85, 0.35),
    "Ember Union": (["Cinder", "Pax", "Lumo", "Quill", "Rook"],
                    ["raze", "astra", "fade", "cypher", "skye"], 0.15, 30, 0.70, 0.55),
    "Glass Harbor": (["Mako", "Sable", "Fennel", "Dray", "Iris"],
                     ["jett", "viper", "sova", "cypher", "omen"], 0.10, 52, 0.90, 0.20),
    "Cobalt Foxes": (["Tarn", "Nyx", "Bramble", "Koda", "Sprig"],
                     ["jett", "omen", "fade", "killjoy", "raze"], 0.05, 55, 0.80, 0.20),
    "Nightjar": (["Wren", "Hollow", "Pike", "Solace", "Ash"],
                 ["raze", "omen", "skye", "viper", "cypher"], -0.10, 42, 0.60, 0.45),
    "Tidewater Six": (["Coral", "Flint", "Moss", "Reef", "Gale"],
                      ["jett", "astra", "sova", "killjoy", "fade"], -0.20, 46, 0.75, 0.30),
    "Quartz Relay": (["Halo", "Drift", "Ember", "Lark", "Volt"],
                     ["raze", "omen", "sova", "cypher", "fade"], 0.00, 34, 0.65, 0.50),
    "Salt Marsh": (["Bay", "Cork", "Dune", "Fig", "Heron"],
                   ["jett", "viper", "skye", "killjoy", "astra"], -0.05, 50, 0.85, 0.25),
}
CHANGING_TEAM = "Cobalt Foxes"  # plays differently in the second half of the season


def team_id(name: str) -> str:
    return "sample-" + name.lower().replace(" ", "-")


def _player_id(name: str) -> str:
    return "sample-p-" + name.lower()


def _spot(map_name: str, area: str, place: str) -> tuple[int, int] | None:
    return next(((x, y) for a, p, x, y in CALLOUTS[map_name] if (a, p) == (area, place)), None)


def _near(rng: random.Random, x: float, y: float, spread: float) -> dict:
    return {"x": round(rng.gauss(x, spread)), "y": round(rng.gauss(y, spread))}


class _Habits:
    """What one team likes to do on one map. Fixed for a given team and map."""

    def __init__(self, team: str, map_name: str, changed: bool):
        fixed = random.Random(f"{team}|{map_name}")
        self.players, self.agents, self.skill, self.contact, self.loyalty, self.force = TEAMS[team]
        areas = sorted({a for a, p, *_ in CALLOUTS[map_name] if p == "Site"})
        self.sites = areas
        favourite = fixed.choice(areas)
        self.weights = [3.5 if a == favourite else 1 for a in areas]
        self.op = fixed.randrange(5) if team != "Glass Harbor" else 0
        self.uses_op = True
        if changed:
            self.weights = [0.4 if a == favourite else 2.5 for a in areas]
            self.contact, self.force, self.uses_op = 27, 0.75, False
        by_area = {a: [(x, y) for area, _, x, y in CALLOUTS[map_name] if area == a] for a in areas}
        anywhere = [(x, y) for _, _, x, y in CALLOUTS[map_name]]
        self.by_area, self.anywhere = by_area, anywhere
        # One usual spot per player, ability, side and site.
        self.spots = {
            (slot, ability, side, site): fixed.choice(by_area[site])
            for slot in range(5) for ability in AGENTS[self.agents[slot]]
            for side in ("attacker", "defender") for site in areas
        }
        self.defence_home = [fixed.choice(areas) for _ in range(5)]
        self.op_spot = {(side, site): fixed.choice(by_area[site])
                        for side in ("attacker", "defender") for site in areas}


class _Map:
    def __init__(self, rng, map_name, game_id, number, teams, start, changed):
        self.rng, self.name, self.id, self.number = rng, map_name, game_id, number
        self.teams = teams  # two team names; the first attacks first
        self.habits = {t: _Habits(t, map_name, changed and t == CHANGING_TEAM) for t in teams}
        self.score = {t: 0 for t in teams}
        self.losses = {t: 0 for t in teams}
        self.ults = {(t, i): rng.randint(0, 3) for t in teams for i in range(5)}
        self.clock = start
        self.feed: list[tuple[datetime, dict]] = []

    def attacker(self, number: int) -> str:
        first_half = number <= 12 if number <= 24 else number % 2 == 1
        return self.teams[0] if first_half else self.teams[1]

    def play(self) -> None:
        number = 0
        while True:
            number += 1
            self._round(number)
            top, bottom = max(self.score.values()), min(self.score.values())
            if (top >= 13 and top - bottom >= 2) or number >= 30:
                return

    def _buy(self, team: str, number: int) -> tuple[int, str]:
        h, streak = self.habits[team], self.losses[team]
        if number in (1, 13):
            return 800, self.rng.choice(["Classic", "Ghost", "Frenzy"])
        won_last = streak == 0
        if number in (2, 14):
            if won_last:
                return 2600, "Spectre"
            return (2400, "Stinger") if self.rng.random() < h.force else (700, "Classic")
        if won_last or streak >= 2 or number > 24:
            return self.rng.randint(4100, 4800), self.rng.choice(["Vandal", "Phantom"])
        if self.rng.random() < h.force:
            return self.rng.randint(2200, 3200), self.rng.choice(["Spectre", "Marshal", "Bulldog"])
        return self.rng.randint(400, 900), "Sheriff"

    def _event(self, at: datetime, kind: str, actor: dict, target: dict, state=None) -> None:
        event = {"id": f"{self.id}-{len(self.feed)}", "type": kind,
                 "actor": actor, "target": target}
        if state is not None:
            event["seriesState"] = {"games": [state]}
        self.feed.append((at, event))

    def _round(self, number: int) -> None:
        rng = self.rng
        atk = self.attacker(number)
        dfn = next(t for t in self.teams if t != atk)
        sides = {atk: "attacker", dfn: "defender"}
        if number in (13, 25):
            self.losses = {t: 0 for t in self.teams}
        buys = {t: self._buy(t, number) for t in self.teams}
        h_atk, h_def = self.habits[atk], self.habits[dfn]
        site = rng.choices(h_atk.sites, h_atk.weights)[0]

        edge = (buys[atk][0] - buys[dfn][0]) / 1300 + (h_atk.skill - h_def.skill) * 2 - 0.1
        attack_wins = rng.random() < 1 / (1 + math.exp(-edge))
        planted = rng.random() < (0.8 if attack_wins else 0.3)
        contact = max(8.0, rng.gauss(h_atk.contact, 9))
        plant_at = contact + rng.uniform(6, 18)

        roster, holds_op = {}, {}
        for team in self.teams:
            loadout, gun = buys[team]
            h = self.habits[team]
            players = []
            for i, name in enumerate(h.players):
                weapon = gun
                if i == h.op and h.uses_op and loadout > 3900 and rng.random() < 0.75:
                    weapon, holds_op[team] = "Operator", i
                players.append({
                    "id": _player_id(name), "name": name, "participationStatus": "active",
                    "loadoutValue": max(200, loadout + rng.randint(-200, 200)),
                    "character": {"name": h.agents[i]},
                    "inventory": {"items": [{"name": weapon}, {"name": "Melee"}]},
                    "currentArmor": 50 if loadout > 2000 else 0,
                    "money": rng.randint(0, 5000), "ultimatePoints": self.ults[team, i],
                })
            roster[team] = players

        def state():
            return {"teams": [{"id": team_id(t), "name": t, "score": self.score[t],
                               "players": roster[t]} for t in self.teams]}

        start = self.clock
        zero = start + timedelta(seconds=30)
        after = lambda seconds: zero + timedelta(seconds=seconds)
        self._event(start, "game-started-round",
                    {"id": self.id, "state": {"map": {"name": self.name.lower(), "bounds": BOUNDS},
                                              "sequenceNumber": self.number,
                                              "titleVersion": {"name": "sample"}}},
                    {"id": f"round-{number}"})
        self._event(zero, "round-ended-freezetime", {"id": self.id}, {"id": self.id}, state())

        site_xy = _spot(self.name, site, "Site")
        self._utility(atk, sides[atk], site, after, plant_at)
        self._utility(dfn, sides[dfn], site, after, plant_at)

        # Who dies: the losing side mostly, in a random order.
        winner, loser = (atk, dfn) if attack_wins else (dfn, atk)
        ran_down_clock = not attack_wins and not planted and rng.random() < 0.25
        lost = rng.randint(1, 3) if ran_down_clock or (planted and rng.random() < 0.3) else 5
        deaths = [loser] * lost + [winner] * rng.randint(0, 4)
        rng.shuffle(deaths)
        if lost == 5:  # the round ends on the last of the losers
            deaths.remove(loser)
            deaths.append(loser)
        alive = {t: list(range(5)) for t in self.teams}
        kills = {t: [0] * 5 for t in self.teams}
        heads = {t: [0] * 5 for t in self.teams}
        first_to_die, when = [], contact
        for victim_team in deaths:
            killer_team = next(t for t in self.teams if t != victim_team)
            if not alive[victim_team] or not alive[killer_team]:
                continue
            h = self.habits[killer_team]
            opener = not first_to_die
            op = holds_op.get(killer_team)
            if op is not None and op in alive[killer_team] and rng.random() < (0.55 if opener else 0.3):
                killer = op
                weapon = "operator"
                where = _near(rng, *h.op_spot[sides[killer_team], site], 110)
            else:
                killer = rng.choice(alive[killer_team])
                weapon = buys[killer_team][1].lower()
                where = _near(rng, *rng.choice(h.by_area[site]), 320)
            victim = rng.choice(alive[victim_team])
            alive[victim_team].remove(victim)
            first_to_die.append(victim)
            kills[killer_team][killer] += 1
            at = after(when)
            killer_id = _player_id(h.players[killer])
            victim_id = _player_id(self.habits[victim_team].players[victim])
            fell = _near(rng, *site_xy, 800)
            headshot = weapon != "operator" and rng.random() < 0.28
            heads[killer_team][killer] += headshot
            self._event(at, "player-damaged-player",
                        {"id": killer_id, "stateDelta": {"round": {"damageDealtTargets": [
                            {"target": {"name": "head" if headshot else "body"}}]}}},
                        {"id": victim_id, "state": {"game": {"currentHealth": 0}},
                         "stateDelta": {"round": {"currentHealth": -150}}})
            self._event(at, "player-killed-player",
                        {"id": killer_id, "state": {"game": {"position": where}},
                         "stateDelta": {"round": {"weaponKills": {weapon: 1}}}},
                        {"id": victim_id, "state": {"game": {"position": fell}}})
            when += rng.uniform(0.8, 9)

        if planted:
            planter = rng.randrange(5)
            self._event(after(plant_at), "player-completed-plantBomb",
                        {"id": _player_id(h_atk.players[planter]),
                         "state": {"game": {"position": _near(rng, *site_xy, 250)}}},
                        {"id": "bomb"})
        if attack_wins:
            win_type = "bombExploded" if planted and lost < 5 else "opponentEliminated"
        elif planted:
            win_type = "bombDefused"
        else:
            win_type = "timeExpired" if ran_down_clock else "opponentEliminated"

        end = after(max(when, plant_at if planted else 0) + 8)
        self.score[winner] += 1
        self.losses[winner] = 0
        self.losses[loser] += 1
        finished = []
        for team in self.teams:
            lines = []
            for i, name in enumerate(self.habits[team].players):
                self.ults[team, i] = (self.ults[team, i] + 1 + kills[team][i]) % 8
                hits = kills[team][i] * 2 + rng.randint(0, 2)
                lines.append({
                    "id": _player_id(name), "alive": i in alive[team],
                    "kills": kills[team][i], "deaths": int(i not in alive[team]),
                    "killAssistsGiven": rng.choice([0, 0, 1]),
                    "damageDealt": kills[team][i] * 140 + rng.randint(0, 60),
                    "damageDealtTargets": [
                        {"target": {"name": "head"}, "occurrenceCount": heads[team][i]},
                        {"target": {"name": "body"},
                         "occurrenceCount": max(hits - heads[team][i], 0)}],
                })
            finished.append({"id": team_id(team), "side": sides[team], "players": lines})
        self._event(end, "team-won-round",
                    {"id": team_id(winner), "stateDelta": {"round": {"winType": win_type}}},
                    {"id": self.id})
        self._event(end, "game-ended-round", {"id": self.id}, {"id": self.id},
                    {**state(), "segments": [{"teams": finished}]})
        self.clock = end + timedelta(seconds=10)

    def _utility(self, team, side, site, after, plant_at) -> None:
        rng, h = self.rng, self.habits[team]
        for slot, name in enumerate(h.players):
            for ability in AGENTS[h.agents[slot]]:
                if rng.random() > 0.55:
                    continue
                held = site if side == "attacker" else h.defence_home[slot]
                if rng.random() < h.loyalty:
                    where = _near(rng, *h.spots[slot, ability, side, held], 80)
                else:
                    where = _near(rng, *rng.choice(h.anywhere), 200)
                seconds = (plant_at - rng.uniform(4, 16) if side == "attacker"
                           else rng.uniform(1, 25))
                self._event(after(max(1.0, seconds)), "player-used-ability",
                            {"id": _player_id(name), "state": {"game": {"position": where}}},
                            {"id": ability})


def sample_feed(series_id: str, first: str, second: str, map_name: str,
                played_at: datetime, seed: str, changed: bool = False) -> bytes:
    """One invented single-map match as a zstd-compressed JSON-lines feed."""
    rng = random.Random(seed)
    game = _Map(rng, map_name, f"{series_id}-g1", 1, [first, second], played_at, changed)
    game.play()
    lines = [
        orjson.dumps({"seriesId": series_id, "occurredAt": at.isoformat() + "Z",
                      "events": [event]})
        for at, event in sorted(game.feed, key=lambda item: item[0])
    ]
    return zstandard.ZstdCompressor(level=6).compress(b"\n".join(lines))


def season():
    """Yield the invented season: every pair of teams meets on two maps, twice."""
    names = list(TEAMS)
    pairs = [(a, b) for i, a in enumerate(names) for b in names[i + 1:]]
    day = datetime(2026, 9, 1, 15)
    for half in range(2):
        for index, (a, b) in enumerate(pairs):
            for leg in range(2):
                number = half * len(pairs) * 2 + index * 2 + leg + 1
                first, second = (a, b) if leg == 0 else (b, a)
                map_name = MAPS[(index + leg * 2 + half) % len(MAPS)]
                yield sample_feed(f"sample-{number:03d}", first, second, map_name, day,
                                  seed=f"season-{number}", changed=half == 1)
                day += timedelta(days=1)


def build(folder: Path) -> None:
    """Create sample.duckdb and its round model under folder."""
    import io

    import duckdb

    from .db import init_db
    from .importer import import_match
    from .train import train

    target = folder / "sample.duckdb"
    target.unlink(missing_ok=True)
    init_db(target)
    with duckdb.connect(str(target)) as con:
        matches = 0
        for feed in season():
            import_match(con, io.BytesIO(feed), event=EVENT)
            matches += 1
        report = train(con, folder / "model")
    print(f"{matches} invented matches in {target}; model AUC {report['model']['auc']:.2f}")


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--out", type=Path, default=ROOT / "data" / "sample")
    build(args.parse_args().out)
