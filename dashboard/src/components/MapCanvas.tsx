"use client";

import type { Layer, PickingInfo } from "@deck.gl/core";
import { OrthographicView, type OrthographicViewState } from "@deck.gl/core";
import { BitmapLayer } from "@deck.gl/layers";
import DeckGL from "@deck.gl/react";
import { useState } from "react";
import { MAP_SIZE } from "@/lib/layers";

const VIEW = new OrthographicView({});

type Props = {
  image: string;
  layers: Layer[];
  tooltip?: (info: PickingInfo) => string | null;
};

export default function MapCanvas({ image, layers, tooltip }: Props) {
  const [view, setView] = useState<OrthographicViewState | null>(null);
  const minimap = new BitmapLayer({
    id: "minimap",
    image,
    bounds: [0, MAP_SIZE, MAP_SIZE, 0],
    opacity: 0.6,
  });

  return (
    <div
      className="absolute inset-0"
      ref={(element) => {
        if (element && !view) {
          const fit = Math.min(element.clientWidth, element.clientHeight) / MAP_SIZE;
          if (fit > 0) {
            setView({ target: [MAP_SIZE / 2, MAP_SIZE / 2, 0], zoom: Math.log2(fit) });
          }
        }
      }}
    >
      {view && (
        <DeckGL
          views={VIEW}
          viewState={view}
          onViewStateChange={(e) => setView(e.viewState as OrthographicViewState)}
          controller
          layers={[minimap, ...layers]}
          getTooltip={tooltip}
        />
      )}
    </div>
  );
}
