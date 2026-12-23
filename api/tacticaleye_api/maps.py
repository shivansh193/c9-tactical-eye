"""Minimap calibration: game centimetres to fractions of the minimap image.

Values are from https://valorant-api.com/v1/maps. The axes swap: image x comes
from game y. Images are loaded by the browser from that service, not stored here.
"""

# name: (uuid, x_multiplier, y_multiplier, x_add, y_add)
_CALIBRATION = {
    "Ascent": ("7eaecc1b-4337-bbf6-6ab9-04b8f06b3319", 7e-05, -7e-05, 0.813895, 0.573242),
    "Bind": ("2c9d57ec-4431-9c5e-2939-8f9ef6dd5cba", 5.9e-05, -5.9e-05, 0.576941, 0.967566),
    "Haven": ("2bee0dc9-4ffe-519b-1cbd-7fbe763a6047", 7.5e-05, -7.5e-05, 1.09345, 0.642728),
    "Split": ("d960549e-485c-e861-8d71-aa9d1aed12a2", 7.8e-05, -7.8e-05, 0.842188, 0.697578),
    "Icebox": ("e2ad5c54-4114-a870-9641-8ea21279579a", 7.2e-05, -7.2e-05, 0.460214, 0.304687),
    "Breeze": ("2fb9a4fd-47b8-4e7d-a969-74b4046ebd53", 7e-05, -7e-05, 0.465123, 0.833078),
    "Fracture": ("b529448b-4d60-346e-e89e-00a4c527a405", 7.8e-05, -7.8e-05, 0.556952, 1.155886),
    "Pearl": ("fd267378-4d1d-484f-ff52-77821ed10dc2", 7.8e-05, -7.8e-05, 0.480469, 0.916016),
    "Lotus": ("2fe4ed3a-450a-948b-6d6b-e89a78e680a9", 7.2e-05, -7.2e-05, 0.454789, 0.917752),
    "Sunset": ("92584fbe-486a-b1b2-9faa-39b0f486b498", 7.8e-05, -7.8e-05, 0.5, 0.515625),
    "Abyss": ("224b0a95-48b9-f703-1bd8-67aca101a61f", 8.1e-05, -8.1e-05, 0.5, 0.5),
    "Summit": ("756da597-416b-c0f2-f47b-afbdf28670bc", 7.5e-05, -7.5e-05, 0.047401, 0.978891),
    "Corrode": ("1c18ab1f-420d-0d8b-71d0-77ad3c439115", 7e-05, -7e-05, 0.526158, 0.5),
}

MAPS = list(_CALIBRATION)


def image_url(name: str) -> str:
    return f"https://media.valorant-api.com/maps/{_CALIBRATION[name][0]}/displayicon.png"


def to_image(name: str, x: float, y: float) -> tuple[float, float]:
    _, x_multiplier, y_multiplier, x_add, y_add = _CALIBRATION[name]
    return y * x_multiplier + x_add, x * y_multiplier + y_add
