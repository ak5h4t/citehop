import type { NextConfig } from "next";

const config: NextConfig = {
  // The production image (docker/prod/app.Dockerfile) builds a standalone server.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  async rewrites() {
    const upstream = process.env.API_UPSTREAM ?? "http://127.0.0.1:8000";
    return [{ source: "/api/:path*", destination: `${upstream}/api/:path*` }];
  },
};

export default config;
