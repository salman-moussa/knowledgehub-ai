# syntax=docker/dockerfile:1
ARG NODE_VERSION=24

# ---- build stage: compile the React app to static files ----
FROM node:${NODE_VERSION}-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY frontend/ ./
# Vite fixes this value at build time; Compose passes https://<SITE_DOMAIN> (same origin as the UI)
ARG VITE_API_BASE_URL
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
RUN npm run build

# ---- runtime stage: Caddy serves /srv; the Caddyfile is mounted from deploy/ ----
FROM caddy:2-alpine AS runtime
COPY --from=build /app/dist /srv
