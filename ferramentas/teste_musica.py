"""Confere a busca e o download de verdade com o yt-dlp, usando o módulo do programa."""
import os
import subprocess
import sys
import tempfile
import threading

os.environ["JAVES_DADOS"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
from javes import youtube  # noqa: E402

youtube.PYTHON = sys.executable
youtube.SEM_JANELA = 0


def esperar(funcao, *argumentos, **nomes):
    pronto, saida = threading.Event(), []
    funcao(*argumentos, lambda r, e: (saida.append((r, e)), pronto.set()), **nomes)
    pronto.wait(300)
    return saida[0] if saida else (None, "não respondeu")


falhou = False
for fonte in ("soundcloud", "youtube"):
    achados, erro = esperar(youtube.buscar, "piano worship", fonte=fonte)
    print(fonte, "busca:", len(achados or []), erro, [(a["titulo"], a["duracao"], a["endereco"]) for a in (achados or [])[:3]])
    tocou = 0
    for item in (achados or [])[:4]:
        caminho, erro = esperar(youtube.baixar, item["endereco"])
        if caminho:
            r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=format_name,duration", "-of", "csv=p=0",
                                caminho], capture_output=True, text=True)
            print("  baixou", os.path.basename(caminho), os.path.getsize(caminho), "|", r.stdout.strip(), r.stderr[:200],
                  "| anunciado:", item["duracao"])
            tocou += r.returncode == 0
        else:
            print("  não baixou:", erro)
    if fonte == "soundcloud" and not tocou:
        falhou = True
    # o YouTube costuma recusar os computadores do GitHub, então aqui ele só informa
sys.exit(falhou)
