#!/usr/bin/env bash
# Build the example from committed sources without touching the working copy.
set -euo pipefail

if [[ $# != 2 || ! $1 =~ ^[0-9a-f]{40}$ || -e $2 || -L $2 ]]; then
  echo "Usage: bash scripts/build_reading_list.sh FULL_COMMIT_SHA NEW_OUTPUT_DIR" >&2
  exit 2
fi
revision=$1
output=$2
root=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$root/build"
work=$(mktemp -d "$root/build/reading-list.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT

test "$(git -C "$root" rev-parse --verify "$revision^{commit}")" = "$revision"
git -C "$root" archive "$revision" examples/reading-list scripts/build-constraints.txt |
  tar -xf - -C "$work"
(
  cd "$work/examples/reading-list"
  test "pnpm@$(pnpm --version)" = "$(node -p 'require("./package.json").packageManager')"
  pnpm install --frozen-lockfile
  pnpm build
  uv build --no-sources --python 3.14.7 --wheel --no-create-gitignore \
    --build-constraints "$work/scripts/build-constraints.txt" --require-hashes \
    --out-dir "$work/example"
  unzip -p "$work/example/"*.whl reading_list/list.html | cmp - build/list.html
)
mkdir -p "$(dirname "$output")"
mkdir "$output"
cp "$work/example/"*.whl "$output/"
printf 'Reading List source commit %s\n' "$revision"
(cd "$output" && shasum -a 256 -- *.whl)
