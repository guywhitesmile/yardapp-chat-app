#!/usr/bin/env bash
# Builds clean publish trees for GitHub (no git history, no credentials, no test results or uploads), then scans them.
#   scripts/build_github_publish.sh OUTDIR
set -euo pipefail
OUT=${1:?outdir}
rm -rf "$OUT" && mkdir -p "$OUT/yardapp" "$OUT/yardapp-intelligence-testing"
EXC=(--exclude '.env' --exclude '.env.*' --exclude 'node_modules' --exclude '__pycache__' --exclude '.pytest_cache' --exclude 'build'
     --exclude 'uploads' --exclude 'public/dl' --exclude 'test_credentials.md' --exclude '*.log')
rsync -a "${EXC[@]}" /app/backend "/app/frontend" /app/scripts "$OUT/yardapp/"
mkdir -p "$OUT/yardapp/docs" && rsync -a "${EXC[@]}" /app/memory/ "$OUT/yardapp/docs/memory/"
rsync -a /app/ci/yardapp/ "$OUT/yardapp/"
for f in backend/.env frontend/.env; do
  [ -f "/app/$f" ] && sed -E 's/=.*/=/' "/app/$f" > "$OUT/yardapp/$f.example"
done
rsync -a /app/ci/yardapp-intelligence-testing/ "$OUT/yardapp-intelligence-testing/"
for k in PREVIEW_AUTO_LOGIN_EMAIL ADMIN_EMAIL; do  # personal addresses never leave Emergent
  v=$(grep -E "^$k=" /app/backend/.env | cut -d= -f2- | tr -d '"' || true)
  if [ -n "$v" ]; then grep -rIl --null -F "$v" "$OUT" | xargs -0 -r sed -i "s/$(printf '%s' "$v" | sed 's/[.[\*^$/]/\\&/g')/owner@redacted.invalid/g" || true; fi
done
cat > "$OUT/yardapp/.gitignore" <<'EOF'
.env
node_modules/
__pycache__/
build/
EOF
if grep -rIlE "sk-emergent-[A-Za-z0-9]{6,}|sk-ant-[A-Za-z0-9_-]{10,}|sk_(live|test)_[A-Za-z0-9]{10,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY" "$OUT"; then
  echo "SECRET PATTERN FOUND: not publishing"; exit 3
fi
echo "clean: $(find "$OUT/yardapp" -type f | wc -l) app files, $(find "$OUT/yardapp-intelligence-testing" -type f | wc -l) testing files"
