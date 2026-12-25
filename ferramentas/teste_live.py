"""Javes Live: as regras da fila com um chat de mentira e, com "real", o YouTube e a voz de verdade.

    teste_live.py [real]
"""
import ctypes
import os
import re
import struct
import sys
import tempfile
import time
import urllib.error

os.environ.setdefault("JAVES_DADOS", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
from javes import live  # noqa: E402
from javes.config import PADRAO  # noqa: E402

falhas, numero = [], [0]


def ok(nome, certo):
    print("OK   " if certo else "FALHA", nome, flush=True)
    if not certo:
        falhas.append(nome)


def acao(autor, texto, quando=None, valor="", codigo=None, extras=()):
    numero[0] += 1
    c = {"id": codigo or "id%d" % numero[0], "authorName": {"simpleText": autor},
         "timestampUsec": str(int((quando or time.time()) * 1e6)), "message": {"runs": [{"text": texto}, *extras]}}
    if valor:
        c["purchaseAmountText"] = {"simpleText": valor}
    return {"addChatItemAction": {"item": {"liveChatPaidMessageRenderer" if valor else "liveChatTextMessageRenderer": c}}}


class ChatFalso:
    """Um canal de entrada: o teste põe em lotes o que o YouTube mandaria."""
    aberturas, lotes, antes, quebrar, desvio_dele = 0, [], [], None, 0.0

    def __init__(self, video):
        type(self).aberturas += 1
        if self.quebrar:
            raise self.quebrar
        self.desvio, self.antigos = self.desvio_dele, [live.comentario(a) for a in self.antes]

    def ler(self):
        if self.quebrar:
            raise self.quebrar
        if not self.lotes:
            return []
        lote = self.lotes.pop(0)
        return lote if lote is None else [c for c in map(live.comentario, lote) if c]


class TocadorFalso:
    def __init__(self):
        self.tocados, self.agora, self.pausado = [], None, False

    def tocar(self, arquivo, volume):
        self.agora = arquivo
        self.tocados.append(arquivo)
        return os.path.isfile(arquivo)

    def pausar(self, sim, volume):
        self.pausado = sim

    def parar(self):
        self.agora = None

    def tocando(self):
        return bool(self.agora)


class GeracaoFalsa(live._Geracao):
    textos, erro_dela, lenta = [], "", False

    def _rodar(self, voz, velocidade):
        self.textos.append(self.texto)
        while self.lenta and not self.cancelada:
            time.sleep(0.01)
        with open(self.arquivo, "wb") as f:
            f.write(b"x")
        with self._trava:
            self.erro, self.pronta = self.erro_dela, True
            if self.cancelada:
                self._limpar()


class VozFalsa:
    ditos = []

    def falar(self, texto, volume, velocidade):
        self.ditos.append(texto)
        self.ate = time.time() + 0.05

    def falando(self):
        return time.time() < self.ate

    def __getattr__(self, nome):
        return lambda *a: None


avisos, acabou, tocador = [], [], TocadorFalso()
Real, live.VozWindows = live.VozWindows, VozFalsa
GeracaoReal, live._Geracao, live.ESPERA = live._Geracao, GeracaoFalsa, 0.05


def nova(**cfg):
    ChatFalso.lotes, ChatFalso.antes, ChatFalso.quebrar, ChatFalso.desvio_dele, ChatFalso.aberturas = [], [], None, 0.0, 0
    GeracaoFalsa.textos, GeracaoFalsa.erro_dela, GeracaoFalsa.lenta = [], "", False
    VozFalsa.ditos = []
    avisos.clear(), acabou.clear(), tocador.tocados.clear()
    tocador.agora = None
    return dict(PADRAO, **cfg)


def abrir(cfg):
    return live.Sessao("a" * 11, cfg, tocador, lambda t, f: avisos.append(t), lambda: acabou.append(1), ChatFalso)


def andar(s, segundos=0.3, terminar=True):
    fim = time.time() + segundos
    while time.time() < fim:
        s.passo()
        if terminar and tocador.agora and not s.pausada:
            tocador.agora = None
        time.sleep(0.01)


I = "dQw4w9WgXcQ"
for t in (I, "https://www.youtube.com/watch?v=%s&t=3" % I, "youtube.com/live/%s?si=abc" % I, "https://youtu.be/%s?si=x" % I,
          "https://m.youtube.com/watch?app=desktop&v=" + I, " https://www.youtube.com/live_chat?is_popout=1&v=%s " % I):
    ok("código de " + t.strip(), live.achar_id(t) == I)
ok("recusa o que não é live", not any(map(live.achar_id, ("", "oi", I + "x", "https://www.youtube.com/@canal/live",
                                                          "https://exemplo.com/watch?v=" + I, "https://youtu.be/" + I + "zz"))))
c = live.comentario(acao("@ana-1", "olha https://x.com/y kkkkkkkkkkkk ", extras=[{"emoji": {"emojiId": "😀"}}, {
    "emoji": {"isCustomEmoji": True, "shortcuts": [":gato:"]}}]))
ok("texto limpo para a voz", c.fala == "ana-1 diz: olha link kkkkk" and c.texto.endswith("😀:gato:"))
ok("só emojis", live.comentario(acao("Bia", "😀😀")).fala == "Bia mandou emojis")
ok("doação", live.comentario(acao("Caio", "boa", valor="R$ 10,00")).fala == "Caio enviou R$ 10,00. boa")
ok("outras ações não são comentários", live.comentario({"removeChatItemAction": {}}) is None)

cfg = nova()
velho = acao("Velho", "antes", time.time() - 5)
ChatFalso.antes = [velho]
s = abrir(cfg)
andar(s)
ok("conecta e avisa", s.estado == "conectado" and avisos == ["Javes Live conectado"])
repetido = acao("Rê", "um")
ChatFalso.lotes = [[velho, acao("Atrasado", "x", time.time() - 20), repetido], [repetido, acao("Rui", "dois")]]
andar(s, 0.5)
ok("lê só os novos, sem repetir, em ordem", GeracaoFalsa.textos == ["Rê diz: um", "Rui diz: dois"])
ok("apaga cada arquivo depois de ler", not os.listdir(s._pasta) and len(tocador.tocados) == 2)
s.pausar(True)
ChatFalso.lotes = [[acao("P%d" % n, "oi") for n in range(40)]]
andar(s)
ok("em pausa não lê, e a fila guarda os 30 mais novos", len(GeracaoFalsa.textos) == 2 and s.quantos() == 30 and s._fila[0].autor == "P10")
cfg["live_autores"], cfg["live_expressoes"] = ["p10"], []
ok("bloquear alguém tira o que já estava na fila", s.quantos() == 29)
s._desvio += 31
ok("vence depois de 30 segundos, mesmo em pausa", s.quantos() == 0)
s._desvio -= 31
ChatFalso.lotes = [[acao("Zé", "Que SPAM feio"), acao("@P10", "oi"), acao("Bom", "certo")]]
cfg["live_expressoes"] = ["spam"]
andar(s)
ok("filtros antes de entrar", [x.autor for x in s._fila] == ["Bom"])
ok("limpar", s.limpar() == 1 and s.quantos() == 0)
s.pausar(False)
ChatFalso.lotes = [[acao("A", "primeiro"), acao("B", "segundo")]]
andar(s, 0.3, terminar=False)
ok("um por vez", GeracaoFalsa.textos[-1] == "A diz: primeiro" and bool(tocador.agora))
s.pausar(True)
ok("pausa a fala no meio", tocador.pausado)
s.pausar(False)
ok("pular corta e vai para o próximo", s.pular())
andar(s, 0.2, terminar=False)
ok("o próximo veio", GeracaoFalsa.textos[-1] == "B diz: segundo")
GeracaoFalsa.lenta = True
s.pular()
ChatFalso.lotes = [[acao("C", "gerando")]]
andar(s, 0.3)
pasta, g = s._pasta, s._geracao
t0 = time.time()
s.fechar()
ok("desconectar no meio da geração é imediato", time.time() - t0 < 0.2 and g is not None)
time.sleep(0.3)
n = len(tocador.tocados)
ChatFalso.lotes = [[acao("Fantasma", "x")]]
andar(s, 0.2)
ok("nada da live antiga aparece, e a pasta some", len(tocador.tocados) == n and not os.path.exists(pasta) and not s.recebidos)

cfg = nova()
GeracaoFalsa.erro_dela = "sem rede"
s = abrir(cfg)
andar(s)
ChatFalso.lotes = [[acao("D", "um"), acao("E", "dois")]]
andar(s, 0.6)
ok("voz online falhou: lê com a do Windows e avisa uma vez",
   VozFalsa.ditos == ["D diz: um", "E diz: dois"] and sum("falhou" in a for a in avisos) == 1)
ChatFalso.lotes = [[acao("F", "tchau")], None]
andar(s, 0.6)
ok("a live acabou: lê o que falta e encerra", VozFalsa.ditos[-1] == "F diz: tchau" and acabou and "acabou" in avisos[-1])
s.fechar()

cfg = nova()
s = abrir(cfg)
andar(s)
real_wait, esperas = s._fim.wait, []
s._fim.wait = lambda t=None: (esperas.append(t) if t and t >= 5 else None, real_wait(0.05))[1]
ChatFalso.quebrar = urllib.error.URLError("caiu")
andar(s, 0.8)
ok("queda: 5 segundos e dobra até 60", esperas[:6] == [5, 10, 20, 40, 60, 60] and s.estado == "tentando de novo")
ok("avisa a queda uma vez só", sum("caiu" in a for a in avisos) == 1)
durante = acao("G", "durante a queda")
ChatFalso.antes, ChatFalso.quebrar = [durante], None
andar(s, 0.5)
ok("volta sozinho e lê o que chegou na queda", s.estado == "conectado" and GeracaoFalsa.textos == ["G diz: durante a queda"])
ChatFalso.quebrar = urllib.error.URLError("caiu")
andar(s, 0.2)
s.fechar()
n = ChatFalso.aberturas
time.sleep(0.3)
ok("desconectar cancela as tentativas", ChatFalso.aberturas <= n + 1 and not s._captura.is_alive())

cfg = nova()
ChatFalso.quebrar = live.ErroChat("O chat está desativado")
s = abrir(cfg)
andar(s)
ok("chat indisponível avisa e encerra", "desativado" in avisos[0] and acabou and ChatFalso.aberturas == 1)
s.fechar()
cfg = nova()
ChatFalso.desvio_dele = -600.0                  # o relógio do computador está 10 minutos adiantado
s = abrir(cfg)
andar(s)
ChatFalso.lotes = [[acao("H", "oi", time.time() - 599)]]
andar(s)
ok("relógio errado não atrapalha", GeracaoFalsa.textos == ["H diz: oi"])
s.fechar()

if "real" in sys.argv:
    live._Geracao, live.ESPERA = GeracaoReal, 2
    for velocidade in (0, 50):
        g = live._Geracao("Maria diz: Feliz Natal, pessoal!", "pt-BR-AntonioNeural", velocidade, tempfile.gettempdir())
        fim = time.time() + 32
        while not g.pronta and time.time() < fim:
            time.sleep(0.05)
        print("voz online:", os.path.getsize(g.arquivo), g.erro)
        ok("voz online em %+d%%" % velocidade, g.pronta and not g.erro and os.path.getsize(g.arquivo) > 5000)
    try:
        # o servidor de testes não tem placa de som, então ela fala para um arquivo WAV
        def guid(texto):
            g = ctypes.create_string_buffer(16)
            ctypes.WinDLL("ole32").CLSIDFromString("{%s}" % texto, g)
            return g

        def chamar(objeto, n, tipos, *valores):
            tabela = ctypes.cast(objeto, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
            r = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *tipos)(tabela[n])(objeto, *valores)
            if r < 0:
                raise OSError("0x%08X" % (r & 0xFFFFFFFF))

        def falar(texto, velocidade, parar=False):
            wav = os.path.join(tempfile.gettempdir(), "voz.wav")
            saida = ctypes.c_void_p()
            P = ctypes.c_void_p
            if ctypes.WinDLL("ole32").CoCreateInstance(guid("715D9C59-4442-11D2-9605-00C04F8EE628"), None, 23,
                                                       guid("12E3CCA9-7518-44C5-A5E7-BA5A79CB929E"), ctypes.byref(saida)) < 0:
                raise OSError("sem SpStream")
            formato = ctypes.create_string_buffer(struct.pack("<HHIIHHH", 1, 1, 22050, 44100, 2, 16, 0))
            chamar(saida, 17, [ctypes.c_wchar_p, ctypes.c_int, P, P, ctypes.c_uint64], wav, 3,
                   guid("C31ADBAE-527F-4FF5-A230-F62BB61FF70C"), formato, 0)
            chamar(v._voz, 13, [P, ctypes.c_int], saida, 1)
            v.falar(texto, 100, velocidade)
            comecou = v.falando()
            if parar:
                v.pausar(True)
                v.pausar(False)
                v.parar()
            fim = time.time() + 20
            while v.falando() and time.time() < fim:
                time.sleep(0.02)
            chamar(saida, 18, [])
            return comecou, v.falando(), os.path.getsize(wav)

        v = Real()
        frase = "Maria diz: Feliz Natal, pessoal! " * 4
        normal, rapida, cortada = falar(frase, 0), falar(frase, 100), falar(frase * 30, 0, True)
        print("voz do Windows:", normal, rapida, cortada)
        ok("voz do Windows fala, e a velocidade muda", normal[0] and not normal[1] and normal[2] > 100000 > 0 and rapida[2] < normal[2] * 0.7)
        ok("voz do Windows para quando mandam", not cortada[1] and cortada[2] < normal[2] * 20)
        v.fechar()
    except OSError as e:
        print("voz do Windows:", e)
        ok("voz do Windows", False)
    try:
        live.Chat("jNQXAC9IVRw")
        ok("vídeo comum não tem chat", False)
    except live.ErroChat as e:
        print(ascii(str(e)))
        ok("vídeo comum não tem chat", True)
    try:
        live.Chat("aaaaaaaaaaa")
        ok("código que não existe", False)
    except live.ErroChat as e:
        print(ascii(str(e)))
        ok("código que não existe", True)
    import urllib.request
    achadas = []
    for canal in ("LofiGirl", "CNNbrasil", "jovempannews", "aljazeeraenglish"):
        pedido = urllib.request.Request("https://www.youtube.com/@%s/live" % canal, headers={"User-Agent": live._NAVEGADOR})
        m = re.search(r'"currentVideoEndpoint":.{0,400}?"videoId":"([\w-]{11})"', urllib.request.urlopen(pedido, timeout=20).read().decode("utf-8", "replace"))
        if m:
            achadas.append(m[1])
    print("lives:", achadas)
    leram = 0
    for v in achadas:
        cfg = nova()
        comeco = time.time()
        s = live.Sessao(v, cfg, tocador, lambda t, f: avisos.append(t), lambda: acabou.append(1))
        andar(s, 40)
        print(v, s.descricao(), "recebidos", len(s.recebidos), "tocados", len(tocador.tocados), [ascii(a) for a in avisos],
              "relógio %+.1f s" % s._desvio)
        if s.ultimo:
            print("   último:", ascii(s.ultimo.fala)[:120])
        leram += s.lidos
        ok("live de verdade " + v, s.estado == "conectado")
        s.fechar()
    ok("leu comentários de verdade", leram >= 3 and len(achadas) >= 2)
sys.stdout.flush()
os._exit(1 if falhas else 0)
