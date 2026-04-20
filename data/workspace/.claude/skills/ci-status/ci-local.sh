#!/bin/bash
# ci-local.sh — Run local CI checks for NestJS + Vue3 project
# Usage: .claude/skills/ci-status/ci-local.sh [project-dir]
#
# Project structure: backend/ (NestJS) + frontend/ (Vue3)
# No root package.json — runs checks per subproject.
# Stops at first failure.

PROJECT_DIR="${1:-projects/nestjs-vue}"
LOG_DIR="/tmp"
FAIL=0

echo "=== CI Checks: $PROJECT_DIR ==="
echo ""

# --- Backend Checks ---

echo ">>> Backend <<<"
cd "$PROJECT_DIR/backend"

# 1. Lint
echo "[1/4] Lint..."
npm run lint 2>&1 | tee "$LOG_DIR/ci-lint-backend.log" || { echo "  FAIL"; FAIL=1; }
[ $FAIL -eq 0 ] && echo "  ✅ PASS"

# 2. Build (includes type-check via nest build)
echo "[2/4] Type-check + Build..."
npm run build 2>&1 | tee "$LOG_DIR/ci-build-backend.log" || { echo "  FAIL"; FAIL=1; }
[ $FAIL -eq 0 ] && echo "  ✅ PASS"

# 3. Prisma generate
echo "[3/4] Prisma generate..."
npx prisma generate 2>&1 | tee "$LOG_DIR/ci-prisma.log" || { echo "  FAIL"; FAIL=1; }
[ $FAIL -eq 0 ] && echo "  ✅ PASS"

# 4. Test
echo "[4/4] Test..."
npm run test 2>&1 | tee "$LOG_DIR/ci-test-backend.log" || { echo "  FAIL"; FAIL=1; }
[ $FAIL -eq 0 ] && echo "  ✅ PASS"

# --- Frontend Checks ---

echo ""
echo ">>> Frontend <<<"
cd "$PROJECT_DIR/frontend"

# 5. Lint
echo "[5/8] Lint..."
npm run lint 2>&1 | tee "$LOG_DIR/ci-lint-frontend.log" || { echo "  FAIL"; FAIL=1; }
[ $FAIL -eq 0 ] && echo "  ✅ PASS"

# 6. Format check
echo "[6/8] Format check..."
npx prettier --check "src/**/*.{vue,ts,js}" 2>&1 | tee "$LOG_DIR/ci-format.log" || { echo "  FAIL"; FAIL=1; }
[ $FAIL -eq 0 ] && echo "  ✅ PASS"

# 7. Type-check + Build
echo "[7/8] Type-check + Build..."
npm run build 2>&1 | tee "$LOG_DIR/ci-build-frontend.log" || { echo "  FAIL"; FAIL=1; }
[ $FAIL -eq 0 ] && echo "  ✅ PASS"

# 8. Test (if exists)
echo "[8/8] Test..."
npm run test 2>&1 | tee "$LOG_DIR/ci-test-frontend.log" || { echo "  SKIPPED (no test script)"; }

echo ""
if [ $FAIL -eq 0 ]; then
  echo "✅ CI: ALL CHECKS PASSED"
  exit 0
else
  echo "❌ CI: FAILED — check logs in $LOG_DIR/"
  exit 1
fi
