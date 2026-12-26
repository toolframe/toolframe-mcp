#!/usr/bin/env bash
# Validate exactly the two public archives and the separate Reading List fixture.
set -euo pipefail

if [[ $# != 1 || -e $1 || -L $1 ]]; then
  echo "Usage: bash scripts/validate.sh NEW_OUTPUT_DIR" >&2
  exit 2
fi
mkdir -p "$(dirname "$1")"
output=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
unset VIRTUAL_ENV PYTHONHOME PYTHONPATH
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export UV_DEFAULT_INDEX=https://pypi.org/simple
mkdir -p build
work=$(mktemp -d "$root/build/validate.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT

python_request=3.14.7
constraints=(--constraint "$work/locked.txt")
if [[ "$(uname -s)-$(uname -m)" == Darwin-x86_64 ]]; then
  if [[ ! -d ${TOOLFRAME_WHEELHOUSE:-} ]]; then
    echo "Set TOOLFRAME_WHEELHOUSE to the Intel companion wheel directory" >&2
    exit 2
  fi
  python_request=cpython-3.14.7-macos-x86_64-none
  constraints+=(--constraint scripts/intel-companion.txt --only-binary cryptography
    --find-links "$TOOLFRAME_WHEELHOUSE")
fi

uvx prek==0.5.5 run ruff-check ruff-format --all-files --show-diff-on-failure
uv export --locked --no-sources --no-emit-project --format requirements.txt > "$work/locked.txt"
# uv builds a wheel from the sdist. A second independent build must match both.
for target in dist rebuild; do
  uv build --no-sources --python "$python_request" --no-create-gitignore \
    --build-constraints scripts/build-constraints.txt --require-hashes \
    --out-dir "$work/$target"
done
diff -r "$work/dist" "$work/rebuild"
bash scripts/build_reading_list.sh "$(git rev-parse HEAD)" "$work/example"

check_install() {
  local name=$1 project=$2 archive=$3 python="$work/$1/bin/python"
  test "$#" -eq 3
  uv venv --python "$python_request" "$work/$name"
  uv pip install --python "$python" --no-sources "${constraints[@]}" \
    --build-constraints scripts/build-constraints.txt "$archive"
  uv pip check --python "$python"
  (cd "$work" && "$python" -I "$root/scripts/check_installed.py" "$project" "$archive")
}
check_install wheel "$root" "$work/dist/"*.whl
check_install sdist "$root" "$work/dist/"*.tar.gz
check_install reading-list "$root/examples/reading-list" "$work/example/"*.whl

# Add test tools only after exercising an installation with runtime dependencies alone.
python="$work/wheel/bin/python"
uv pip install --python "$python" --no-sources "${constraints[@]}" --group dev
uv pip check --python "$python"
"$python" -I -m pytest -q -p no:cacheprovider --basetemp "$work/pytest"
"$python" -I -m twine check --strict "$work/dist/"*
"$python" -I scripts/check_artifacts.py "$work/dist"

mkdir "$output"
cp -R "$work/dist" "$work/example" "$output/"
