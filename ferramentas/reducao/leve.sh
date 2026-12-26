#!/bin/bash
# Refaz app/externos/ruido_leve.dll com a RNNoise 0.2, do site do projeto. Só é preciso ao mudar de versão.
set -euo pipefail
AQUI=$(cd "$(dirname "$0")" && pwd)
P=$(mktemp -d); trap 'rm -r "$P"' EXIT
curl -fsSL -o "$P/r.tgz" https://github.com/xiph/rnnoise/releases/download/v0.2/rnnoise-0.2.tar.gz
echo "90fce4b00b9ff24c08dbfe31b82ffd43bae383d85c5535676d28b0a2b11c0d37  $P/r.tgz" | sha256sum -c -
tar xzf "$P/r.tgz" -C "$P"
R="$P/rnnoise-0.2"; S="$R/src"
O="-O3 -DRNNOISE_BUILD -DRNN_ENABLE_X86_RTCD -DCPU_INFO_BY_ASM -I$R/include -I$S"
# no Windows a pilha só é alinhada em 16 bytes, e o GCC guarda ali registradores de 32 como se fosse em 32
CC="x86_64-w64-mingw32-gcc -Wa,-muse-unaligned-vector-move"
cd "$P"
$CC $O -c "$S"/{denoise,rnn,pitch,kiss_fft,celt_lpc,nnet,nnet_default,parse_lpcnet_weights,rnnoise_data,rnnoise_tables}.c \
    "$S"/x86/{x86_dnn_map,x86cpu}.c "$AQUI/leve.c"
$CC $O -msse4.1 -c "$S/x86/nnet_sse4_1.c"
$CC $O -mavx -mfma -mavx2 -c "$S/x86/nnet_avx2.c"
$CC -s -shared -static -o "$AQUI/../../app/externos/ruido_leve.dll" ./*.o
cp "$R/COPYING" "$AQUI/../../app/externos/LICENCA-RNNoise.txt"
