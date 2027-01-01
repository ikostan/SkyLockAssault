#!/bin/bash
# Copyright (C) 2025 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

# Workaround for a CodeQL false positive in the Godot web export's index.js.
# A threaded build forwards worker calls to the page with Module[handler]=...,
# which CodeQL flags, although those messages only come from the page that
# created the worker. The patch forwards print and printErr only, so the
# engine's onExit and onAbort are no longer forwarded from worker threads.
# It is not a security fix. Decided in #1239: keep the patch, and fail a
# threaded build when it no longer matches.
# CodeQL rule: js/unsafe-dynamic-method-access (alert #15, export/web/index.js).
#
# Usage: bash patch_index_js.sh <web_export_dir> <threaded|nothreads>
#   threaded  - the preset has thread support: the pattern must be there
#   nothreads - no thread support: index.js is left unchanged
# Example: bash patch_index_js.sh "export/web" threaded

set -e

web_dir="${1:-}"      # Directory containing index.js (string)
thread_mode="${2:-}"  # "threaded" or "nothreads" (string)

if [ -z "${web_dir}" ] ||
  { [ "${thread_mode}" != "threaded" ] && [ "${thread_mode}" != "nothreads" ]; }; then
  echo "Usage: bash patch_index_js.sh <web_export_dir> <threaded|nothreads>" >&2
  exit 1
fi

index_js="${web_dir}/index.js"  # Full path to index.js (string)

# Check if file exists
if [ ! -f "${index_js}" ]; then
  echo "Error: index.js not found in ${web_dir}"
  exit 1
fi

# Only a threaded build is patched
if [ "${thread_mode}" = "nothreads" ]; then
  echo "Non-threaded export: no patch needed, index.js is left unchanged."
  exit 0
fi

# Define the original fixed string for detection (exact match from threaded minified code)
original_fixed='Module[handler]=(...args)=>{postMessage({cmd:"callHandler",handler,args})}'

# Define the patched fixed string for pre-check (exact match after patch)
patched_fixed='if (["print","printErr"].includes(handler)) { Module[handler]=(...args)=>{postMessage({cmd:"callHandler",handler,args})} }'

# Pre-check if already patched (using fixed-string grep for simplicity and reliability)
if grep -F -q "${patched_fixed}" "${index_js}"; then
  # The patched text contains the original, so compare how often each one
  # appears: a proxy outside the guard means the file is only half patched.
  proxies="$(grep -F -o "${original_fixed}" "${index_js}" | wc -l)"
  guarded="$(grep -F -o "${patched_fixed}" "${index_js}" | wc -l)"
  if [ "${proxies}" -ne "${guarded}" ]; then
    echo "Error: ${index_js} has both patched and unpatched proxies." >&2
    exit 1
  fi
  echo "File already patched; skipping."
  exit 0
fi

# Check if the original pattern exists (using fixed-string grep for consistency)
if grep -F -q "${original_fixed}" "${index_js}"; then
  # Apply patch using perl with \Q for literal quoting of the original string
  perl -i -pe "s~\Q${original_fixed}~if ([\"print\",\"printErr\"].includes(handler)) { \$& }~g" "${index_js}"

  # Verify replacement occurred by checking for added if statement (fixed-string)
  if ! grep -F -q "${patched_fixed}" "${index_js}"; then
    echo "Error: Patch failed to apply despite pattern present."
    exit 1
  fi
  echo "Patch applied successfully."
else
  echo "Error: threaded export, but this pattern is not in ${index_js}:" >&2
  echo "  ${original_fixed}" >&2
  echo "Check whether this Godot version changed index.js, then update patch_index_js.sh (#1239)." >&2
  exit 1
fi
