#!/usr/bin/env bash
# Dory 2.0 at home for ValarRP (decision 356): fetches NVIDIA's full weights, builds llama.cpp, starts the server.
# Run it on the computer with the NVIDIA card (Linux or WSL2) or on a Mac with Apple Silicon, never on the Synology.
# The released llama.cpp cannot load Dory 2.0 yet (as of 2026-12-26). This builds the branch that NVIDIA's model card
# names, at the commit it names: code from github.com/shan18/llama.cpp, not from the llama.cpp project itself.
set -euo pipefail

DIR="${DORY_DIR:-$HOME/dory}"
LOOPS="${DORY_LOOPS:-2}"        # 1 to 4: more thinks harder and is slower; NVIDIA advises 2
CONTEXT="${DORY_CONTEXT:-32768}" # a turn is about 10,000 tokens
CACHE="${DORY_CACHE:-per_loop}"  # per_loop as NVIDIA's guide starts it; last_loop saves memory, nearly as accurate
HOST="${DORY_HOST:-0.0.0.0}"     # 0.0.0.0: the Synology may ask; 127.0.0.1: only this computer
PORT="${DORY_PORT:-8080}"
COMMIT=c7a2009584dce855eb7dece379010e89f1ceb521
FILE=NVIDIA-Nemotron-Labs-Dory2.0-4B-BF16.gguf
SHA=9cbc59e3100d768affe4372fb0cc5cbc2ed28c3e19529171aadd254f344ccd17
URL="https://huggingface.co/nvidia/NVIDIA-Nemotron-Labs-Dory2.0-4B-GGUF/resolve/main/$FILE"

[[ "$LOOPS" =~ ^[1-4]$ ]] || { echo "DORY_LOOPS must be 1, 2, 3 or 4" >&2; exit 2; }
[[ "$CACHE" =~ ^(per|last)_loop$ ]] || { echo "DORY_CACHE must be per_loop or last_loop" >&2; exit 2; }

checksum() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }

fetch() {
  mkdir -p "$DIR"
  [[ -f "$DIR/$FILE" ]] && return
  echo "Fetching the weights (8.2 GB) ..."
  curl -fL --retry 5 -C - -o "$DIR/$FILE.part" "$URL"
  [[ "$(checksum "$DIR/$FILE.part")" == "$SHA" ]] || {
    echo "The checksum is wrong. Delete $DIR/$FILE.part and start again." >&2; exit 1; }
  mv "$DIR/$FILE.part" "$DIR/$FILE"
}

build() {
  [[ -n "${DORY_SERVER:-}" ]] && return  # a llama-server that is built already
  local source="$DIR/llama.cpp" flags=()
  [[ -x "$source/build/bin/llama-server" ]] && return
  if [[ "$(uname -s)" == Darwin ]]; then flags=(-DGGML_METAL=ON -DGGML_METAL_EMBED_LIBRARY=ON); else flags=(-DGGML_CUDA=ON); fi
  [[ -d "$source/.git" ]] || git clone --branch nemotron-academia https://github.com/shan18/llama.cpp.git "$source"
  git -C "$source" checkout --detach "$COMMIT"
  HF_UI_VERSION=b12110 cmake -S "$source" -B "$source/build" -DCMAKE_BUILD_TYPE=Release -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_TESTS=OFF \
    -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=ON "${flags[@]}"
  cmake --build "$source/build" --target llama-server --parallel
}

presets() {  # one model in memory at a time; any other GGUF file in $DIR/models can be chosen too
  mkdir -p "$DIR/models"
  cat > "$DIR/models.ini" <<INI
version = 1

[*]
n-gpu-layers = 999
ctx-size = $CONTEXT
parallel = 1
jinja = true

[dory]
model = $DIR/$FILE
load-on-startup = true
flash-attn = on
context-shift = false
temp = 1.0
top-p = 0.95
top-k = 0
min-p = 0
repeat-penalty = 1
override-kv = dory2.num_loops=int:$LOOPS,dory2.recurrent_kv_cache_mode=str:$CACHE
INI
}

case "${1:-start}" in
  fetch) fetch ;;
  build) build ;;
  start)
    fetch
    build
    presets
    echo "Chat page: http://localhost:$PORT   for ValarRP: http://<address of this computer>:$PORT/v1"
    exec "${DORY_SERVER:-$DIR/llama.cpp/build/bin/llama-server}" --models-preset "$DIR/models.ini" --models-dir "$DIR/models" \
      --models-max 1 --host "$HOST" --port "$PORT" ${DORY_KEY:+--api-key "$DORY_KEY"}
    ;;
  *) echo "usage: dory.sh [fetch|build|start]" >&2; exit 2 ;;
esac
