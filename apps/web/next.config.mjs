/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // NEXT_DIST lets a candidate build go to a side folder so the live server on :3000 is never disturbed.
  distDir: process.env.NEXT_DIST || ".next",
  poweredByHeader: false,
  // Proxy streams video with Content-Length/Content-Range; never gzip those bodies.
  compress: false,
  images: { unoptimized: true },
};
export default nextConfig;
