# Database notes

Built by `tacticaleye_pipeline.ingest` from the VALORANT feeds.

## Checked against GRID's own totals

Per-player, per-map kills, deaths, assists and damage were compared on a sample of
150 series. Real differences were on two maps, each missing a round that the feed
did not close properly. Bench players with all-zero stats are left out on purpose.

## Know before using

- 43 rounds across 37 maps are missing (about 0.1%), where the feed lacks an end-of-round record.
- Filter on `games.valid`; GRID marks some maps invalid.
- `events.headshot` is inferred from the lethal damage event and is NULL for a few
  percent of kills. For headshot %, use `player_rounds.hits_head / (head+body+leg)`.
- `buy_type` applies the PRD's thresholds to average loadout per player. Pistol
  rounds come out as `eco`. "bonus" means a non-full, non-eco buy after a win.
- No combat score (ACS) in the feed, so there is no such column filled.
- VCT Americas 2025 positions are sampled once a second, others about five times.
- VCT Americas and Masters are 2025 only; 2026 matches are Game Changers.
- A small share of kill positions (under 1%) fall outside the map's stated bounds.
- Not loaded yet: damage events, weapon pickups, casts outside GRID's feed.

## Utility spots

- DBSCAN per agent, ability and side, with a 3 m radius (the PRD says 5 m, which
  chained casts into spots 30 m wide) and at least 3 casts and 4% of that ability's casts.
- Share = rounds with a cast from the spot / rounds the team had that agent on that side.
- Ranked by the lower end of the 95% Wilson range. Under 12 rounds is marked limited.

## Operator profiler

- "Holding the Operator" means it is the player's best weapon when buy time ends.
  Operators picked up later in a round are not counted as Operator rounds.
- The feed has no shot events: timing, spots and movement come from Operator kills.
- Sub-scores are percentiles among players with 12+ Operator rounds on the map,
  under the same side and date filters.
- Movement needs 5 rounds with two or more Operator kills; otherwise it is left out
  and the other weights are rescaled.
- Threat level is the average of first-kill rank, aggression and kill-round rank.
  These definitions and thresholds are our choices and are not validated.

## Anti-strat

- Gate: at least 12 rounds and a 45% share. Below 12 (but at least 5) is greyed out.
- Site preference uses plants and needs a share 10 points above an even split.
  Rounds where they never planted are not counted, so it says nothing about fakes.
- Confidence is "high" at 30+ rounds with a range no wider than 30 points.
- Ranked by the low end of the Wilson range, reduced if the habit faded in the
  last 5 maps.
- Area names are the nearest map callout to the spot, so they can be approximate.
- Counters are general text written per ability type, not tested advice.
  Edit `api/tacticaleye_api/counters.py` with a coach's input.
