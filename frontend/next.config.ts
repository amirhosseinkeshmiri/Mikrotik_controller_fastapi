import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: process.env.DESKTOP_BUILD === "1" ? "export" : "standalone",
  env: process.env.DESKTOP_BUILD === "1" ? { NEXT_PUBLIC_API_URL: "", NEXT_PUBLIC_DESKTOP: "1" } : {},
};

export default nextConfig;

