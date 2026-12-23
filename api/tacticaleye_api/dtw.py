"""Dynamic time warping between rounds, each a short sequence of team events."""

import numpy as np

# How far apart two events must be to count as completely different.
SPACE_CM = 2500
TIME_S = 30
WEIGHTS = {"space": 0.6, "time": 0.2, "kind": 0.2}
BAND = 3  # Sakoe-Chiba window from the PRD


def cost_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Rows are events as (x, y, seconds, kind). Costs are 0 to 1."""
    space = np.minimum(np.hypot(a[:, None, 0] - b[None, :, 0],
                                a[:, None, 1] - b[None, :, 1]) / SPACE_CM, 1)
    time = np.minimum(np.abs(a[:, None, 2] - b[None, :, 2]) / TIME_S, 1)
    kind = a[:, None, 3] != b[None, :, 3]
    return WEIGHTS["space"] * space + WEIGHTS["time"] * time + WEIGHTS["kind"] * kind


def distance(a: np.ndarray, b: np.ndarray) -> float:
    """Banded DTW cost, divided by the combined length so long rounds compare fairly."""
    cost = cost_matrix(a, b).tolist()
    n, m = len(a), len(b)
    band = max(BAND, abs(n - m))
    previous = [0.0] + [float("inf")] * m
    for i in range(1, n + 1):
        current = [float("inf")] * (m + 1)
        row = cost[i - 1]
        for j in range(max(1, i - band), min(m, i + band) + 1):
            current[j] = row[j - 1] + min(previous[j - 1], previous[j], current[j - 1])
        previous = current
    return previous[m] / (n + m)


def distance_matrix(sequences: list[np.ndarray]) -> np.ndarray:
    size = len(sequences)
    out = np.zeros((size, size))
    for i in range(size):
        for j in range(i + 1, size):
            out[i, j] = out[j, i] = distance(sequences[i], sequences[j])
    return out
