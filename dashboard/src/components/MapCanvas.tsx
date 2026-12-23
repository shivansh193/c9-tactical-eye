"use client";

import { HeatmapLayer } from "@deck.gl/aggregation-layers";
import { OrthographicView, type OrthographicViewState } from "@deck.gl/core";
import { BitmapLayer, ScatterplotLayer } from "@deck.gl/layers";
import DeckGL from "@deck.gl/react";
import { useState } from "react";
import type { Heatmap } from "@/lib/api";

const SIZE = 1000; // the minimap is drawn as a SIZE x SIZE square
const VIEW = new OrthographicView({});

type Cell = Heatmap["cells"][number];
type Props = { image: string; cells: Cell[]; color: [number, number, number]; total: number };

const position = (cell: Cell): [number, number] => [cell[0] * SIZE, cell[1] * SIZE];

export default function MapCanvas({ image, cells, color, total }: Props) {
  const [view, setView] = useState<OrthographicViewState | null>(null);

  const layers = [
    new BitmapLayer({ id: "minimap", image, bounds: [0, SIZE, SIZE, 0], opacity: 0.6 }),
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

  return (
    <div
      className="absolute inset-0"
      ref={(element) => {
        if (element && !view) {
          const fit = Math.min(element.clientWidth, element.clientHeight) / SIZE;
          if (fit > 0) setView({ target: [SIZE / 2, SIZE / 2, 0], zoom: Math.log2(fit) });
        }
      }}
    >
      {view && (
        <DeckGL
          views={VIEW}
          viewState={view}
          onViewStateChange={(e) => setView(e.viewState as OrthographicViewState)}
          controller
          layers={layers}
          getTooltip={({ object }: { object?: Cell }) =>
            object
              ? `${object[2]} of ${total.toLocaleString()} (${((object[2] / total) * 100).toFixed(1)}%) in this 2 m square`
              : null
          }
        />
      )}
    </div>
  );
}
