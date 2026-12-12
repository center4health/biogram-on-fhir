#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
RUN_SCRIPT="$SCRIPT_DIR/run.sh"
CRON_JOB="0 0 * * * $RUN_SCRIPT"

chmod +x "$RUN_SCRIPT"

# Add to crontab if not already present
{ crontab -l 2>/dev/null | grep -v "$RUN_SCRIPT" || true; echo "$CRON_JOB"; } | crontab -

echo "Cron job installed: $CRON_JOB"
