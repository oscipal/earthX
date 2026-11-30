# The static files of the frontend, for the proxy of M6-04 (M6-03 PR 2; docs/plans/m6/m6-03-produktions-compose.md
# §1.2). Built from this directory: `docker build frontend`.
#
# Stage `build` installs the locked dependencies (`npm ci`) and runs `vite build`. The type check (`tsc -b`) stays in
# CI: its test files import fixtures from backend/, which are outside this build context. The final stage is
# `FROM scratch` with only `dist/` under /srv: no server, no shell, nothing to start. The proxy takes the files with
# `COPY --from` or mounts the image. Every call of the app is relative (vite.config.ts, no `base`), so the same files
# work behind any origin that passes the paths of vite.config.ts on to api and tiler.
#
# Node 22 as in CI (`NODE_VERSION`) and within `engines` of package.json. The digest is the multi-arch index; it is
# renewed in a PR of its own, like the base of backend/Dockerfile.
FROM node:22.23.5-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS build

WORKDIR /app

# The lock file alone first: a change of the source reuses the layer of the dependencies.
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY . .
RUN npx --no-install vite build

FROM scratch
COPY --from=build /app/dist /srv
