#!/bin/sh

set -e

echo "Configuring MinIO Client..."
mc alias set minio http://"$MINIO_HOST":"$MINIO_PORT" "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD"

echo "Ensuring bucket '$MINIO_STORAGE' exists..."
mc mb --ignore-existing "minio/$MINIO_STORAGE"

echo "Setting bucket policy to public..."
mc anonymous set download minio/"$MINIO_STORAGE"

echo "Getting policy info..."
mc anonymous get minio/"$MINIO_STORAGE"

echo "MinIO configuration completed!"
