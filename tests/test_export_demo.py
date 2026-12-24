from pathlib import Path

import pytest

from tacticaleye_pipeline.export_demo import (
    aggregate_anti_strat,
    aggregate_clusters,
    aggregate_executes,
    aggregate_operator_profile,
    aggregate_operators,
    aggregate_self_scout,
    snapshot_relative_path,
    suppress_small_heatmap_cells,
)


def test_snapshot_path_mapping_is_order_independent():
    first = snapshot_relative_path("/heatmap?map=Ascent&layer=kills&team_id=c9")
    second = snapshot_relative_path("/heatmap?team_id=c9&layer=kills&map=Ascent")
    assert first == second
    assert first == Path("heatmap__layer=kills&map=Ascent&team_id=c9.json")


def test_snapshot_path_rejects_duplicate_parameters_and_traversal():
    with pytest.raises(ValueError):
        snapshot_relative_path("/heatmap?map=Ascent&map=Bind")
    with pytest.raises(ValueError):
        snapshot_relative_path("/../private")


def test_heatmap_suppresses_cells_with_fewer_than_two_events():
    heatmap = {
        "cells": [[0.1, 0.2, 1], [0.3, 0.4, 2], [0.5, 0.6, 8]],
        "events": 11,
        "rounds": 4,
        "maps": 1,
    }
    assert suppress_small_heatmap_cells(heatmap) == {
        "cells": [[0.3, 0.4, 2], [0.5, 0.6, 8]],
        "events": 11,
        "rounds": 4,
        "maps": 1,
    }


def test_public_responses_omit_individual_and_match_details():
    assert aggregate_anti_strat([{"kind": "opening"}, {"kind": "site"}]) == [
        {"kind": "site"}
    ]
    scout = {
        "choices": [{"kind": "opening"}, {"kind": "site"}],
        "changes": [{"title": "Who is in the opening duel"}, {"title": "Plant site"}],
    }
    assert aggregate_self_scout(scout) == {
        "choices": [{"kind": "site"}],
        "changes": [{"title": "Plant site"}],
    }
    library = {
        "executes": [{
            "name": "A execute", "site": "A", "rounds": 4, "share": 0.5, "wins": 2,
            "planted": 4, "site_agreement": 1.0, "median_plant_seconds": 40.0,
            "by_buy": {"full": 4}, "areas": [], "utility": [],
            "last_run": "2026-01-01", "steps": [{"player": "synthetic-player"}],
            "examples": [{"series_id": "synthetic-id", "round_num": 2}],
        }],
        "attack_rounds": 8, "analysed": 8, "assigned": 4,
    }
    sanitized = aggregate_executes(library)
    assert sanitized["executes"][0]["rounds"] == 4
    assert not {"last_run", "steps", "examples"} & sanitized["executes"][0].keys()


def test_utility_spots_from_a_single_round_are_dropped():
    assert aggregate_clusters([{"rounds": 1, "casts": 4}, {"rounds": 2, "casts": 2}]) == [
        {"rounds": 2, "casts": 2}
    ]


def test_operator_listing_keeps_only_players_with_enough_data():
    operators = [
        {"player_id": "p1", "name": "Player 1", "rounds": 14, "enough_data": True},
        {"player_id": "p2", "name": "Player 2", "rounds": 6, "enough_data": False},
        {"player_id": "p3", "name": "Player 3", "rounds": 20, "enough_data": True},
    ]
    assert aggregate_operators(operators) == [
        {"player_id": "p1", "name": "Player 1", "rounds": 14, "enough_data": True},
        {"player_id": "p3", "name": "Player 3", "rounds": 20, "enough_data": True},
    ]


def test_operator_profile_sanitizes_single_event_details():
    profile_few_kills = {
        "player_id": "p1",
        "kills": 1,
        "median_kill_seconds": 18.5,
        "timing_histogram": [1, 2, 0, 1, 3],
        "spots": [{"kills": 1, "x": 10, "y": 20}, {"kills": 2, "x": 30, "y": 40}],
    }
    sanitized = aggregate_operator_profile(profile_few_kills)
    assert sanitized["median_kill_seconds"] is None
    assert sanitized["timing_histogram"] == [0, 2, 0, 0, 3]
    assert sanitized["spots"] == [{"kills": 2, "x": 30, "y": 40}]

    profile_many_kills = {
        "player_id": "p2",
        "kills": 5,
        "median_kill_seconds": 22.0,
        "timing_histogram": [0, 1, 4],
        "spots": [{"kills": 3, "x": 5, "y": 5}],
    }
    sanitized_many = aggregate_operator_profile(profile_many_kills)
    assert sanitized_many["median_kill_seconds"] == 22.0
    assert sanitized_many["timing_histogram"] == [0, 0, 4]
    assert sanitized_many["spots"] == [{"kills": 3, "x": 5, "y": 5}]
