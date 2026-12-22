"""Busca e baixa o áudio do YouTube e do SoundCloud com o yt-dlp, em outro processo, sem travar a janela."""
import glob
import json
import logging
import os
import re
import secrets
import subprocess
import sys
import threading
import time

from .config import PASTA

CACHE = os.path.join(PASTA, "cache")
PASTA_PY = os.path.dirname(sys.executable)
PYTHON = os.path.join(PASTA_PY, "python.exe")     # sys.executable costuma ser o pythonw
DENO = next((d for d in (os.path.join(PASTA_PY, "deno.exe"), os.path.join(PASTA_PY, "Scripts", "deno.exe"))
             if os.path.isfile(d)), "")
LINK = re.compile(r"https?://\S+", re.I)
SEM_JANELA = 0x08000000
ANDAMENTO = "ANDAMENTO "
FONTES = [("youtube", "YouTube"), ("soundcloud", "SoundCloud")]
# Os programas de quem o yt-dlp empresta o jeito de falar com o YouTube. O segundo
# conjunto só é usado quando o primeiro não oferece um áudio que dê para baixar.
CLIENTES = (None, "tv,web_embedded,mweb")
ROBO = "O YouTube pediu para confirmar que não é um robô, e recusou o download"
RECUSOU = "O YouTube não liberou o áudio deste vídeo"


def _comando(*argumentos, cfg=None):
    c = [PYTHON, "-X", "utf8", "-m", "yt_dlp", "--ignore-config", "--no-playlist", "--color", "never",
         "--socket-timeout", "15", "--retries", "3", "--extractor-retries", "2"]
    if DENO:
        c += ["--js-runtimes", "deno:" + DENO]
    login = cfg["yt_login"] if cfg else ""
    if login == "firefox":
        c += ["--cookies-from-browser", "firefox"]
    elif login == "arquivo" and os.path.isfile(cfg["yt_cookies"]):
        c += ["--cookies", cfg["yt_cookies"]]
    return c + list(argumentos)


def do_soundcloud(endereco):
    return bool(re.match(r"https?://([\w-]+\.)*(soundcloud\.com|snd\.sc)/", endereco, re.I))


def _pediu_robo(saida):
    return "confirm you" in saida and "bot" in saida


def _explicar(saida):
    if "No module named" in saida:
        return "O buscador do YouTube não está instalado. Instale o programa de novo"
    if _pediu_robo(saida):
        return ROBO
    if "could not find firefox cookies" in saida.lower():
        return "Não encontrei o login do Firefox. Entre no YouTube pelo Firefox, ou mude em Preferências, guia YouTube"
    if "DRM protected" in saida:
        return "Esta música é protegida e não pode ser tocada aqui. Tente outro resultado da busca"
    if "confirm your age" in saida:
        return "Este vídeo tem restrição de idade, e o YouTube exige uma conta"
    if "getaddrinfo" in saida or "timed out" in saida or "Unable to connect" in saida or \
            "Unable to download API page" in saida:
        return "O YouTube não respondeu. Confira a internet e tente de novo"
    if "HTTP Error 403" in saida or "Requested format is not available" in saida or \
            "No video formats" in saida:
        return RECUSOU
    linhas = [li for li in saida.splitlines() if li.startswith("ERROR:")]
    return linhas[-1][6:].strip()[:300] if linhas else "O YouTube não respondeu como esperado"


class Tarefa:
    """Roda o yt-dlp e chama ao_terminar(resultado, erro) em outra linha de execução.

    Com mais de um comando, o seguinte é uma nova tentativa para quando o anterior falha.
    ao_andar recebe a porcentagem. Toda falha vai para o erros.log, com a saída do yt-dlp.
    """

    def __init__(self, comandos, ler, ao_terminar, limite, ao_andar=None, sem_noticia=120, site="YouTube"):
        self.cancelada, self._site = False, site
        self._comandos, self._ler, self._fim = comandos, ler, ao_terminar
        self._andar, self._limite, self._sem_noticia = ao_andar, limite, sem_noticia
        self._abrir(comandos[0])             # aqui, para quem chamou receber o OSError
        threading.Thread(target=self._rodar, daemon=True).start()

    def _abrir(self, comando):
        self._processo = subprocess.Popen(comando, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                          stderr=subprocess.PIPE, creationflags=SEM_JANELA)
        self._noticia = time.monotonic()

    def _rodar(self):
        resultado, erro = None, ""
        try:
            for n, comando in enumerate(self._comandos):
                if n:
                    self._abrir(comando)
                resultado, erro, repetir = self._tentar(comando)
                if not erro or not repetir or self.cancelada:
                    break
        except Exception as e:               # sem isto a pessoa ficaria esperando para sempre
            logging.exception("Falha ao usar o yt-dlp")
            resultado, erro = None, "Erro inesperado: %s" % e
        if not self.cancelada:
            self._fim(resultado, erro.replace("YouTube", self._site) if self._site != "YouTube" else erro)

    def _ler_saida(self, linhas):
        for linha in self._processo.stdout:
            self._noticia = time.monotonic()
            texto = linha.decode("utf-8", "replace").rstrip("\r\n")
            if not texto.startswith(ANDAMENTO):
                linhas.append(texto)
                continue
            feito, total, estimado = (texto.split()[1:] + ["NA"] * 3)[:3]
            total = total if total != "NA" else estimado
            try:
                if self._andar and float(total) > 0:
                    self._andar(min(100, int(100 * float(feito) / float(total))))
            except ValueError:
                pass                         # o YouTube nem sempre informa o tamanho

    def _tentar(self, comando):
        """Devolve (resultado, erro, vale a pena repetir)."""
        linhas, problemas, comeco = [], [], time.monotonic()
        leitores = [threading.Thread(target=self._ler_saida, args=(linhas,), daemon=True),
                    threading.Thread(target=lambda: problemas.append(self._processo.stderr.read()), daemon=True)]
        for leitor in leitores:
            leitor.start()
        demorou = False
        while self._processo.poll() is None:
            agora = time.monotonic()
            if self.cancelada or agora - comeco > self._limite or agora - self._noticia > self._sem_noticia:
                demorou = not self.cancelada
                self._processo.kill()
                self._processo.wait()
            time.sleep(0.05)
        for leitor in leitores:
            leitor.join(5)
        if self.cancelada:
            return None, "", False
        texto = b"".join(problemas).decode("utf-8", "replace")
        if demorou:
            erro, repetir = "O YouTube demorou demais para responder", False
        elif self._processo.returncode:
            erro = _explicar(texto)
            repetir = any(p in texto for p in ("HTTP Error 403", "Requested format is not available",
                                               "No video formats"))
        else:
            try:
                return self._ler("\n".join(linhas)), "", False
            except (ValueError, KeyError, IndexError, AttributeError, TypeError) as e:
                erro, repetir = "O YouTube não respondeu como esperado", False
                texto += "\nSaída que não entendi (%r): %s" % (e, "\n".join(linhas)[:500])
                if "does not pass filter" in texto or not "".join(linhas).strip():
                    erro = "Este vídeo é ao vivo ou não tem áudio para baixar"
        logging.error("yt-dlp falhou (código %s, %.0f segundos): %s\nComando: %s\n%s", self._processo.returncode,
                      time.monotonic() - comeco, erro, subprocess.list2cmdline(comando[5:]), texto[-4000:])
        return None, erro, repetir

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


def buscar(texto, ao_terminar, cfg=None, quantos=20, fonte="youtube"):
    link = LINK.match(texto)
    alvo = link.group() if link else "%s%d:%s" % ("scsearch" if fonte == "soundcloud" else "ytsearch", quantos, texto)
    site = "SoundCloud" if (do_soundcloud(alvo) if link else fonte == "soundcloud") else "YouTube"
    return Tarefa([_comando("--flat-playlist", "--dump-single-json", "--", alvo, cfg=cfg)],
                  _ler_busca, ao_terminar, 60, site=site)


def _ler_caminho(texto):
    caminho = texto.strip().splitlines()[-1]
    if not os.path.isfile(caminho):
        raise ValueError(caminho)
    return caminho


def baixar(endereco, ao_terminar, ao_andar=None, cfg=None):
    """Baixa só o áudio, para a pessoa poder avançar e voltar sem engasgo."""
    os.makedirs(CACHE, exist_ok=True)
    comandos, soundcloud = [], do_soundcloud(endereco)
    if soundcloud:       # algumas músicas pagas só têm um trecho de 30 segundos, que não serve
        inteira = "[format_id!*=preview]"
        formato = "bestaudio[protocol^=http]%s/bestaudio%s" % (inteira, inteira)
    else:
        formato = "bestaudio[ext=m4a]/bestaudio/best"
    for clientes in CLIENTES[:1] if soundcloud else CLIENTES:
        extra = ["--extractor-args", "youtube:player_client=" + clientes] if clientes else []
        comandos.append(_comando(
            *extra, "--format", formato, "--match-filters", "!is_live",
            "--no-simulate", "--print", "after_move:filepath", "--no-part", "--fixup", "never",
            "--newline", "--progress", "--progress-delta", "1", "--progress-template",
            "download:" + ANDAMENTO + "%(progress.downloaded_bytes)s %(progress.total_bytes)s "
            "%(progress.total_bytes_estimate)s",
            "--output", os.path.join(CACHE, "%(id)s-" + secrets.token_hex(4) + ".%(ext)s"), "--", endereco, cfg=cfg))
    return Tarefa(comandos, _ler_caminho, ao_terminar, 1800, ao_andar,
                  site="SoundCloud" if soundcloud else "YouTube")


def atualizar(ao_terminar):
    return Tarefa([[PYTHON, "-X", "utf8", "-m", "pip", "install", "--upgrade", "yt-dlp[default]", "deno"]],
                  lambda _s: True, ao_terminar, 900, sem_noticia=900)


def limpar_cache(menos=""):
    for caminho in glob.glob(os.path.join(CACHE, "*")):
        if os.path.normcase(caminho) != os.path.normcase(menos):
            try:
                os.remove(caminho)
            except OSError:
                pass          # ainda em uso; sai na próxima limpeza
