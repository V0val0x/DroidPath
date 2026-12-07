# syntax=docker/dockerfile:1.7
FROM rust:1.90-bookworm AS build
WORKDIR /app
COPY . .
RUN cargo build --locked -p droidpath-relay --release

FROM debian:bookworm-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /app/target/release/droidpath-relay /usr/local/bin/droidpath-relay
EXPOSE 8787
USER nobody
ENTRYPOINT ["droidpath-relay"]
