#!/usr/bin/env bash
# logs.sh - Show service logs (follow mode)

journalctl --user -u prar.service --no-pager -f