# syntax=docker/dockerfile:1

# ---- Stage 1: build the web UI (npm install is disk-heavy) ----
FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# ---- Stage 2: build the Rust API (compile is CPU-heavy) ----
FROM rust:1-bookworm AS api
WORKDIR /app

# Build dependencies in their own layer first. With a warm BuildKit cache,
# a code change skips this layer entirely and only recompiles our crate.
COPY api/Cargo.toml api/Cargo.lock ./
RUN mkdir src \
    && echo "fn main() {}" > src/main.rs \
    && cargo build --release --locked \
    && rm -rf src

COPY api/src ./src
RUN touch src/main.rs && cargo build --release --locked

# ---- Stage 3: small runtime image ----
FROM debian:bookworm-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=api /app/target/release/s3-browser /usr/local/bin/s3-browser
COPY --from=web /web/dist /srv/static
ENV STATIC_DIR=/srv/static \
    PORT=8080
EXPOSE 8080
USER 65532:65532
ENTRYPOINT ["/usr/local/bin/s3-browser"]
