"""Procura músicas no YouTube com o yt-dlp, em outro processo, sem travar a janela. Quem toca é o tocador.py."""
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading

from .config import PASTA

CACHE = os.path.join(PASTA, "cache")
PASTA_PY = os.path.dirname(sys.executable)
PYTHON = os.path.join(PASTA_PY, "python.exe")     # sys.executable costuma ser o pythonw
DENO = next((d for d in (os.path.join(PASTA_PY, "deno.exe"), os.path.join(PASTA_PY, "Scripts", "deno.exe"))
             if os.path.isfile(d)), "")
LINK = re.compile(r"https?://\S+", re.I)
DO_YOUTUBE = re.compile(r"https?://([\w-]+\.)*(youtube\.com|youtu\.be)/", re.I)
SEM_JANELA = 0x08000000
SEM_REDE = "O YouTube não respondeu. Confira a internet e tente de novo"


def _comando(*argumentos):
    c = [PYTHON, "-X", "utf8", "-m", "yt_dlp", "--ignore-config", "--no-playlist", "--color", "never",
         "--socket-timeout", "15", "--retries", "3", "--extractor-retries", "2"]
    if DENO:
        c += ["--js-runtimes", "deno:" + DENO]
    return c + list(argumentos)


def _explicar(saida):
    if "No module named" in saida:
        return "O buscador do YouTube não está instalado. Instale o programa de novo"
    if "getaddrinfo" in saida or "timed out" in saida or "Unable to connect" in saida or \
            "Unable to download API page" in saida:
        return SEM_REDE
    linhas = [li for li in saida.splitlines() if li.startswith("ERROR:")]
    return linhas[-1][6:].strip()[:300] if linhas else "O YouTube não respondeu como esperado"


class Tarefa:
    """Roda um comando e chama ao_terminar(resultado, erro) em outra linha de execução.

    Toda falha vai para o erros.log, com a saída do comando.
    """

    def __init__(self, comando, ler, ao_terminar, limite):
        self.cancelada, self._comando = False, comando
        self._ler, self._fim, self._limite = ler, ao_terminar, limite
        # aqui, e não na outra linha de execução, para quem chamou receber o OSError
        self._processo = subprocess.Popen(comando, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                          stderr=subprocess.PIPE, creationflags=SEM_JANELA)
        threading.Thread(target=self._rodar, daemon=True).start()

    def _rodar(self):
        try:
            resultado, erro = self._esperar()
        except Exception as e:               # sem isto a pessoa ficaria esperando para sempre
            logging.exception("Falha ao usar o yt-dlp")
            resultado, erro = None, "Erro inesperado: %s" % e
        if not self.cancelada:
            self._fim(resultado, erro)

    def _esperar(self):
        try:
            saida, problemas = self._processo.communicate(timeout=self._limite)
        except subprocess.TimeoutExpired:
            self._processo.kill()
            saida, problemas = self._processo.communicate()
            erro = SEM_REDE
        else:
            erro = ""
        if self.cancelada:
            return None, ""
        saida, texto = saida.decode("utf-8", "replace"), problemas.decode("utf-8", "replace")
        if not erro and self._processo.returncode:
            erro = _explicar(texto)
        if not erro:
            try:
                return self._ler(saida), ""
            except (ValueError, KeyError, IndexError, AttributeError, TypeError) as e:
                erro = "O YouTube não respondeu como esperado"
                texto += "\nSaída que não entendi (%r): %s" % (e, saida[:500])
        logging.error("yt-dlp falhou (código %s): %s\nComando: %s\n%s", self._processo.returncode, erro,
                      subprocess.list2cmdline(self._comando[5:]), texto[-4000:])
        return None, erro

    def cancelar(self):
        self.cancelada = True
        if self._processo.poll() is None:
            self._processo.kill()


def tempo(segundos):
    s = int(segundos or 0)
    h, resto = divmod(s, 3600)
    return "%d:%02d:%02d" % (h, *divmod(resto, 60)) if h else "%d:%02d" % divmod(resto, 60)


def _ler_busca(texto):
    dados = json.loads(texto)
    itens = dados.get("entries") if "entries" in dados else [dados]
    achados = []
    for i in itens or []:
        endereco = (i or {}).get("webpage_url") or (i or {}).get("url") or ""
        if not LINK.match(endereco):       # resultado vazio ou vídeo removido
            continue
        canal = i.get("channel") or i.get("uploader") or ""
        achados.append({"titulo": i.get("title") or "Sem título", "canal": canal, "endereco": endereco,
                        "duracao": tempo(i["duration"]) if i.get("duration") else "ao vivo ou sem duração"})
    return achados


def buscar(texto, ao_terminar, quantos=20):
    link = LINK.match(texto)
    alvo = link.group() if link else "ytsearch%d:%s" % (quantos, texto)
    return Tarefa(_comando("--flat-playlist", "--dump-single-json", "--", alvo), _ler_busca, ao_terminar, 60)


def atualizar(ao_terminar):
    """Pega a versão nova do yt-dlp. O programa chama sozinho quando a busca para de funcionar."""
    return Tarefa([PYTHON, "-X", "utf8", "-m", "pip", "install", "--upgrade", "yt-dlp[default]", "deno"],
                  lambda _s: True, ao_terminar, 600)


def limpar_cache():
    """As versões até a 1.3 baixavam as músicas para esta pasta."""
    shutil.rmtree(CACHE, ignore_errors=True)
