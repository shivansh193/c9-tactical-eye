type Color = [number, number, number];

export const LAYERS = [
  { id: "kills", label: "Kills", color: [255, 70, 85] as Color },
  { id: "deaths", label: "Deaths", color: [190, 196, 204] as Color },
  { id: "first_kills", label: "First kills", color: [0, 220, 255] as Color },
  { id: "abilities", label: "Ability casts", color: [255, 180, 40] as Color },
  { id: "plants", label: "Plants", color: [110, 220, 130] as Color },
] as const;

export type LayerId = (typeof LAYERS)[number]["id"];
