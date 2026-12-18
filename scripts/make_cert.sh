#!/usr/bin/env bash
# Creates the HTTPS certificate Dhana needs so browsers allow the microphone (Linux).
#   ./scripts/make_cert.sh            create/refresh the certificate (run again if this PC's IP changes)
#   ./scripts/make_cert.sh --install  also trust Dhana's certificate authority on THIS PC (asks for your sudo password)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TOOLS="$ROOT/tools"; CERTS="$ROOT/certs"
export CAROOT="$CERTS/ca"   # keep the CA inside the project
mkdir -p "$TOOLS" "$CERTS" "$CAROOT"

if command -v mkcert >/dev/null 2>&1; then
  MKCERT="$(command -v mkcert)"
else
  MKCERT="$TOOLS/mkcert"
  if [ ! -x "$MKCERT" ]; then
    case "$(uname -m)" in
      x86_64|amd64) ARCH=amd64 ;;
      aarch64|arm64) ARCH=arm64 ;;
      armv7l) ARCH=arm ;;
      *) echo "Unknown CPU $(uname -m): install mkcert yourself (e.g. sudo apt install mkcert)"; exit 1 ;;
    esac
    echo "Downloading mkcert v1.4.4 ($ARCH) ..."
    curl -fL -o "$MKCERT" "https://github.com/FiloSottile/mkcert/releases/download/v1.4.4/mkcert-v1.4.4-linux-$ARCH"
    chmod +x "$MKCERT"
  fi
fi

HOST="$(hostname)"
IPS="$(hostname -I 2>/dev/null || true)"
NAMES=(localhost 127.0.0.1 ::1 "$HOST" "$HOST.local")
for ip in $IPS; do
  case "$ip" in 127.*|169.254.*|fe80:*) ;; *) NAMES+=("$ip") ;; esac
done

if [ "${1:-}" = "--install" ]; then "$MKCERT" -install; fi
"$MKCERT" -cert-file "$CERTS/dhana.pem" -key-file "$CERTS/dhana-key.pem" "${NAMES[@]}"

echo
echo "Certificate created for: ${NAMES[*]}"
echo "CA file for phones / other PCs: $CAROOT/rootCA.pem"
if [ "${1:-}" != "--install" ]; then echo "To trust it on this PC too, run:  ./scripts/make_cert.sh --install"; fi
