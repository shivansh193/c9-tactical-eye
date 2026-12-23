"""Hand-written counter-play. These are starting points for a coach to edit."""

_CATEGORIES = {
    "trap": "trapwire cyber-cage trademark alarmbot nanoswarm turret sonic-sensor "
            "razorvine shear gravnet barrier-mesh",
    "info": "recon-bolt owl-drone haunt spycam stealth-drone trailblazer prowler",
    "smoke": "dark-cover sky-smoke nebula-dissipate ruse poison-cloud cloudburst cove",
    "wall": "toxic-screen barrier-orb high-tide blaze fast-lane",
    "flash": "flash-drive guiding-light curveball flashpoint paranoia leer arc-rose blindside",
    "move": "gatecrash rendezvous shrouded-step tailwind updraft blast-pack high-gear",
    "stall": "slow-orb incendiary snake-bite hot-hands mosh-pit",
}
_CATEGORY = {ability: name for name, ids in _CATEGORIES.items() for ability in ids.split()}

# Self-heals and revives: knowing where they happen gives nothing to counter.
IGNORED = {"devour", "regrowth", "healing-orb", "pick-me-up", "resurrection", "not-dead-yet"}

# (when they are defending, when they are attacking)
_ADVICE = {
    "trap": ("Clear {area} with recon or damage utility before entering.",
             "Expect their flank to be watched from {area}; break it before rotating."),
    "info": ("Hold back until the scan from {area} ends, or destroy it, then go.",
             "Do not give away positions to the scan from {area}; reposition or destroy it."),
    "smoke": ("Plan the entry around this smoke: wait it out or bring recon.",
              "Set crossfires that still work with this smoke down."),
    "wall": ("Do not cross the wall blind; wait it out or clear the far side first.",
             "Pre-aim the gaps and hold utility for when the wall drops."),
    "flash": ("Turn away or trade from a second angle when pushing near {area}.",
              "Avoid stacking angles that one flash from {area} can cover."),
    "move": ("Expect a reposition from {area}; keep one player watching for it.",
             "Treat it as a possible fake or lurk; do not rotate on this cue alone."),
    "stall": ("Bait this out at {area} before committing the full hit.",
              "Keep an exit: this is likely to cut off a retake path."),
}
_DEFAULT = ("Note this cast from {area} and check it first.",
            "Note this cast from {area} and prepare a hold for it.")


def utility_counter(ability: str, side: str, area: str) -> str:
    advice = _ADVICE.get(_CATEGORY.get(ability, ""), _DEFAULT)
    return advice[0 if side == "DEF" else 1].format(area=area)
