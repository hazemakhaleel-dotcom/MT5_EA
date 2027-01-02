#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DS_DIR="${REPO_ROOT}/tools/data_pipeline/dataset_builder"
PF_CPP_DIR="${REPO_ROOT}/python_framework/core/cpp"

echo "=== Compiling SHATrade dataset builders (C++20 -O3) ==="
for name in build_dataset build_dataset_ext build_dataset_v23; do
  src="${DS_DIR}/${name}.cpp"
  out="${DS_DIR}/${name}"
  if [[ -f "${src}" ]]; then
    g++ -std=c++20 -O3 "${src}" -o "${out}"
    echo "  [OK] ${out}"
  fi
done

if [[ -f "${PF_CPP_DIR}/v2_3_parity_core.cpp" ]]; then
  echo "=== Compiling python_framework C++20 parity library ==="
  tmp_so="${PF_CPP_DIR}/.libv23parity.so.$$.tmp"
  trap 'rm -f "${tmp_so}"' EXIT
  g++ -std=c++20 -O3 -shared -fPIC \
    "${PF_CPP_DIR}/v2_3_parity_core.cpp" \
    -o "${tmp_so}"
  mv -f "${tmp_so}" "${PF_CPP_DIR}/libv23parity.so"
  trap - EXIT
  echo "  [OK] ${PF_CPP_DIR}/libv23parity.so"
fi

echo "=== Done ==="
