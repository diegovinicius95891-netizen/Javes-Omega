"""Confere a busca de verdade no YouTube com o yt-dlp, usando o módulo do programa."""
import os
import sys
import tempfile
import threading

os.environ["JAVES_DADOS"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
from javes import tocador, youtube  # noqa: E402

youtube.PYTHON = sys.executable
youtube.SEM_JANELA = 0

certo = True
for texto in ("piano worship", "https://www.youtube.com/watch?v=jNQXAC9IVRw"):
    pronto, saida = threading.Event(), []
    youtube.buscar(texto, lambda r, e: (saida.append((r, e)), pronto.set()))
    pronto.wait(120)
    achados, erro = saida[0] if saida else (None, "não respondeu")
    print(texto, "|", len(achados or []), erro, [(a["titulo"], a["duracao"], a["endereco"]) for a in (achados or [])[:3]])
    tocam = bool(achados) and any(tocador.VIDEO.search(a["endereco"]) for a in achados)
    if not tocam and not texto.startswith("http"):
        certo = False                    # o link sozinho o YouTube às vezes recusa nos computadores do GitHub
sys.exit(not certo)
