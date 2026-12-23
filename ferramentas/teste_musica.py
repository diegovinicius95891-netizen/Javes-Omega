"""Confere a busca de verdade no YouTube com o yt-dlp, usando o módulo do programa."""
import os
import sys
import tempfile
import threading

os.environ["JAVES_DADOS"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
from javes import youtube  # noqa: E402

youtube.PYTHON = sys.executable
youtube.SEM_JANELA = 0

falhas = 0


def esperar(funcao, *argumentos):
    pronto, saida = threading.Event(), []
    funcao(*argumentos, lambda r, e: (saida.append((r, e)), pronto.set()))
    pronto.wait(120)
    achados, erro = saida[0] if saida else (None, "não respondeu")
    print(argumentos, "|", len(achados or []), erro, [tuple(a.values()) for a in (achados or [])[:3]], flush=True)
    return achados or []


def ok(nome, certo):
    global falhas
    falhas += not certo
    print("OK   " if certo else "FALHA", nome, flush=True)


ok("músicas", any("watch?v=" in a["endereco"] and not a["abrir"] for a in esperar(youtube.buscar, "piano worship", "musica")))
for tipo in ("playlist", "canal"):
    achados = esperar(youtube.buscar, "piano worship", tipo)
    ok(tipo, bool(achados) and all(a["abrir"] for a in achados))
    videos = next((v for v in (esperar(youtube.abrir, a["abrir"]) for a in achados[:3]) if v), [])
    ok("vídeos de " + tipo, bool(videos) and all("watch?v=" in v["endereco"] and not v["abrir"] for v in videos))
    if achados:
        ok("link de " + tipo, bool(esperar(youtube.buscar, achados[0]["endereco"], "musica")))
topico = [a for a in esperar(youtube.buscar, "piano worship topic", "canal") if a["titulo"].endswith("- Topic")]
for a in topico[:2]:
    ok("canal de artista: " + a["titulo"], bool(esperar(youtube.abrir, a["abrir"])))
esperar(youtube.buscar, "https://www.youtube.com/watch?v=jNQXAC9IVRw", "musica")     # às vezes recusado no GitHub
sys.exit(bool(falhas))
