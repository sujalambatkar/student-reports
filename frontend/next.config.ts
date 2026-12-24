import type { NextConfig } from "next";
import { PHASE_PRODUCTION_BUILD } from "next/constants";

// NEXT_PUBLIC_* variables are inlined into the JavaScript bundle when `next build` runs, so changing them afterwards
// (in the host's environment, or before `next start`) has no effect. A production build made without the API URL would
// silently talk to http://localhost:8000, so refuse to build instead.
export default function config(phase: string): NextConfig {
  if (phase === PHASE_PRODUCTION_BUILD) {
    const url = process.env.NEXT_PUBLIC_API_URL;
    if (!url) {
      throw new Error(
        "NEXT_PUBLIC_API_URL is not set. It is baked into the bundle at build time: set it to the backend's public URL " +
          "(e.g. https://api.example.com) in the build environment, then build again."
      );
    }
    if (!/^https?:\/\/[^/]+$/.test(url)) {
      throw new Error(`NEXT_PUBLIC_API_URL=${url} must be an origin like https://api.example.com (http/https, no path, no trailing slash).`);
    }
  }
  // Self-contained server.js for the Docker image (see frontend/Dockerfile)
  return { output: "standalone" };
}
