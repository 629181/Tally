#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

NAME="${1:-Administrator}"
USERNAME="${2:-admin}"
PASSWORD="${3:-}"

if [[ -z "${PASSWORD}" ]]; then
    echo "Usage: ./create_admin.sh [name] [username] <password>"
    echo "Example: ./create_admin.sh Administrator admin StrongPassword123"
    exit 1
fi

npm run create-admin -- --name "${NAME}" --username "${USERNAME}" --password "${PASSWORD}"
