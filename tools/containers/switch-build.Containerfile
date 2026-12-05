# Game build for Switch: the host tools image (clang 20, Debian trixie: it can run the host
# rexglue code generator, which the CMake build calls) plus devkitA64 and libnx copied from the
# official devkitPro image (its binaries are built for older glibc and run here as well).
FROM docker.io/devkitpro/devkita64:latest AS dkp

FROM localhost/fm4-host-tools:latest
COPY --from=dkp /opt/devkitpro /opt/devkitpro
ENV DEVKITPRO=/opt/devkitpro
RUN apt-get update && apt-get install -y --no-install-recommends glslang-tools ccache \
    && rm -rf /var/lib/apt/lists/*
