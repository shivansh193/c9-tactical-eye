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
