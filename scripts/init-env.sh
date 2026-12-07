#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

if [[ -f .env ]]; then
  echo ".env already exists; not overwriting."
  exit 0
fi

gen_secret() {
  python3 -c "import secrets; print(secrets.token_urlsafe(32))"
}

ADMIN_KEY="$(gen_secret)"
DEDUP_SECRET="$(gen_secret)"
TOKEN_SECRET="$(gen_secret)"

cat > .env <<EOF
BASE_PATH=/surveys
SITE_NAME=Status: Curious
PORT=3777
# Container user/group id. Match the owner of ./data so the container can write the database
APP_UID=$(id -u)
APP_GID=$(id -g)

ADMIN_USERNAME=admin-surveys
ADMIN_API_KEY=${ADMIN_KEY}
DEDUP_HMAC_SECRET=${DEDUP_SECRET}
FORM_TOKEN_SECRET=${TOKEN_SECRET}

# cloudflare | reverse_proxy | direct (see docs/GETTING_STARTED.md)
PROXY_MODE=direct
TRUSTED_PROXY_IPS=127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16

MAX_REQUEST_BODY_BYTES=65536
RATE_LIMIT_SUBMIT_PER_MIN=10
RATE_LIMIT_SUBMIT_PER_HOUR=40
RATE_LIMIT_API_PER_MIN=120
RATE_LIMIT_AUTH_FAIL_PER_MIN=10
SOFT_DUPLICATE_THRESHOLD=2
MIN_FORM_FILL_SECONDS=2
MAX_FORM_TOKEN_AGE_SECONDS=14400
COOKIE_SECURE=auto
EOF

chmod 600 .env
mkdir -p data
echo "Generated .env with strong random secrets (chmod 600)."
