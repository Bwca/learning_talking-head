#!/bin/sh
# Build the wasm module and its JS bindings into web/puppet/pkg/.
# Needs Rust with the wasm32-unknown-unknown target and wasm-bindgen-cli of the same
# version as the wasm-bindgen crate in Cargo.lock (see docs/inochi2d-puppets.md).
set -e
cd "$(dirname "$0")"
CARGO="${CARGO:-$HOME/.cargo/bin/cargo}"
BINDGEN="${BINDGEN:-$HOME/.cargo/bin/wasm-bindgen}"
nice -n 10 "$CARGO" build --release --target wasm32-unknown-unknown -j "${JOBS:-6}"
"$BINDGEN" --target web --no-typescript --out-dir ../web/puppet/pkg \
  target/wasm32-unknown-unknown/release/talking_head_puppet.wasm
ls -la ../web/puppet/pkg
