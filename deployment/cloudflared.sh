#!/bin/bash
set -eo pipefail

# Simple launcher for the cloudflared tunnel.
CLOUD_URL="http://localhost:5000"
LOG_FILE="/home/jmos0905/services/cloudflared/cloudflared.log"
URL_FILE="/home/jmos0905/services/cloudflared/latest_tunnel.url"

mkdir -p "$(dirname "${LOG_FILE}")"
touch "${LOG_FILE}"
mkdir -p "$(dirname "${URL_FILE}")"
touch "${URL_FILE}"

/usr/local/bin/cloudflared tunnel --no-autoupdate --url "${CLOUD_URL}" 2>&1 \
  | tee -a "${LOG_FILE}" \
  | {
      while IFS= read -r line; do
        printf "%s\n" "${line}"
        if [[ "${line}" =~ https://[a-zA-Z0-9-]+\.trycloudflare\.com ]]; then
          echo "${BASH_REMATCH[0]}" > "${URL_FILE}"
        fi
      done
    }
