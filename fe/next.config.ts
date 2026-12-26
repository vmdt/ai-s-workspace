import type { NextConfig } from "next";

// cacheComponents stays off: pages read the session, and with it on they can
// neither build nor answer notFound() with status 404.
const nextConfig: NextConfig = {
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
