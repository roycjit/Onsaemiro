#!/usr/bin/env sh
# SPDX-License-Identifier: Apache-2.0
# One-command setup for a fresh Onsaemiro Base checkout.
# Run from the prototype/ folder:  sh scripts/bootstrap.sh
# Optional env: PYTHON=python3.12  SKIP_VOICES=1  SKIP_DEMO=1
set -eu

cd "$(dirname "$0")/.."
PYTHON="${PYTHON:-python3}"

if ! "$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "Onsaemiro needs Python 3.11 or newer (set PYTHON=python3.12 to choose one)." >&2
  exit 1
fi

if [ ! -x .venv/bin/python ]; then
  echo "Creating the Python environment…"
  "$PYTHON" -m venv .venv
fi
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt
echo "Python dependencies installed."

# onsaemiro.yaml + a generated access token (never overwrite an existing file).
if [ ! -f onsaemiro.yaml ]; then
  cp onsaemiro.example.yaml onsaemiro.yaml
  TOKEN="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(24))')"
  "$PYTHON" - "$TOKEN" <<'PY'
import sys
from pathlib import Path
token = sys.argv[1]
path = Path("onsaemiro.yaml")
text = path.read_text(encoding="utf-8")
path.write_text(text.replace("token: change-me", f"token: {token}", 1), encoding="utf-8")
print("Generated an access token and wrote it to onsaemiro.yaml.")
PY
  chmod 600 onsaemiro.yaml 2>/dev/null || true
else
  echo "onsaemiro.yaml already exists; leaving it untouched."
fi

# Speech voices (optional, about 200 MB). Skip with SKIP_VOICES=1.
if [ "${SKIP_VOICES:-0}" != "1" ] && [ ! -f voices/en_US-lessac-medium.onnx ]; then
  echo "Downloading speech voices…"
  .venv/bin/python -m piper_tts.download_voices --download-dir voices \
    en_US-lessac-medium de_DE-thorsten-medium \
    || echo "Voice download failed; retry later (see onsaemiro.example.yaml)."
fi

# HTTPS certificates for the phone app (keeps an existing CA).
if [ ! -f certs/base.pem ]; then
  echo "Making HTTPS certificates…"
  LAN_IP="$(.venv/bin/python - <<'PY' 2>/dev/null || true
from onsaemiro.__main__ import detect_lan_ip
print(detect_lan_ip() or "")
PY
)"
  if [ -n "$LAN_IP" ]; then
    .venv/bin/python scripts/make_certs.py "$LAN_IP" || .venv/bin/python scripts/make_certs.py
  else
    .venv/bin/python scripts/make_certs.py || true
  fi
fi

# Synthetic demo Library (skip with SKIP_DEMO=1). Existing Libraries are left alone.
if [ "${SKIP_DEMO:-0}" != "1" ]; then
  LIBRARY_DIR="$(.venv/bin/python - <<'PY'
from pathlib import Path
import yaml

raw = yaml.safe_load(Path("onsaemiro.yaml").read_text(encoding="utf-8")) or {}
value = raw.get("library_dir") or "~/Documents/Onsaemiro Library"
print(Path(str(value)).expanduser())
PY
)"
  LIBRARY_DIR="${LIBRARY_DIR:-$HOME/Documents/Onsaemiro Library}"
  if .venv/bin/python -m onsaemiro.demo "$LIBRARY_DIR"; then
    echo "Seeded the synthetic demo Library at $LIBRARY_DIR."
    echo 'See the "see it work" steps in README.md to explore it in five minutes.'
  else
    echo "Demo Library not seeded (already has content?). See the \"see it work\" steps in README.md."
  fi
fi

cat <<'EOF'

Onsaemiro Base is set up. Next steps:
  1. Start a local model server (Ollama is the default):
       brew install ollama && ollama serve
       ollama pull qwen3.5:9b
  2. Trust the home certificate on this Mac (needed for the phone app):
       security add-trusted-cert -r trustRoot -k ~/Library/Keychains/login.keychain-db certs/onsaemiro-ca.pem
  3. Set tls_cert: certs/base.pem and tls_key: certs/base-key.pem in onsaemiro.yaml
     (or leave both empty for http://127.0.0.1 only).
  4. Start the Base:
       .venv/bin/python -m onsaemiro onsaemiro.yaml
  5. Open https://127.0.0.1:8765/ (your access token is in onsaemiro.yaml).
EOF
