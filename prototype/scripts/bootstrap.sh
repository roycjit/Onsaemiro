#!/usr/bin/env sh
# SPDX-License-Identifier: Apache-2.0
# One-command setup for a fresh Companion Base checkout.
# Run from the prototype/ folder:  sh scripts/bootstrap.sh
# Optional env: PYTHON=python3.12  SKIP_VOICES=1
set -eu

cd "$(dirname "$0")/.."
PYTHON="${PYTHON:-python3}"

if ! "$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "Companion needs Python 3.11 or newer (set PYTHON=python3.12 to choose one)." >&2
  exit 1
fi

if [ ! -x .venv/bin/python ]; then
  echo "Creating the Python environment…"
  "$PYTHON" -m venv .venv
fi
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt
echo "Python dependencies installed."

# companion.yaml + a generated access token (never overwrite an existing file).
if [ ! -f companion.yaml ]; then
  cp companion.example.yaml companion.yaml
  TOKEN="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(24))')"
  "$PYTHON" - "$TOKEN" <<'PY'
import sys
from pathlib import Path
token = sys.argv[1]
path = Path("companion.yaml")
text = path.read_text(encoding="utf-8")
path.write_text(text.replace("token: change-me", f"token: {token}", 1), encoding="utf-8")
print("Generated an access token and wrote it to companion.yaml.")
PY
  chmod 600 companion.yaml 2>/dev/null || true
else
  echo "companion.yaml already exists; leaving it untouched."
fi

# Speech voices (optional, about 200 MB). Skip with SKIP_VOICES=1.
if [ "${SKIP_VOICES:-0}" != "1" ] && [ ! -f voices/en_US-lessac-medium.onnx ]; then
  echo "Downloading speech voices…"
  .venv/bin/python -m piper_tts.download_voices --download-dir voices \
    en_US-lessac-medium de_DE-thorsten-medium \
    || echo "Voice download failed; retry later (see companion.example.yaml)."
fi

# HTTPS certificates for the phone app (keeps an existing CA).
if [ ! -f certs/base.pem ]; then
  echo "Making HTTPS certificates…"
  LAN_IP="$(.venv/bin/python - <<'PY' 2>/dev/null || true
from companion.__main__ import detect_lan_ip
print(detect_lan_ip() or "")
PY
)"
  if [ -n "$LAN_IP" ]; then
    .venv/bin/python scripts/make_certs.py "$LAN_IP" || .venv/bin/python scripts/make_certs.py
  else
    .venv/bin/python scripts/make_certs.py || true
  fi
fi

cat <<'EOF'

Companion Base is set up. Next steps:
  1. Start a local model server (Ollama is the default):
       brew install ollama && ollama serve
       ollama pull qwen3.5:9b
  2. Trust the home certificate on this Mac (needed for the phone app):
       security add-trusted-cert -r trustRoot -k ~/Library/Keychains/login.keychain-db certs/companion-ca.pem
  3. Set tls_cert: certs/base.pem and tls_key: certs/base-key.pem in companion.yaml
     (or leave both empty for http://127.0.0.1 only).
  4. Start the Base:
       .venv/bin/python -m companion companion.yaml
  5. Open https://127.0.0.1:8765/ (your access token is in companion.yaml).
EOF
