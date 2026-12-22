#!/bin/bash
# Usado pela automação: baixa o que falta e monta saida/. Aproveita o conjunto de apoio do
# último lançamento quando o número em apoio.json não mudou.
set -euo pipefail
cd "$(dirname "$0")/.."
sudo apt-get update -qq
sudo apt-get install -y -qq nsis gcc-mingw-w64-x86-64 >/dev/null
rm -rf partes && mkdir partes
ler() { python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(eval(sys.argv[2], {'d': d}))" "$1" "$2"; }
N=$(ler ferramentas/apoio.json "d['numero']")
if gh release download --pattern atualizacao.json --dir partes 2>/dev/null && [ "$(ler partes/atualizacao.json "d['apoio']['numero']")" = "$N" ]; then
  echo "Aproveitando o conjunto de apoio $N"
  curl -fsSL -o partes/apoio.zip "$(ler partes/atualizacao.json "d['apoio']['url']")"
  python3 ferramentas/montar.py --anterior partes/atualizacao.json --apoio-zip partes/apoio.zip
else
  echo "Montando o conjunto de apoio $N"
  curl -fsSL -o partes/python.tar.gz "https://github.com/astral-sh/python-build-standalone/releases/download/20260718/cpython-3.12.13%2B20260718-x86_64-pc-windows-msvc-install_only.tar.gz"
  tar xzf partes/python.tar.gz -C partes
  python3 -m pip download -q --platform win_amd64 --python-version 312 --only-binary=:all: --no-deps -r ferramentas/pacotes.txt -d partes/rodas
  python3 ferramentas/montar.py --python partes/python --rodas partes/rodas
fi
if find saida/base | grep -qiE "teamtalk5\.(dll|py)|newuser\.wav"; then echo "O SDK não pode ir junto"; exit 1; fi
ls -la saida
