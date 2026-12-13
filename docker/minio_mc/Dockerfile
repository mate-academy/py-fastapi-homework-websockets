FROM alpine:latest

RUN apk add --no-cache curl dos2unix && \
    curl -fsSL https://dl.min.io/aistor/mc/release/linux-amd64/mc -o /usr/local/bin/mc && \
    chmod +x /usr/local/bin/mc && \
    mkdir -p /commands

COPY commands/setup_minio.sh /commands/setup_minio.sh
RUN dos2unix /commands/setup_minio.sh && chmod +x /commands/setup_minio.sh