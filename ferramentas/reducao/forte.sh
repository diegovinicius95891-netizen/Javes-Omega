#!/bin/bash
# Compila a redução forte (DeepFilterNet 0.5.6, modelo 3) no Windows, com o Rust instalado. Gera reducao-forte.zip
# na pasta atual. Quem chama é .github/workflows/reducao.yml, que publica o arquivo no ramo "reducao".
set -euo pipefail
AQUI=$(cd "$(dirname "$0")" && pwd)
[ -d dfn ] || git clone -q --depth 1 -b v0.5.6 https://github.com/Rikorose/DeepFilterNet dfn
[ "$(git -C dfn rev-parse HEAD)" = "978576aa8400552a4ce9730838c635aa30db5e61" ]
cp -r "$AQUI/forte" dfn/
cd dfn
sed -i 's/"libDF",/"libDF", "forte",/' Cargo.toml
cargo update -p time@0.3.28 --precise 0.3.36
RUSTFLAGS="-C target-feature=+crt-static -C strip=symbols" cargo build --release -p forte --target x86_64-pc-windows-msvc
cd ..
rm -rf pacote && mkdir pacote
cp dfn/target/x86_64-pc-windows-msvc/release/forte.dll pacote/ruido_forte.dll
cat dfn/LICENSE dfn/LICENSE-MIT dfn/LICENSE-APACHE > pacote/LICENCA-DeepFilterNet.txt
python - <<'PY'
import zipfile
with zipfile.ZipFile("reducao-forte.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for n in ("ruido_forte.dll", "LICENCA-DeepFilterNet.txt"):
        z.write("pacote/" + n, n)
PY
