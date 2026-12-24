import type { NextConfig } from "next";

const snapshotBuild = process.env.NEXT_PUBLIC_SNAPSHOT === "1";

const nextConfig: NextConfig = {
  ...(snapshotBuild ? { output: "export" as const } : {}),
  cacheComponents: !snapshotBuild,
  partialPrefetching: !snapshotBuild,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
