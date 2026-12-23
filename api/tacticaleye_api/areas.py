from math import dist

from .callouts import CALLOUTS


def area_of(map_name: str, x: float, y: float) -> str:
    """Name of the nearest callout, e.g. 'A Main'."""
    area, place, *_ = min(CALLOUTS[map_name], key=lambda c: dist((x, y), c[2:]))
    return f"{area} {place}"


def sites(map_name: str) -> dict[str, tuple[int, int]]:
    return {area: (x, y) for area, place, x, y in CALLOUTS[map_name] if place == "Site"}


def site_of(map_name: str, x: float, y: float) -> str:
    centres = sites(map_name)
    return min(centres, key=lambda s: dist((x, y), centres[s]))
