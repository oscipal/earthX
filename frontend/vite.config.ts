import react from '@vitejs/plugin-react'
import type { Plugin } from 'vite'
import { defineConfig } from 'vitest/config'

// The dev server proxies /stac to the earthx STAC API so the frontend can use
// same-origin relative URLs (no CORS). Override the backend target via
// VITE_API_PROXY if needed. /collections goes to the `tiler` process instead
// (a separate process/port, architekturplan.md 3.2) — its tile and statistics
// routes are rooted at /collections/{dataset}/items/{item}/... (adr/0006).
// Override with VITE_TILER_PROXY. /coverage (M2-05b), /aoi (M3-06a/b) and
// /geocode (M3-07a/b) all sit on the `api` process's base app, outside /stac,
// so they share apiTarget, and so does the job API under /processing (M4-08b,
// M4-13b K8).
const apiTarget = process.env.VITE_API_PROXY ?? 'http://localhost:8000'
const tilerTarget = process.env.VITE_TILER_PROXY ?? 'http://localhost:8001'

// `index.html` holds the actions the proxy renders in production (deploy/proxy/Caddyfile). The dev server renders the one
// action it knows the way the proxy does, with the name from EARTHX_PUBLIC_NAME or, without it, the internal one.
const NAME_ACTION = /\{\{ env `EARTHX_PUBLIC_NAME` \| html \}\}/g
const escapeHtml = (text: string): string =>
  text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&#34;').replace(/'/g, '&#39;')
const devName: Plugin = {
  name: 'earthx-dev-public-name',
  apply: 'serve',
  transformIndexHtml: (html) => html.replace(NAME_ACTION, escapeHtml(process.env.EARTHX_PUBLIC_NAME || 'EarthX')),
}

export default defineConfig({
  plugins: [react(), devName],
  server: {
    port: 5173,
    proxy: {
      '/stac': { target: apiTarget, changeOrigin: true },
      '/coverage': { target: apiTarget, changeOrigin: true },
      '/aoi': { target: apiTarget, changeOrigin: true },
      '/geocode': { target: apiTarget, changeOrigin: true },
      // M5-40: the categories and regions the filters of the Data catalogue offer.
      '/catalogue': { target: apiTarget, changeOrigin: true },
      // A3: the tiles and legend of a listed entry's map image, passed on by `api`.
      '/listed': { target: apiTarget, changeOrigin: true },
      // A21a: the tiles of the boundary sets of the statistics map, from `api`.
      '/boundaries': { target: apiTarget, changeOrigin: true },
      '/processing': { target: apiTarget, changeOrigin: true },
      // M6-18: the account and with it the stage of the platform; `api` answers 404 without accounts.
      '/account': { target: apiTarget, changeOrigin: true },
      // M5-45: the users' keys at their account; `api` answers 404 without accounts or the instance key.
      '/keys': { target: apiTarget, changeOrigin: true },
      // M5-47: the tiles of datasets read with the user's own key; `api` signs every read with it, the tiler never sees one.
      '/keyed': { target: apiTarget, changeOrigin: true },
      // M5-25: a page with JSON-LD per dataset, the sitemap and robots.txt, for search engines.
      '/datasets': { target: apiTarget, changeOrigin: true },
      '/sitemap.xml': { target: apiTarget, changeOrigin: true },
      '/sitemaps': { target: apiTarget, changeOrigin: true },
      '/robots.txt': { target: apiTarget, changeOrigin: true },
      '/collections': { target: tilerTarget, changeOrigin: true },
      // The tiles of a finished job (M4-13c-5): read by the tiler from the object store.
      '/results': { target: tilerTarget, changeOrigin: true },
      // The colormaps the tiles take, for the field "Colormap" and its list (UI-03d).
      '/colormaps': { target: tilerTarget, changeOrigin: true },
      // A14b: the tiles and TileJSON of a listed entry's raster file, read by the tiler.
      '/rasters': { target: tilerTarget, changeOrigin: true },
    },
  },
  test: {
    // `.tsx` as well since M2-10: the hint below a dataset's lowest released
    // level was invisible not because its rule was wrong but because it was
    // mounted inside a panel that slides away, and only rendering a component
    // catches that.
    include: ['src/**/*.test.{ts,tsx}'],
    // `mapStyles.test.ts` and `tokens.test.ts` read `index.css` and `tokens.css`
    // as text (`?raw`) to check the theme tokens; without this vitest hands
    // every stylesheet back empty.
    css: { include: [/(?:index|tokens)\.css/] },
  },
})
