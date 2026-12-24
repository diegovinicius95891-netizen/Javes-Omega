"""Confere no Windows de verdade o que não dá para testar no Linux: o download do SDK, o fórum, o modificador e as quedas."""
import hashlib
import os
import sys
import tempfile

os.environ["JAVES_DADOS"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
from javes import pastas, sdk  # noqa: E402

falhas = []


def ok(nome, certo):
    print("OK   " if certo else "FALHA", nome, flush=True)
    if not certo:
        falhas.append(nome)


pastas.preparar()
sdk.instalar(lambda por: None)
achado = pastas.achar_sdk()
ok("SDK baixado do site oficial", bool(achado))
if achado:
    with open(os.path.join(achado, pastas.DLL), "rb") as f:
        print("DLL", hashlib.md5(f.read()).hexdigest())
ok("sons", bool(pastas.achar_sons()))

from javes import forum  # noqa: E402

cats, _ = forum.categorias()
print("fórum:", len(cats), [c["texto"][:70] for c in cats[:3]])
ok("categorias do fórum", len(cats) > 5 and all(c["id"] for c in cats))
tops = next((t for t in (forum.topicos(c["id"])[0] for c in cats) if t), [])
print([t["texto"] for t in tops[:4]])
ok("tópicos do fórum", bool(tops))
msgs, fechado = forum.mensagens(tops[-1]["id"]) if tops else ([], False)
print([(m["titulo"], len(m["corpo"])) for m in msgs[:4]], "fechado:", fechado)
ok("mensagens do fórum", bool(msgs) and all(m["autor"] and m["corpo"] for m in msgs))
print("permissões:", forum.conta.permissoes())
versao, sha, texto = forum.regras()
print("regras:", versao, sha[:12], len(texto))
ok("regras do fórum", len(sha) == 64 and len(texto) > 1000)
try:
    forum.conta.entrar("teste@example.com", "senha-que-nao-existe")
    ok("conta inventada não entra", False)
except forum.ErroForum as e:
    print("recusa:", e)
    ok("conta inventada não entra", not forum.conta.aberta())

from javes import modificador  # noqa: E402

nomes = modificador.vozes()
print(len(nomes), "vozes:", ", ".join(nomes))
ok("vozes do modificador", nomes[0] == "Normal" and "Robô" in nomes and "Esquilo" in nomes)
import ctypes  # noqa: E402
import math  # noqa: E402

d = modificador._carregar()
N = 48000
tom = (ctypes.c_float * N)(*[0.1 * math.sin(2 * math.pi * 200 * i / N) for i in range(N)])
saiu = (ctypes.c_float * N)()
voltas = []
for n in range(len(nomes)):
    d.mv_provar(n, tom, saiu, N)
    voltas.append(sum(saiu[i] < 0 <= saiu[i + 1] for i in range(N // 2, N - 1)) * 2)
print("tons de 200 Hz viram:", voltas)
ok("o esquilo sobe o tom e a grossa desce", 325 < voltas[1] < 347 and 160 < voltas[nomes.index("Grossa")] < 176)
import subprocess  # noqa: E402

for modo in ("velho", "novo", "lista"):
    r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(os.path.dirname(os.path.abspath(__file__)), "teste_quedas.py"), modo],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    print("quedas,", modo, hex(r.returncode & 0xFFFFFFFF), r.stdout.strip(), "|", " / ".join(r.stderr.strip().splitlines()[:6]))
    if modo != "velho":
        ok("fechar janela com relógio não derruba o programa, " + modo,
           r.returncode == 0 and "relógio batendo: False" in r.stdout)
sys.stdout.flush()
os._exit(1 if falhas else 0)
