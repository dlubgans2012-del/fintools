#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -n "${CAPITAL_ATLAS_ENV:-}" && -n "${VIRTUAL_ENV:-}" && -x "$VIRTUAL_ENV/bin/python" ]]; then
  atlas_python="$VIRTUAL_ENV/bin/python"
else
  atlas_python="$root/.venv/bin/python"
  if [[ "${1:-}" == install && ! -x "$atlas_python" ]]; then
    python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else "Требуется Python 3.12 или новее.")'
    python3 -m venv "$root/.venv"
  fi
fi

if [[ ! -x "$atlas_python" ]]; then
  printf '%s\n' 'Сначала выполните bash scripts/install.sh.' >&2
  exit 1
fi
exec "$atlas_python" "$root/scripts/local.py" "$@"
