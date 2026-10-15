# EVMLiSA image for SmartBugs: base image pinned by digest and source pinned by commit;
# apt packages and the Gradle/Maven downloads during the build are not checksum-pinned.
# Differences to upstream's Dockerfile (evm-lisa/Dockerfile):
#  - base image pinned by digest instead of the moving tag 11-jdk-jammy
#  - sources fetched at a fixed commit instead of COPYing a local checkout
#  - no ENTRYPOINT: SmartBugs sets the entrypoint itself (config.yaml)
#
# Build (from this folder):
#   docker build --platform linux/amd64 -t smartbugs/evmlisa:44ae6dd .

# eclipse-temurin:11-jdk-jammy, multi-arch index digest as of 2026-10-03
FROM eclipse-temurin:11-jdk-jammy@sha256:0ab919c546b23b2da000376778ce947596d1f92d18a32fd69342743bd0e1e431

ARG GRADLE_VERSION=8.0
ARG EVMLISA_COMMIT=44ae6dde995c9fb8f4a94932d26d07b11066525f

# Gradle is needed only to build the jar. Same version as upstream.
RUN apt-get update && apt-get install -y --no-install-recommends wget unzip git ca-certificates && \
    wget -q https://services.gradle.org/distributions/gradle-${GRADLE_VERSION}-bin.zip && \
    mkdir /opt/gradle && unzip -q -d /opt/gradle gradle-${GRADLE_VERSION}-bin.zip && \
    rm gradle-${GRADLE_VERSION}-bin.zip && \
    ln -s /opt/gradle/gradle-${GRADLE_VERSION}/bin/gradle /usr/bin/gradle && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN git clone https://github.com/lisa-analyzer/evm-lisa.git . && \
    git checkout ${EVMLISA_COMMIT} && \
    gradle assemble --no-daemon && \
    rm -rf /root/.gradle .git

# fat jar produced by the shadow plugin
ENV EVMLISA_JAR=/app/build/libs/evm-lisa-all.jar
