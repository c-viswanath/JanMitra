import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // Enable standalone output for Docker multi-stage build
  output: "standalone",
  experimental: {
    // Enable server actions (middleware-enabled mutations)
    serverActions: {
      allowedOrigins: ["localhost:3001"],
    },
  },
  // Forward internal service URLs only to the BFF proxy
  async rewrites() {
    return [];
  },
};

export default nextConfig;
