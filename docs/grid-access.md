# Data access (checked 2026-12-23)

Use the official hackathon data repository. No GRID API key is needed for it:
https://github.com/cloud9esports/stl-hackathon-2026-grid-starter

(An earlier note here said VALORANT and Series Events were unavailable. That was
GRID's general Open Access terms, which are not the hackathon's.)

## What it holds (VALORANT, per its README)

- 857 series of GRID event feeds (zstd JSON Lines), 2025 and 2026 seasons
- Ability-cast position and aim supplement for 856 of them
- `meta/` CSVs for teams, players, games and rosters
- Positions are {x, y} in centimetres; each game's `map.bounds` gives the area
- VCT Americas and Masters coverage is 2025 only; 2026 VALORANT is Game Changers

## License rules (read LICENSE.md, which is what applies)

- Hackathon use only, no commercial use, no redistribution
- Never commit data or extracts, including the DuckDB file
- Clone it next to this repo, not inside it
- AI tools: turn on any opt-out from training on or retaining inputs
- A public demo should serve aggregates and charts, not raw event data

## Effect on the scaffold

- `grid.py` and `check_access.py` (live API) are optional, not the ingestion path
- Ingestion reads the files from `STL_DATA_DIR`
  (default `../stl-hackathon-2026-grid-starter`)
- Ability supplements give cast position and aim, which the PRD assumed unavailable
