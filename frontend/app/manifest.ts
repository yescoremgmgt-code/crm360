import type { MetadataRoute } from "next";

// Makes Yes Print CRM 360 installable as a phone app ("Install app" / "Add to Home screen"),
// and is what the Android APK (Trusted Web Activity) is built from.
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: "Yes Print CRM 360",
    short_name: "Yes Print CRM",
    description: "YCE Industries task management & accountability",
    start_url: "/",
    scope: "/",
    display: "standalone",
    orientation: "portrait",
    background_color: "#981faa",
    theme_color: "#0a1426",
    categories: ["business", "productivity"],
    icons: [
      { src: "/icons/icon-192.png?v=2", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icons/icon-512.png?v=2", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icons/maskable-192.png?v=2", sizes: "192x192", type: "image/png", purpose: "maskable" },
      { src: "/icons/maskable-512.png?v=2", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
