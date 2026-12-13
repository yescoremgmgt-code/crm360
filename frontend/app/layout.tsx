import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import { AuthProvider } from "@/components/AuthProvider";
import { PwaSupport } from "@/components/PwaSupport";
import { THEME_BOOT_SCRIPT } from "@/components/Theme";
import { PWA_BOOT_SCRIPT } from "@/lib/pwaBoot";

import "./globals.css";

export const metadata: Metadata = {
  title: "Yes Print CRM 360",
  description: "Company Management & Task Accountability System",
  robots: { index: false, follow: false },
  applicationName: "Yes Print CRM 360",
  appleWebApp: { capable: true, title: "Yes Print CRM 360", statusBarStyle: "black-translucent" },
  icons: {
    icon: [{ url: "/favicon.ico?v=2" }, { url: "/icons/icon-192.png?v=2", sizes: "192x192", type: "image/png" }],
    apple: "/icons/apple-touch-icon.png?v=2",
  },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#0a1426",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_BOOT_SCRIPT }} />
        <script dangerouslySetInnerHTML={{ __html: PWA_BOOT_SCRIPT }} />
      </head>
      <body className="font-sans">
        <PwaSupport />
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
