# Ollama without its GPU libraries, which take several GB and are no use in a plain container.
# With an NVIDIA card on Linux, use the official ollama/ollama image instead.
FROM debian:bookworm-slim AS download
ARG OLLAMA_VERSION=0.40.26
ARG TARGETARCH
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl zstd
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN mkdir /out && curl -fsSL "https://github.com/ollama/ollama/releases/download/v${OLLAMA_VERSION}/ollama-linux-${TARGETARCH}.tar.zst" \
    | tar --zstd -x -C /out --exclude='*cuda*' --exclude='*vulkan*' --exclude='*mlx*' --exclude='*rocm*'

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates libgomp1 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=download /out /usr
ENV OLLAMA_HOST=0.0.0.0:11434
EXPOSE 11434
ENTRYPOINT ["ollama"]
CMD ["serve"]
