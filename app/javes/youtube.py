"""Procura músicas no YouTube com o yt-dlp, em outro processo, sem travar a janela. Quem toca é o tocador.py."""
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.parse

from .config import PASTA

CACHE = os.path.join(PASTA, "cache")
PASTA_PY = os.path.dirname(sys.executable)
PYTHON = os.path.join(PASTA_PY, "python.exe")     # sys.executable costuma ser o pythonw
DENO = next((d for d in (os.path.join(PASTA_PY, "deno.exe"), os.path.join(PASTA_PY, "Scripts", "deno.exe"))
             if os.path.isfile(d)), "")
LINK = re.compile(r"https?://\S+", re.I)
PLAYLIST = re.compile(r"[?&]list=[\w-]+")
CANAL = re.compile(r"https?://(?:[\w-]+\.)*youtube\.com/(?:channel/[\w-]+|c/[^/?#]+|user/[^/?#]+|@[^/?#]+)", re.I)
TIPOS = [("musica", "Músicas e vídeos"), ("playlist", "Playlists"), ("canal", "Canais")]
FILTROS = {"musica": "", "playlist": "EgIQAw%3D%3D", "canal": "EgIQAg%3D%3D"}     # o mesmo filtro do site
DO_YOUTUBE = re.compile(r"https?://([\w-]+\.)*(youtube\.com|youtu\.be)/", re.I)
SEM_JANELA = 0x08000000
SEM_VIDEOS = "Este canal não tem vídeos para mostrar"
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
    if "does not have a" in saida or "playlist does not exist" in saida:
        return SEM_VIDEOS
    if "getaddrinfo" in saida or "timed out" in saida or "Unable to connect" in saida or \
            "Unable to download API page" in saida:
        return SEM_REDE
    linhas = [li for li in saida.splitlines() if li.startswith("ERROR:")]
    return linhas[-1][6:].strip()[:300] if linhas else "O YouTube não respondeu como esperado"


class Tarefa:
    """Roda um comando e chama ao_terminar(resultado, erro) em outra linha de execução.

    Com vários comandos, o seguinte só roda quando o anterior responde que não tem vídeos.

    Toda falha vai para o erros.log, com a saída do comando.
    """

    def __init__(self, comando, ler, ao_terminar, limite, outros=()):
        self.cancelada, self._outros = False, list(outros)
        self._ler, self._fim, self._limite = ler, ao_terminar, limite
        self._abrir(comando)     # aqui, e não na outra linha de execução, para quem chamou receber o OSError
        threading.Thread(target=self._rodar, daemon=True).start()

    def _abrir(self, comando):
        self._comando = comando
        self._processo = subprocess.Popen(comando, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                          stderr=subprocess.PIPE, creationflags=SEM_JANELA)

    def _rodar(self):
        try:
            resultado, erro = self._esperar()
            while self._outros and not self.cancelada and (erro == SEM_VIDEOS or not erro and not resultado):
                self._abrir(self._outros.pop(0))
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
    """Devolve os resultados. Playlist e canal têm "abrir", com o endereço da lista de vídeos."""
    dados = json.loads(texto)
    itens = dados.get("entries") if "entries" in dados else [dados]
    achados = []
    for i in itens or []:
        endereco = (i or {}).get("webpage_url") or (i or {}).get("url") or ""
        if not LINK.match(endereco):       # resultado vazio ou vídeo removido
            continue
        canal = i.get("channel") or i.get("uploader") or dados.get("channel") or ""
        item = {"titulo": i.get("title") or canal or "Sem título", "canal": canal, "endereco": endereco, "abrir": ""}
        if PLAYLIST.search(endereco) and "v=" not in endereco:
            n = i.get("playlist_count")
            item.update(abrir=endereco, duracao="playlist" + (", %d vídeos" % n if n else ""))
        elif CANAL.search(endereco):
            n = i.get("channel_follower_count")
            item.update(abrir=CANAL.search(endereco).group(), canal="",
                        duracao="canal" + (", %s inscritos" % _milhar(n) if n else ""))
        else:
            item["duracao"] = tempo(i["duration"]) if i.get("duration") else "ao vivo ou sem duração"
        achados.append(item)
    return achados


def _milhar(n):
    return "{:,}".format(int(n)).replace(",", ".")


def buscar(texto, tipo, ao_terminar, quantos=20):
    """tipo é uma das chaves de TIPOS. Um link abre o vídeo, a playlist ou o canal dele."""
    link = LINK.match(texto)
    if link:
        canal = CANAL.search(link.group())
        if canal or PLAYLIST.search(link.group()) and "v=" not in link.group():
            return abrir(canal.group() if canal else link.group(), ao_terminar)
        alvo = link.group()
    elif FILTROS[tipo]:
        alvo = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": texto, "sp": FILTROS[tipo]})
    else:
        alvo = "ytsearch%d:%s" % (quantos, texto)
    return Tarefa(_comando("--flat-playlist", "--playlist-end", str(quantos), "--dump-single-json", "--", alvo),
                  _ler_busca, ao_terminar, 60)


def abrir(endereco, ao_terminar, quantos=200):
    """Os vídeos de uma playlist ou de um canal, na ordem do YouTube."""
    enderecos = [endereco]
    if CANAL.search(endereco):
        # Os canais automáticos de artista, que terminam em Topic, não têm a aba de vídeos. A lista
        # de tudo o que o canal publicou tem o número do canal, com UU no lugar de UC.
        enderecos = [endereco + "/videos"]
        numero = re.search(r"/channel/UC([\w-]+)", endereco)
        if numero:
            enderecos.append("https://www.youtube.com/playlist?list=UU" + numero.group(1))
        enderecos += [endereco + "/releases", endereco + "/playlists", endereco + "/streams", endereco]
    comandos = [_comando("--flat-playlist", "--playlist-end", str(quantos), "--dump-single-json", "--", e)
                for e in enderecos]
    return Tarefa(comandos[0], _ler_busca, ao_terminar, 90, comandos[1:])


def atualizar(ao_terminar):
    """Pega a versão nova do yt-dlp. O programa chama sozinho quando a busca para de funcionar."""
    return Tarefa([PYTHON, "-X", "utf8", "-m", "pip", "install", "--upgrade", "yt-dlp[default]", "deno"],
                  lambda _s: True, ao_terminar, 600)


def limpar_cache():
    """As versões até a 1.3 baixavam as músicas para esta pasta."""
    shutil.rmtree(CACHE, ignore_errors=True)
