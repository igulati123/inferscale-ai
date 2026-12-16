#!/bin/bash
set -euo pipefail
mkdir -p runtime/bin
cd runtime
model=SmolLM2-360M-Instruct-Q4_K_M.gguf
curl -fsSL --retry 3 "https://huggingface.co/bartowski/SmolLM2-360M-Instruct-GGUF/resolve/7be6f65f1db715fe5dc5a4634c0d459b4eed42ec/$model" -o "$model"
echo "2fa3f013dcdd7b99f9b237717fa0b12d75bbb89984cc1274be1471a465bac9c2  $model" | sha256sum -c -
curl -fsSL --retry 3 https://github.com/ggml-org/llama.cpp/releases/download/b5046/llama-b5046-bin-ubuntu-x64.zip -o llama.zip
unzip -oqj llama.zip -d bin
chmod +x bin/llama-server
LD_LIBRARY_PATH="$PWD/bin" bin/llama-server --version
