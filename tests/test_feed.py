"""Parser tests on a made-up feed (the licensed data must not be copied here)."""

from tacticaleye_pipeline.feed import best_weapon, buy_type, parse_series


def at(seconds):
    return f"2026-01-01T00:00:{seconds:06.3f}Z"


def envelope(seconds, type_, actor, target, **extra):
    event = {"id": f"e{seconds}", "type": type_, "actor": actor, "target": target, **extra}
    return {"occurredAt": at(seconds), "events": [event]}


def who(pid, x=1.0, **delta):
    return {"id": pid, "state": {"game": {"position": {"x": x, "y": 2.0}}},
            "stateDelta": {"round": delta}}


TEAMS = {"A": ("attacker", ["a1", "a2"]), "D": ("defender", ["d1", "d2"])}


def round_feed(number, winner="A", start=0):
    buy = [{"id": t, "players": [
        {"id": p, "loadoutValue": 4000 if t == "A" else 800, "money": 50, "currentArmor": 50,
         "character": {"name": "sova"},
         "inventory": {"items": [{"name": "Melee"}, {"name": "Classic"}, {"name": "Vandal"}]}}
        for p in ids]} for t, (_, ids) in TEAMS.items()]
    stats = {"a1": {"kills": 0, "alive": False}, "a2": {"kills": 1, "alive": True},
             "d1": {"kills": 1, "alive": False}, "d2": {"kills": 0, "alive": False}}
    segment = {"teams": [{"id": t, "side": side, "players": [{"id": p, **stats[p]} for p in ids]}
                         for t, (side, ids) in TEAMS.items()]}
    game = {"id": "g1", "state": {"map": {"name": "ascent"}, "sequenceNumber": 1}}
    state = lambda teams, **more: {"games": [{"teams": teams, **more}]}
    head = [{"target": {"name": "head"}}]
    dead = who("a1")
    dead["state"]["game"]["currentHealth"] = -20
    dead["stateDelta"] = {"round": {"currentHealth": -90}}
    return [
        envelope(start + 1, "game-started-round", game, {"id": f"round-{number}"}),
        envelope(start + 2, "round-ended-freezetime", {}, {}, seriesState=state(buy)),
        envelope(start + 3, "player-used-ability", who("a1"), {"id": "recon-bolt"}),
        envelope(start + 5, "player-killed-player",
                 who("d1", weaponKills={"ghost": 1}), who("a1", x=9.0)),
        envelope(start + 5.5, "player-damaged-player",  # lethal hit arrives late
                 who("d1", damageDealtTargets=head), dead),
        envelope(start + 6, "player-killed-player", who("a2"), who("d1")),
        envelope(start + 7, "team-won-round",
                 {"id": winner, "stateDelta": {"round": {"winType": "bombExploded"}}}, {}),
        envelope(start + 8, "game-ended-round", {}, {}, seriesState=state(
            [{"id": "A", "score": 1}, {"id": "D", "score": 0}], segments=[segment])),
    ]


def test_round_rows():
    cast = {"slot": "ABILITY_2", "quality": "ok",
            "interpolated": {"position": {"x": 7, "y": 8, "z": 9}, "view": {"x": 1, "y": 0, "z": 0}}}
    out = parse_series("s1", round_feed(1), {"e3": cast})

    assert (out["rounds"][0]["atk_team_id"], out["rounds"][0]["winner_team_id"]) == ("A", "A")
    assert [t["buy_type"] for t in out["team_rounds"]] == ["full", "eco"]
    kill = next(e for e in out["events"] if e["type"] == "kill")
    assert (kill["headshot"], kill["weapon"], kill["victim_x"], kill["timestamp_ms"]) == (
        True, "ghost", 9.0, 3000)
    assert (out["abilities"][0]["ability_slot"], out["abilities"][0]["cast_x"]) == ("E", 7)
    players = {p["player_id"]: p for p in out["player_rounds"]}
    assert players["a1"]["kast"]  # died, traded by a2 one second later
    assert not players["d2"]["kast"]
    assert players["d1"]["first_kill"] and players["a1"]["first_death"]
    assert players["a1"]["weapon"] == "Vandal"


def test_replayed_round_replaces_the_first_attempt():
    feed = round_feed(1, winner="D") + round_feed(1, winner="A", start=20)
    out = parse_series("s1", feed, {})
    assert [r["winner_team_id"] for r in out["rounds"]] == ["A"]
    assert len(out["events"]) == 3


def test_undone_kill_and_unfinished_round_are_dropped():
    feed = round_feed(1)
    feed.insert(6, envelope(6.5, "player-!killed-player", who("a2"), who("d1")))
    unfinished = round_feed(2, start=20)[:-2]
    out = parse_series("s1", feed + unfinished, {})
    assert len(out["rounds"]) == 1
    assert sum(e["type"] == "kill" for e in out["events"]) == 1


def test_abandoned_map_is_dropped():
    feed = round_feed(1) + [envelope(30, "series-!started-game", {}, {"id": "g1"})]
    assert parse_series("s1", feed, {})["games"] == []


def test_benched_players_are_ignored():
    feed = round_feed(1)
    feed[1]["events"][0]["seriesState"]["games"][0]["teams"][0]["players"].append(
        {"id": "bench", "participationStatus": "inactive", "loadoutValue": 0})
    out = parse_series("s1", feed, {})
    assert out["team_rounds"][0]["buy_type"] == "full"
    assert len(out["player_rounds"]) == 4


def test_buy_types_and_best_weapon():
    assert [buy_type(4500, False), buy_type(500, True), buy_type(2000, True),
            buy_type(2000, False)] == ["full", "eco", "bonus", "force"]
    assert best_weapon({"items": [{"name": "Melee"}]}) is None
