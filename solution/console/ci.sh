#!/usr/bin/env sh
# CI-style check of the console: clean install from the lock file, type check, production build, backend tests.
# Run from the repository root:  sh solution/console/ci.sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
python=${PYTHON:-"$here/../../.venv/Scripts/python"}
[ -x "$python" ] || [ -x "$python.exe" ] || python=python
cd "$here/web"
npm ci --no-audit --no-fund --ignore-scripts
npm run typecheck
npm run build
if grep -rqE "fonts\.googleapis|fonts\.gstatic|s81c\.com|unpkg\.com|cdn\.jsdelivr" dist; then
  echo "the build links an external resource" >&2
  exit 1
fi
cd "$here/../.."
"$python" -m pytest solution/tests/test_console.py -q -p no:cacheprovider
echo "console CI: OK"
