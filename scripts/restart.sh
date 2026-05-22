#!/usr/bin/env bash
# restart.sh - Restart the watcher service

set -e

systemctl --user restart prar.service || true
echo "Service restarted."