#!/usr/bin/env bash
# stop.sh - Stop the watcher service

set -e

echo "Stopping service..."
systemctl --user stop prar.service
echo "Service stopped."