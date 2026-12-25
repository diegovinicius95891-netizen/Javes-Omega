"""Javes Live: lê em voz alta os comentários novos de uma live do YouTube.

O chat vem da mesma página que o YouTube abre em "abrir chat em outra janela". A captura roda em
outra linha de execução e só põe comentários na fila; o resto anda em Sessao.passo, chamado pelo
relógio da janela. Desligar nunca espera a rede: a sessão antiga é abandonada, e o que ainda
chegar dela não tem para onde ir. Os comentários ficam só na memória.
"""
import asyncio
import collections
import email.utils
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
import urllib.error
import urllib.request

from .fala import VozWindows
from .pastas import DADOS

FILA, IDADE, VISTOS, ESPERA = 30, 30, 10000, 2
WINDOWS = "windows"
VOZES = [("pt-BR-AntonioNeural", "Antonio, online"), ("pt-BR-FranciscaNeural", "Francisca, online"),
         ("pt-BR-ThalitaMultilingualNeural", "Thalita, online"), (WINDOWS, "voz do Windows")]
_NAVEGADOR = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/142.0.0.0 Safari/537.36")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2190-\u21FF\u2300-\u27BF\u2B00-\u2BFF\uFE0F\u200D\u20E3\U000E0020-\U000E007F]+")


class ErroChat(Exception):
    """Não adianta tentar de novo."""


def achar_id(texto):
    """O código de 11 letras, dele mesmo ou de um link. Vazio se não houver."""
    texto = texto.strip()
    if re.fullmatch(r"[\w-]{11}", texto, re.A):
        return texto
    m = re.search(r"(?:youtu\.be/|youtube\.com/(?:live/|embed/|shorts/|(?:watch|live_chat)\?(?:[^#\s]*&)?v=))([\w-]{11})(?![\w-])",
                  texto, re.A)
    return m[1] if m else ""


def _json_da_pagina(pagina):
    for m in re.finditer(r'ytInitialData(?:"\])?\s*=\s*(?=\{)', pagina):
        try:
            return json.JSONDecoder().raw_decode(pagina, m.end())[0]
        except ValueError:
            continue
    return {}


def _partes(texto):
    """(como aparece, como se fala) de uma mensagem do YouTube."""
    ve, fala = [], []
    for p in (texto or {}).get("runs", []):
        if "emoji" in p:
            e = p["emoji"]
            ve.append(next(iter(e.get("shortcuts", [])), "") if e.get("isCustomEmoji") else e.get("emojiId", ""))
            fala.append(" ")
        elif p.get("navigationEndpoint") and re.match(r"https?://|www\.", p.get("text", "")):
            ve.append(p["text"])
            fala.append(" link ")
        else:
            ve.append(p.get("text", ""))
            fala.append(p.get("text", ""))
    return "".join(ve), falavel("".join(fala))


def falavel(texto):
    texto = re.sub(r"https?://\S+", " link ", _EMOJI.sub(" ", texto))
    texto = re.sub(r"(.)\1{5,}", r"\1\1\1\1\1", texto)           # kkkkkkkkkkkkkkk
    return " ".join("".join(c if c.isprintable() else " " for c in texto).split())


Comentario = collections.namedtuple("Comentario", "id autor texto fala quando")


def comentario(acao):
    """O comentário dentro de uma ação do chat, ou None se for outra coisa."""
    item = acao.get("addChatItemAction", {}).get("item", {})
    c = item.get("liveChatTextMessageRenderer") or item.get("liveChatPaidMessageRenderer")
    if not c or "id" not in c:
        return None
    try:
        quando = int(c["timestampUsec"]) / 1e6
    except (KeyError, TypeError, ValueError):
        return None
    nome = c.get("authorName", {}).get("simpleText", "").strip().lstrip("@") or "Alguém"
    ve, fala = _partes(c.get("message"))
    valor = c.get("purchaseAmountText", {}).get("simpleText", "")
    if valor:
        ve, fala = ("enviou %s. %s" % (valor, t) if t else "enviou " + valor for t in (ve, fala))
        fala = "%s %s" % (falavel(nome), fala)
    else:
        fala = "%s diz: %s" % (falavel(nome), fala) if fala else "%s mandou emojis" % falavel(nome)
    return Comentario(c["id"], nome, ve, fala, quando)


class Chat:
    """Uma conexão com o chat. Cada chamada termina em até 15 segundos."""

    def __init__(self, video):
        self.desvio = 0.0                      # o relógio do YouTube menos o deste computador
        pagina = self._pedir("https://www.youtube.com/live_chat?is_popout=1&v=" + video)
        conteudo = _json_da_pagina(pagina).get("contents", {})
        chat = conteudo.get("liveChatRenderer")
        if not chat:
            motivo = _partes(conteudo.get("messageRenderer", {}).get("text"))[0]
            raise ErroChat(motivo or "não encontrei o chat dessa live. Confira o link")
        if chat.get("isReplay"):
            raise ErroChat("essa live já acabou, e o chat dela é só uma repetição")
        chave = re.search(r'"INNERTUBE_API_KEY":"([^"]+)"', pagina)
        versao = re.search(r'"INNERTUBE_CLIENT_VERSION":"([^"]+)"', pagina)
        if not chave or not versao or not chat.get("continuations"):
            raise ErroChat("o YouTube mudou a página do chat. O programa precisa de uma atualização")
        self._endereco = "https://www.youtube.com/youtubei/v1/live_chat/get_live_chat?prettyPrint=false&key=" + chave[1]
        self._versao = versao[1]
        self._seguir(chat["continuations"])
        # a primeira opção, "Principais mensagens", esconde comentários; a segunda mostra todos
        try:
            abas = chat["header"]["liveChatHeaderRenderer"]["viewSelector"]["sortFilterSubMenuRenderer"]["subMenuItems"]
            self._proximo = abas[1]["continuation"]["reloadContinuationData"]["continuation"]
        except (KeyError, IndexError, TypeError):
            pass
        self.antigos = [c for c in map(comentario, chat.get("actions", [])) if c]

    def _pedir(self, endereco, corpo=None):
        cabecalho = {"User-Agent": _NAVEGADOR, "Accept-Language": "pt-BR,pt;q=0.9"}
        if corpo is not None:
            corpo, cabecalho["Content-Type"] = json.dumps(corpo).encode(), "application/json"
        with urllib.request.urlopen(urllib.request.Request(endereco, corpo, cabecalho), timeout=15) as r:
            try:
                self.desvio = email.utils.parsedate_to_datetime(r.headers["Date"]).timestamp() - time.time()
            except (TypeError, ValueError):
                pass
            return r.read().decode("utf-8", "replace")

    def _seguir(self, continuacoes):
        self._proximo = next((d["continuation"] for c in continuacoes for d in c.values()
                              if isinstance(d, dict) and "continuation" in d), None)

    def ler(self):
        """Os comentários desde a última leitura, ou None quando a live acabou."""
        if not self._proximo:
            return None
        resposta = json.loads(self._pedir(self._endereco, {
            "context": {"client": {"clientName": "WEB", "clientVersion": self._versao, "hl": "pt", "gl": "BR"}},
            "continuation": self._proximo}))
        chat = resposta.get("continuationContents", {}).get("liveChatContinuation")
        if not chat:
            return None
        self._seguir(chat.get("continuations", []))
        return [c for c in map(comentario, chat.get("actions", [])) if c]


class _Geracao:
    """Um comentário virando som na voz online. Cancelada, apaga o próprio arquivo."""

    def __init__(self, texto, voz, velocidade, pasta):
        self.texto, self.pronta, self.erro, self.cancelada, self.ultima = texto, False, "", False, False
        os.makedirs(pasta, exist_ok=True)      # outra cópia do programa, ao abrir, limpa as pastas de passagem
        numero, self.arquivo = tempfile.mkstemp(".mp3", "fala-", pasta)
        os.close(numero)
        self._trava = threading.Lock()
        threading.Thread(target=self._rodar, args=(voz, velocidade), daemon=True).start()

    def _rodar(self, voz, velocidade):
        erro = ""
        try:
            import edge_tts
            fala = edge_tts.Communicate(self.texto, voz, rate="%+d%%" % velocidade)
            asyncio.run(asyncio.wait_for(fala.save(self.arquivo), 30))
            if not os.path.getsize(self.arquivo):
                erro = "veio vazia"
        except Exception as e:                  # a biblioteca tem erros próprios, e nenhum pode parar a fila
            erro = "%s: %s" % (type(e).__name__, e)
        with self._trava:
            self.erro, self.pronta = erro, True
            if self.cancelada:
                self._limpar()

    def _limpar(self):
        apagar(self.arquivo)
        if self.ultima:
            shutil.rmtree(os.path.dirname(self.arquivo), ignore_errors=True)

    def cancelar(self, ultima=False):
        """ultima: a sessão acabou, e a pasta dela sai junto assim que o arquivo for solto."""
        with self._trava:
            self.cancelada, self.ultima = True, ultima
            if self.pronta:
                self._limpar()


def apagar(arquivo):
    try:
        os.remove(arquivo)
    except OSError:
        pass                                    # ainda aberto por alguém; a pasta inteira sai no fim


class Sessao:
    """Uma live, do conectar ao desconectar.

    tocador: tocar(arquivo, volume), pausar(sim, volume), parar() e tocando(), na linha da janela.
    avisar(texto, falhou): mensagens para a pessoa. acabou(): a sessão terminou sozinha."""

    def __init__(self, video, cfg, tocador, avisar, acabou, criar_chat=Chat):
        self.video, self.cfg, self.tocador, self._avisar, self._acabou = video, cfg, tocador, avisar, acabou
        self._criar_chat = criar_chat
        self.estado, self.pausada, self.lidos = "conectando", False, 0
        self.ultimo = None
        self.recebidos = collections.deque(maxlen=300)
        self._fila, self._trava, self._fim = collections.deque(), threading.Lock(), threading.Event()
        self._avisos, self._desvio = collections.deque(), 0.0
        self._geracao = self._falando = None    # _Geracao; "online" ou WINDOWS
        self._arquivo, self._windows_ate = "", 0.0
        self._windows = None
        os.makedirs(DADOS, exist_ok=True)
        self._pasta = tempfile.mkdtemp(prefix="baixando-live-", dir=DADOS)
        self._captura = threading.Thread(target=self._capturar, daemon=True)
        self._captura.start()

    # ---- na linha de execução da captura
    def _capturar(self):
        espera, inicio, vistos, avisou = 5, None, collections.OrderedDict(), False
        while not self._fim.is_set():
            try:
                chat = self._criar_chat(self.video)
                self._desvio = chat.desvio
                if inicio is None:
                    inicio = time.time() + chat.desvio
                vistos.update((c.id, None) for c in chat.antigos if c.quando <= inicio)
                novos = chat.antigos            # numa reconexão, o que chegou durante a queda ainda vale
                self.estado, avisou = "conectado", False
                self._avisos.append(("Javes Live conectado", False))
                while not self._fim.is_set():
                    self._receber(novos or [], inicio, vistos)
                    if novos is None:
                        self._terminar("A live acabou ou o chat foi fechado")
                        return
                    if self._fim.wait(ESPERA):
                        return
                    novos = chat.ler()
                    espera = 5
            except ErroChat as erro:
                self._terminar("Javes Live: %s" % erro)
                return
            except Exception as erro:           # queda da rede, resposta cortada, bloqueio passageiro
                if self._fim.is_set():
                    return
                logging.warning("Javes Live: %s: %s", type(erro).__name__, erro)
                if not avisou:
                    self._avisos.append(("O chat da live caiu. Vou tentar de novo sozinho", True))
                    avisou = True
            self.estado = "tentando de novo"
            if self._fim.wait(espera):
                return
            espera = min(60, espera * 2)

    def _receber(self, novos, inicio, vistos):
        for c in novos:
            if c.id in vistos:
                continue
            vistos[c.id] = None
            while len(vistos) > VISTOS:
                vistos.popitem(last=False)
            if c.quando <= inicio or not self.permitido(c):
                continue
            with self._trava:
                if self._fim.is_set():
                    return
                self.recebidos.append("%s: %s" % (c.autor, c.texto))
                self._fila.append(c)
                while len(self._fila) > FILA:
                    self._fila.popleft()

    def _terminar(self, texto):
        self._avisos.append((texto, True))
        self.estado = "encerrado"

    # ---- fila
    def permitido(self, c):
        texto = c.texto.casefold()
        return (c.autor.casefold() not in self.cfg["live_autores"] and
                not any(p in texto for p in self.cfg["live_expressoes"]))

    def _vale(self, c):
        return time.time() + self._desvio - c.quando <= IDADE and self.permitido(c)

    def quantos(self):
        with self._trava:
            vale = [c for c in self._fila if self._vale(c)]
            self._fila.clear()
            self._fila.extend(vale)
            return len(vale)

    def limpar(self):
        with self._trava:
            n = len(self._fila)
            self._fila.clear()
        return n

    # ---- na linha da janela
    def passo(self):
        while self._avisos and not self._fim.is_set():
            self._avisar(*self._avisos.popleft())
        if self._fim.is_set():
            return
        quantos = self.quantos()
        if self._falando and not self.pausada and not self._tocando():
            self._parar_fala()
        g = self._geracao
        if g and g.pronta and not self.pausada:
            self._geracao = None
            if not g.erro and self.tocador.tocar(g.arquivo, self.cfg["live_volume"]):
                self._falando, self._arquivo = "online", g.arquivo
            else:
                logging.warning("Voz online do Javes Live: %s", g.erro or "o arquivo não tocou")
                apagar(g.arquivo)
                if time.monotonic() > self._windows_ate + 60:
                    self._avisar("A voz online falhou. Enquanto isso, leio com a voz do Windows", True)
                self._windows_ate = time.monotonic() + 60
                self._falar_windows(g.texto)
        if not self._geracao and not self._falando and not self.pausada and quantos:
            with self._trava:
                c = self._fila.popleft() if self._fila else None
            if c:
                self.ultimo, self.lidos = c, self.lidos + 1
                if self.cfg["live_voz"] == WINDOWS or time.monotonic() < self._windows_ate:
                    self._falar_windows(c.fala)
                else:
                    self._geracao = _Geracao(c.fala, self.cfg["live_voz"], self.cfg["live_velocidade"], self._pasta)
        elif self.estado == "encerrado" and not (self._geracao or self._falando or quantos):
            self._acabou()

    def _falar_windows(self, texto):
        try:
            if self._windows is None:
                self._windows = VozWindows()
            self._windows.falar(texto, self.cfg["live_volume"], self.cfg["live_velocidade"])
            self._falando = WINDOWS
        except OSError as erro:
            logging.warning("Voz do Windows: %s", erro)
            self.pausar(True)
            self._avisar("Nenhuma voz funcionou, e a leitura ficou em pausa. Troque a voz na lista", True)

    def _tocando(self):
        return self._windows.falando() if self._falando == WINDOWS else self.tocador.tocando()

    def _parar_fala(self, fim=False):
        if self._geracao:
            self._geracao.cancelar(fim)
            self._geracao = None
        if self._falando == WINDOWS:
            self._windows.parar()
        elif self._falando:
            self.tocador.parar()
            apagar(self._arquivo)
        self._falando = None

    def pausar(self, sim):
        self.pausada = sim
        if self._falando == WINDOWS:
            self._windows.pausar(sim)
        elif self._falando:
            self.tocador.pausar(sim, self.cfg["live_volume"])

    def pular(self):
        """Devolve False se nada estava sendo lido."""
        tinha = bool(self._falando or self._geracao)
        self._parar_fala()
        return tinha

    def mudou_volume(self):
        if self._falando == WINDOWS:
            self._windows.volume(self.cfg["live_volume"])
        elif self._falando:
            self.tocador.pausar(self.pausada, self.cfg["live_volume"])

    def descricao(self):
        n = self.quantos()
        return "%s%s, %s na fila, %d lido%s" % (
            self.estado, ", em pausa" if self.pausada else "", n or "nenhum", self.lidos, "" if self.lidos == 1 else "s")

    def fechar(self):
        self._fim.set()
        self.limpar()
        self._parar_fala(True)
        self.recebidos.clear()
        if self._windows:
            self._windows.fechar()
        shutil.rmtree(self._pasta, ignore_errors=True)
