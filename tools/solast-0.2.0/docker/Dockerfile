# SolAST image for SmartBugs: base image pinned by digest, source pinned by commit (= tag v0.2.0 =
# npm @snovon/solast 0.2.0). npm ci installs the dependency versions of upstream's package-lock.json;
# apt packages are not checksum-pinned. Upstream's test suite runs during the build, so the image
# only exists if the pinned commit passes its own tests.
# No ENTRYPOINT: SmartBugs sets the entrypoint itself (config.yaml).
#
# Build (from this folder):
#   docker build --platform linux/amd64 -t smartbugs/solast:0.2.0 .

# node:20-bookworm-slim, multi-arch index digest as of 2026-10-16 (Node 20.20.2)
FROM node:20-bookworm-slim@sha256:2cf067cfed83d5ea958367df9f966191a942351a2df77d6f0193e162b5febfc0

ARG SOLAST_COMMIT=5575e7afca26ab9c202091c2d1d3e4da71a12e91

# git only to fetch the pinned commit; ca-certificates for the https clone and the npm registry
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN git clone https://github.com/Snovon/SolAST.git . && \
    git checkout ${SOLAST_COMMIT} && \
    npm ci --no-audit --no-fund && \
    npm run build && \
    node --test test/*.test.js && \
    npm prune --omit=dev --no-audit --no-fund && \
    npm cache clean --force && \
    rm -rf .git

# the wrapper calls node on this path; package.json stays, cli.js reads the version from it
ENV SOLAST_CLI=/app/dist/cli.js
