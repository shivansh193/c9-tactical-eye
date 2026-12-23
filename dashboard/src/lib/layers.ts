import { HeatmapLayer } from "@deck.gl/aggregation-layers";
import { PathLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";

export type Color = [number, number, number];

export const MAP_SIZE = 1000; // the minimap is drawn as a square this wide

export const LAYERS = [
  { id: "kills", label: "Kills", color: [255, 70, 85] as Color },
  { id: "deaths", label: "Deaths", color: [190, 196, 204] as Color },
  { id: "first_kills", label: "First kills", color: [0, 220, 255] as Color },
  { id: "abilities", label: "Ability casts", color: [255, 180, 40] as Color },
  { id: "plants", label: "Plants", color: [110, 220, 130] as Color },
] as const;

export type LayerId = (typeof LAYERS)[number]["id"];

const AGENT_COLORS: Color[] = [
  [255, 180, 40], [0, 174, 239], [110, 220, 130], [200, 130, 255],
  [255, 110, 150], [240, 230, 90], [90, 230, 220], [255, 130, 70],
];

export function agentColor(agent: string): Color {
  let hash = 0;
  for (const letter of agent) hash = (hash * 31 + letter.charCodeAt(0)) % 997;
  return AGENT_COLORS[hash % AGENT_COLORS.length];
}

const at = (point: { x: number; y: number }): [number, number] => [
  point.x * MAP_SIZE,
  point.y * MAP_SIZE,
];

type Cell = [number, number, number];

export function heatLayers(cells: Cell[], color: Color) {
  const position = (cell: Cell): [number, number] => [cell[0] * MAP_SIZE, cell[1] * MAP_SIZE];
  return [
    new HeatmapLayer<Cell>({
      id: "density",
      data: cells,
      getPosition: position,
      getWeight: (cell) => cell[2],
      radiusPixels: 22,
      intensity: 1.4,
      threshold: 0.03,
      colorRange: [90, 130, 170, 200, 230, 255].map(
        (alpha) => [...color, alpha] as [number, number, number, number],
      ),
    }),
    // Invisible, only there so hovering can report the sample behind a spot.
    new ScatterplotLayer<Cell>({
      id: "hover",
      data: cells,
      getPosition: position,
      getRadius: 4,
      getFillColor: [0, 0, 0, 0],
      pickable: true,
    }),
  ];
}

export type Marker = { x: number; y: number; radius: number; color: Color; label: string };

export function markerLayers(
  markers: Marker[],
  selected: number | null,
  onSelect: (index: number) => void,
) {
  return [
    new ScatterplotLayer<Marker>({
      id: "spots",
      data: markers,
      getPosition: at,
      getRadius: (m) => m.radius,
      getFillColor: (m, { index }) => [...m.color, index === selected ? 230 : 110],
      getLineColor: (_, { index }) => (index === selected ? [255, 255, 255] : [13, 17, 23]),
      getLineWidth: 2,
      lineWidthUnits: "pixels",
      stroked: true,
      pickable: true,
      onClick: ({ index }) => onSelect(index),
      updateTriggers: { getFillColor: selected, getLineColor: selected },
    }),
    new TextLayer<Marker>({
      id: "spot-labels",
      data: markers,
      getPosition: at,
      getText: (m) => m.label,
      getSize: 11,
      getColor: [255, 255, 255],
      fontWeight: "bold",
    }),
  ];
}

type Point = { x: number; y: number; player: string; agent: string | null };

/** One line per player, joining that player's own events in time order. */
export function pathLayers(steps: Point[]) {
  const paths = new Map<string, { color: Color; points: [number, number][] }>();
  for (const step of steps) {
    const path = paths.get(step.player) ?? { color: agentColor(step.agent ?? ""), points: [] };
    path.points.push(at(step));
    paths.set(step.player, path);
  }
  return [
    new PathLayer<{ color: Color; points: [number, number][] }>({
      id: "paths",
      data: [...paths.values()].filter((p) => p.points.length > 1),
      getPath: (p) => p.points,
      getColor: (p) => [...p.color, 150],
      getWidth: 2,
      widthUnits: "pixels",
    }),
  ];
}
