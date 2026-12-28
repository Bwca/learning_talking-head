#!/usr/bin/env bash
# Local vision model for the avatar agent: llama.cpp's llama-server (MIT) with
# Qwen2.5-VL-7B-Instruct (Apache-2.0), OpenAI-compatible API on 127.0.0.1:8081.
#
#   scripts/vision-server.sh
#   node agent/bin/avatar-agent.js avatars/mychar --provider openai-compatible \
#        --base-url http://127.0.0.1:8081/v1 --model qwen2.5-vl-7b
#
# Setup and the reasons for each flag: docs/agent.md ("Running a local vision model").
set -euo pipefail

LLAMA_DIR=${LLAMA_DIR:-$HOME/tools/llama.cpp}
MODEL_DIR=${MODEL_DIR:-$HOME/models/qwen2.5-vl-7b}
PORT=${PORT:-8081}
# Generation is memory-bound: one thread per physical core is fastest, and using
# every hardware thread is much slower (8 vs 16 threads on an 8-core/16-thread
# CPU: 4.7 vs 0.9 tokens/s). VMs often report threads as cores, so default to
# half of nproc; set THREADS to override.
THREADS=${THREADS:-$(( $(nproc) > 1 ? $(nproc) / 2 : 1 ))}

exec "$LLAMA_DIR/build/bin/llama-server" \
  -m "$MODEL_DIR/Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf" \
  --mmproj "$MODEL_DIR/mmproj-Qwen2.5-VL-7B-Instruct-Q8_0.gguf" \
  --jinja \
  --chat-template-file "$LLAMA_DIR/models/templates/Qwen-Qwen2.5-7B-Instruct.jinja" \
  -c 16384 -t "$THREADS" \
  --host 127.0.0.1 --port "$PORT" "$@"
