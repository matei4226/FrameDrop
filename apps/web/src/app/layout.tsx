import type { Metadata, Viewport } from "next";
import "./globals.css";
import { Big_Shoulders, Geist, Martian_Mono } from "next/font/google";
import GlassDefs from "@/components/GlassDefs";

const display = Big_Shoulders({ subsets: ["latin", "latin-ext"], weight: ["700", "800", "900"], variable: "--f-display", display: "swap" });
const sans = Geist({ subsets: ["latin", "latin-ext"], variable: "--f-body", display: "swap" });
const mono = Martian_Mono({ subsets: ["latin", "latin-ext"], variable: "--f-mono", display: "swap" });

const TITLE = "FrameDrop: the second the stream lost it, cut for 9:16";
const DESC =
  "FrameDrop reads chat, audio, transcript and crowd to find the peak of a livestream, then cuts ranked 9:16 clips with hooks. One click to MP4, and every clip shows why it was chosen.";

export const metadata: Metadata = {
  metadataBase: new URL("https://framedrop.online"),
  title: TITLE,
  description: DESC,
  manifest: "/manifest.webmanifest",
  icons: { icon: [{ url: "/icon.svg", type: "image/svg+xml" }, { url: "/favicon.ico", sizes: "any" }], apple: "/apple-icon.png" },
  openGraph: { title: TITLE, description: DESC, url: "https://framedrop.online", images: [{ url: "/og.png", width: 1200, height: 630 }], siteName: "FrameDrop", type: "website" },
  twitter: { card: "summary_large_image", title: TITLE, description: DESC, images: ["/og.png"] },
};

export const viewport: Viewport = { themeColor: "#000000", colorScheme: "dark" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${display.variable} ${sans.variable} ${mono.variable}`}>
      <body className="min-h-screen bg-void font-sans antialiased">
        <GlassDefs />
        {children}
        <div className="grain" aria-hidden="true" />
      </body>
    </html>
  );
}
