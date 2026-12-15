import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { NextConfig } from "next";

// v2.66.1: the version this website was built as; the browser compares it with the server's to offer a reload
const APP_VERSION: string = JSON.parse(readFileSync(join(process.cwd(), "package.json"), "utf8")).version;

// The browser only ever talks to Next.js (same origin). Requests to /api/* are
// forwarded to the FastAPI backend, so session cookies stay first-party and
// no backend URL or secret is exposed to frontend code.
const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
const isProd = process.env.NODE_ENV === "production";

// Content Security Policy (production only — `next dev` needs eval for hot reload).
// Inline scripts/styles are needed by Next.js itself and the dark-mode boot script.
const CSP = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "connect-src 'self' ws: wss:",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const nextConfig: NextConfig = {
  poweredByHeader: false,
  env: { NEXT_PUBLIC_APP_VERSION: APP_VERSION },
  // Type checking still runs during `next build`; ESLint is not part of this project.
  eslint: { ignoreDuringBuilds: true },
  // Uploads pass through Next.js on their way to the backend. Next.js keeps only the first 10 MB of a
  // request body by default, which broke attachments between 10 MB and the backend's own limit
  // (MAX_UPLOAD_MB, 15 MB). Allow more than the backend limit here; the backend still enforces its own.
  experimental: { middlewareClientMaxBodySize: "40mb" },
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${BACKEND_URL}/api/:path*` },
      // Claude connection (boss only): connector endpoint, sign-in and discovery documents.
      { source: "/mcp", destination: `${BACKEND_URL}/mcp` },
      { source: "/oauth/:path*", destination: `${BACKEND_URL}/oauth/:path*` },
      { source: "/.well-known/oauth-authorization-server", destination: `${BACKEND_URL}/.well-known/oauth-authorization-server` },
      { source: "/.well-known/oauth-authorization-server/:path*", destination: `${BACKEND_URL}/.well-known/oauth-authorization-server/:path*` },
      { source: "/.well-known/oauth-protected-resource", destination: `${BACKEND_URL}/.well-known/oauth-protected-resource` },
      { source: "/.well-known/oauth-protected-resource/:path*", destination: `${BACKEND_URL}/.well-known/oauth-protected-resource/:path*` },
    ];
  },
  async headers() {
    return [
      {
        // Phones must always check for a new service worker after an update.
        source: "/sw.js",
        headers: [
          { key: "Cache-Control", value: "no-cache, no-store, must-revalidate" },
          { key: "Service-Worker-Allowed", value: "/" },
        ],
      },
      {
        // App details must not be held in Cloudflare's or the phone's cache after an update.
        source: "/manifest.webmanifest",
        headers: [
          { key: "Cache-Control", value: "no-cache" },
          { key: "Content-Type", value: "application/manifest+json" },
        ],
      },
      {
        // Optional Android APK on the install page (put the PWABuilder file at frontend/public/app/CoreTeam360.apk).
        source: "/app/CoreTeam360.apk",
        headers: [
          { key: "Content-Type", value: "application/vnd.android.package-archive" },
          { key: "Content-Disposition", value: 'attachment; filename="CoreTeam360.apk"' },
          { key: "Cache-Control", value: "no-cache" },
        ],
      },
      {
        // Digital Asset Links: proves the Android app belongs to this domain (hides the browser bar).
        source: "/.well-known/assetlinks.json",
        headers: [{ key: "Content-Type", value: "application/json" }],
      },
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "same-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(self), geolocation=(), payment=()" },
          ...(isProd
            ? [
                { key: "Content-Security-Policy", value: CSP },
                { key: "Strict-Transport-Security", value: "max-age=15552000" },
              ]
            : []),
        ],
      },
    ];
  },
};

export default nextConfig;
