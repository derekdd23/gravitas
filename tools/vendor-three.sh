#!/bin/sh
# Rebuilds app/static/vendor/three-<version>.min.js, a trimmed copy of three.js (MIT licence) holding only
# what app/static/car3d.js imports. Needs Node.js. The version comes from the import line in car3d.js:
# to update three.js, change the version there and run this script.
set -e
cd "$(dirname "$0")/.."
SRC=app/static/car3d.js
VERSION=$(sed -n "s/.*from '\.\/vendor\/three-\([0-9.]*\)\.min\.js'.*/\1/p" "$SRC")
NAMES=$(node -e "
  const s = require('fs').readFileSync('$SRC', 'utf8');
  const m = s.match(/import\s*\{([^}]*)\}\s*from '\.\/vendor\/three-/);
  console.log(m[1].split(',').map(x => x.trim()).filter(Boolean).join(' '));
")
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
(cd "$TMP" && npm init -y >/dev/null && npm install --silent --no-audit --no-fund "three@$VERSION" esbuild@0.25 >/dev/null)
ADDONS="OrbitControls:controls/OrbitControls.js RoomEnvironment:environments/RoomEnvironment.js RoundedBoxGeometry:geometries/RoundedBoxGeometry.js"
CORE=""
: > "$TMP/entry.js"
for n in $NAMES; do
  found=""
  for a in $ADDONS; do
    if [ "${a%%:*}" = "$n" ]; then echo "export { $n } from 'three/addons/${a#*:}';" >> "$TMP/entry.js"; found=1; fi
  done
  [ -z "$found" ] && CORE="$CORE${CORE:+, }$n"
done
echo "export { $CORE } from 'three';" >> "$TMP/entry.js"
mkdir -p app/static/vendor
rm -f app/static/vendor/three-*.min.js
OUT="app/static/vendor/three-$VERSION.min.js"
(cd "$TMP" && npx esbuild entry.js --bundle --format=esm --minify --legal-comments=none --outfile=out.js --log-level=warning)
{ echo "/* three.js $VERSION (https://threejs.org), MIT licence, Copyright 2010-2026 three.js authors. Trimmed for Gravitas by tools/vendor-three.sh. */"; cat "$TMP/out.js"; } > "$OUT"
echo "wrote $OUT ($(wc -c < "$OUT") bytes)"
