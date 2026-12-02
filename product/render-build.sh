#!/usr/bin/env bash
# Build de Render (rootDir: product). Instala el backend y compila la Mini App en frontend/dist,
# que FastAPI sirve en /app. Si el runtime de Python no trae Node/npm, descarga un Node portable
# (oficial de nodejs.org) solo para este build: no queda en la imagen que corre el servicio.
set -euo pipefail

echo "==> Backend: dependencias de Python"
pip install --upgrade pip
pip install -r backend/requirements.txt

if ! command -v npm >/dev/null 2>&1; then
  NODE_VERSION="${NODE_VERSION:-22.16.0}"
  echo "==> npm no está disponible: descargando Node ${NODE_VERSION} portable"
  curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-x64.tar.xz" -o /tmp/node.tar.xz
  mkdir -p /tmp/node
  tar -xJf /tmp/node.tar.xz -C /tmp/node --strip-components=1
  export PATH="/tmp/node/bin:${PATH}"
fi
echo "==> Node $(node -v) / npm $(npm -v)"

echo "==> Frontend: compilando la Mini App"
cd frontend
npm ci --no-audit --no-fund
npm run build
test -f dist/index.html
echo "==> Listo: frontend/dist generado"
