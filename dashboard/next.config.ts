import type { NextConfig } from "next";

const snapshotBuild = process.env.NEXT_PUBLIC_SNAPSHOT === "1";

// A hosted build is also static files, but it calls a live API on the same origin.
const staticBuild = snapshotBuild || process.env.STATIC_EXPORT === "1";

const nextConfig: NextConfig = {
  ...(staticBuild ? { output: "export" as const } : {}),
  cacheComponents: !staticBuild,
  partialPrefetching: !staticBuild,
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
