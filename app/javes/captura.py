"""Áudio do computador ao vivo.

A DLL do TeamTalk transmite qualquer endereço que o FFmpeg abra. Então este
módulo captura o som e o oferece em um endereço local, só para este computador.
O microfone continua separado, na transmissão de voz normal.

Um programa:  Placasom.exe, da Mini Mesa de Som.
Tudo menos este programa:  a mesma API do Windows, no modo que exclui um processo.
Tudo menos este e o leitor de telas:  o Windows só exclui um processo, então cada programa que
toca som é capturado sozinho, e a soma é feita aqui.
"""
import array
import collections
import ctypes
import logging
import operator
import os
import secrets
import socket
import struct
import subprocess
import threading
import time
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .modificador import Volume
from .pastas import EXTERNOS

TAXA = 48000
QUADRO = 8                       # float32 estéreo
PLACASOM = os.path.join(EXTERNOS, "Placasom.exe")
DURACOES = (200000, 100000, 0)   # em unidades de 100 ns; o exemplo da Microsoft usa a primeira
LOOPBACK = 0x00020000            # AUDCLNT_STREAMFLAGS_LOOPBACK
SEM_JANELA = 0x08000000          # CREATE_NO_WINDOW


class ErroCaptura(Exception):
    pass


# ------------------------------------------------------------ lista de programas
def programas_abertos():
    """Programas com janela aberta, como [(pid, "Título, programa.exe")]."""
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    dwmapi = ctypes.windll.dwmapi
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    tipo = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    achados = {}

    def pid_de(janela):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(janela), ctypes.byref(pid))
        return pid.value

    def nome_de(pid):
        processo = kernel32.OpenProcess(0x1000, False, pid)
        if not processo:
            return ""
        try:
            buf, tam = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(processo, 0, buf, ctypes.byref(tam)):
                return os.path.basename(buf.value)
            return ""
        finally:
            kernel32.CloseHandle(processo)

    def ver(janela, _):
        j = wintypes.HWND(janela)
        tamanho = user32.GetWindowTextLengthW(j)
        if not user32.IsWindowVisible(j) or not tamanho or user32.GetWindow(j, 4):
            return True
        oculta = wintypes.DWORD()
        dwmapi.DwmGetWindowAttribute(j, 14, ctypes.byref(oculta), 4)
        if oculta.value:
            return True
        titulo = ctypes.create_unicode_buffer(tamanho + 1)
        user32.GetWindowTextW(j, titulo, tamanho + 1)
        pid = pid_de(janela)
        nome = nome_de(pid)
        if nome.lower() == "applicationframehost.exe":
            # aplicativos da Microsoft Store: o processo de verdade está na janela filha
            filhas = []

            def filha(h, _p):
                if pid_de(h) != pid:
                    filhas.append(pid_de(h))
                return True
            user32.EnumChildWindows(j, tipo(filha), 0)
            if filhas:
                pid = filhas[0]
                nome = nome_de(pid)
        if pid and pid != os.getpid() and nome.lower() not in ("explorer.exe", "textinputhost.exe"):
            achados.setdefault(pid, "%s, %s" % (titulo.value, nome) if nome else titulo.value)
        return True

    user32.EnumWindows(tipo(ver), 0)
    return sorted(achados.items(), key=lambda i: i[1].casefold())


# ------------------------------------------------------------------ fontes de som
class _Fonte:
    """Guarda o som capturado até o servidor pedir. Descarta o velho se acumular."""
    LIMITE = TAXA * QUADRO // 2      # meio segundo

    def __init__(self):
        self._pedacos, self._tamanho = collections.deque(), 0
        self._trava = threading.Lock()
        self.erro = ""
        self.destino = None              # se houver, recebe o som direto, sem passar pela fila
        self.parada = threading.Event()

    def por(self, dados):
        destino = self.destino
        if destino:
            destino(dados)
            return
        with self._trava:
            self._pedacos.append(dados)
            self._tamanho += len(dados)
            while self._tamanho > self.LIMITE and len(self._pedacos) > 1:
                self._tamanho -= len(self._pedacos.popleft())

    def tirar(self):
        with self._trava:
            tudo = b"".join(self._pedacos)
            self._pedacos.clear()
            self._tamanho = 0
        return tudo


class FontePrograma(_Fonte):
    def __init__(self, pid):
        super().__init__()
        try:
            self.processo = subprocess.Popen(
                [PLACASOM, "--capture", str(TAXA), str(pid)], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=SEM_JANELA)
        except OSError as erro:
            raise ErroCaptura("Não consegui abrir o Placasom: %s" % erro) from erro
        threading.Thread(target=self._ler, daemon=True).start()
        # o Placasom termina logo quando não consegue capturar
        try:
            self.processo.wait(0.4)
        except subprocess.TimeoutExpired:
            return
        raise ErroCaptura(self._motivo())

    def _motivo(self):
        try:
            texto = self.processo.stderr.read().decode("utf-8", "replace").strip()
        except (OSError, ValueError):
            texto = ""
        return texto or "a captura do programa parou"

    def _ler(self):
        resto = b""
        while not self.parada.is_set():
            dados = self.processo.stdout.read1(8192)
            if not dados:
                break
            resto += dados
            corte = len(resto) - len(resto) % QUADRO
            if corte:
                self.por(resto[:corte])
                resto = resto[corte:]
        if not self.parada.is_set():
            self.erro = "O programa fechou ou parou de fornecer som"

    def fechar(self):
        self.parada.set()
        if self.processo.poll() is None:
            self.processo.kill()
        self.processo.wait(2)


class _GUID(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]

    def __init__(self, texto):
        p = texto.split("-")
        super().__init__(int(p[0], 16), int(p[1], 16), int(p[2], 16),
                         (ctypes.c_ubyte * 8)(*bytes.fromhex(p[3] + p[4])))


IID_IUnknown = _GUID("00000000-0000-0000-C000-000000000046")
IID_IAgileObject = _GUID("94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90")
IID_Handler = _GUID("41D949AB-9862-444A-80F6-C261334DA5EB")
IID_IAudioClient = _GUID("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2")
IID_IAudioCaptureClient = _GUID("C8ADBD64-E71E-48A0-A4DE-185C395CD317")
IID_IMMDeviceEnumerator = _GUID("A95664D2-9614-4F35-A746-DE8DB63617E6")
CLSID_Aparelhos = _GUID("BCDE0395-E52F-467C-8E3D-C4579291692E")
IID_IAudioSessionManager2 = _GUID("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")
IID_IAudioSessionControl2 = _GUID("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D")
HR = ctypes.c_int32              # HRESULT sem exceção automática
PV = ctypes.c_void_p


class _PropBlob(ctypes.Structure):      # PROPVARIANT com VT_BLOB, 64 bits
    _fields_ = [("vt", ctypes.c_uint16), ("r", ctypes.c_uint16 * 3), ("tam", ctypes.c_uint32), ("dados", PV)]


class _Ativacao(ctypes.Structure):      # AUDIOCLIENT_ACTIVATION_PARAMS
    _fields_ = [("tipo", ctypes.c_int), ("pid", ctypes.c_uint32), ("modo", ctypes.c_int)]


class _Formato(ctypes.Structure):       # WAVEFORMATEX
    _pack_ = 1
    _fields_ = [("tag", ctypes.c_uint16), ("canais", ctypes.c_uint16), ("taxa", ctypes.c_uint32),
                ("bytes_s", ctypes.c_uint32), ("bloco", ctypes.c_uint16), ("bits", ctypes.c_uint16),
                ("extra", ctypes.c_uint16)]


def _com(objeto, indice, *tipos):
    """O método de número `indice` de um objeto COM, pronto para chamar."""
    tabela = ctypes.cast(objeto, ctypes.POINTER(ctypes.POINTER(PV)))[0]
    funcao = ctypes.WINFUNCTYPE(HR, PV, *tipos)(tabela[indice])
    return lambda *a: funcao(objeto, *a)


def _conferir(hr, etapa):
    if hr < 0:
        raise ErroCaptura("%s (código 0x%08X)" % (etapa, hr & 0xFFFFFFFF))


class _Retorno:
    """Objeto COM mínimo que recebe o aviso de que a captura foi ativada."""
    _vivos = []       # o Windows pode chamar tarde, então o objeto não pode sumir

    def __init__(self):
        self.pronto, self.cliente, self.hr = threading.Event(), PV(), -1
        P = ctypes.WINFUNCTYPE
        self._f = (P(HR, PV, ctypes.POINTER(_GUID), ctypes.POINTER(PV))(self._consultar),
                   P(ctypes.c_uint32, PV)(lambda _s: 2), P(ctypes.c_uint32, PV)(lambda _s: 1),
                   P(HR, PV, PV)(self._ativou))
        self._tabela = (PV * 4)(*[ctypes.cast(f, PV) for f in self._f])
        self._objeto = PV(ctypes.addressof(self._tabela))
        self.ponteiro = PV(ctypes.addressof(self._objeto))
        _Retorno._vivos.append(self)

    def _consultar(self, _s, iid, saida):
        if bytes(iid[0]) in (bytes(IID_IUnknown), bytes(IID_IAgileObject), bytes(IID_Handler)):
            saida[0] = self.ponteiro.value
            return 0
        saida[0] = None
        return ctypes.c_int32(0x80004002).value

    def _ativou(self, _s, operacao):
        resultado, objeto = HR(-1), PV()
        hr = _com(PV(operacao), 3, ctypes.POINTER(HR), ctypes.POINTER(PV))(
            ctypes.byref(resultado), ctypes.byref(objeto))
        self.hr = hr if hr < 0 else resultado.value
        self.cliente = objeto
        self.pronto.set()
        return 0


def _ativar(pid, menos):
    """menos: 1 captura todos menos o processo e os filhos dele; 0 captura só eles."""
    ativacao = _Ativacao(1, pid, menos)
    prop = _PropBlob(65, (ctypes.c_uint16 * 3)(), ctypes.sizeof(ativacao),
                     ctypes.cast(ctypes.pointer(ativacao), PV))
    return _ativar_interface("VAD\\Process_Loopback", ctypes.byref(prop))


def _ativar_interface(caminho, prop):
    retorno, operacao = _Retorno(), PV()
    try:
        funcao = ctypes.WinDLL("mmdevapi").ActivateAudioInterfaceAsync
    except (OSError, AttributeError) as erro:
        raise ErroCaptura("este Windows não tem a captura de programas") from erro
    funcao.restype = HR
    funcao.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(_GUID), PV, PV, ctypes.POINTER(PV)]
    _conferir(funcao(caminho, ctypes.byref(IID_IAudioClient), prop,
                     retorno.ponteiro, ctypes.byref(operacao)), "o Windows recusou a captura")
    if not retorno.pronto.wait(8):
        raise ErroCaptura("o Windows não respondeu ao pedido de captura")
    _com(operacao, 2)()                          # Release
    _conferir(retorno.hr, "o Windows recusou a captura")
    return retorno.cliente


class _Processo(_Fonte):
    def __init__(self, pid, menos):
        super().__init__()
        self._alvo = pid, menos
        self._pronta = threading.Event()
        self._thread = threading.Thread(target=self._capturar, daemon=True)
        self._thread.start()
        self._pronta.wait(12)
        if self.erro or not self._pronta.is_set():
            self.parada.set()
            raise ErroCaptura(self.erro or "a captura não respondeu")

    def _capturar(self):
        ole32, kernel32 = ctypes.WinDLL("ole32"), ctypes.WinDLL("kernel32")
        kernel32.CreateEventW.restype = wintypes.HANDLE
        kernel32.CreateEventW.argtypes = [PV, wintypes.BOOL, wintypes.BOOL, PV]
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        ole32.CoInitializeEx(None, 0)
        cliente = servico = None
        evento = kernel32.CreateEventW(None, False, False, None)
        try:
            formato = _Formato(3, 2, TAXA, TAXA * QUADRO, QUADRO, 32, 0)
            # LOOPBACK, EVENTCALLBACK, AUTOCONVERTPCM e SRC_DEFAULT_QUALITY
            flags = LOOPBACK | 0x00040000 | 0x80000000 | 0x08000000
            hr = -1
            for duracao in DURACOES:      # um cliente novo a cada tentativa
                if cliente:
                    _com(cliente, 2)()
                cliente = _ativar(*self._alvo)
                hr = _com(cliente, 3, ctypes.c_int, ctypes.c_uint32, ctypes.c_int64, ctypes.c_int64, PV, PV)(
                    0, flags, duracao, 0, ctypes.byref(formato), None)
                if hr >= 0:
                    break
            _conferir(hr, "não consegui preparar a captura")
            _conferir(_com(cliente, 13, wintypes.HANDLE)(evento), "não consegui preparar o aviso de som")
            servico = PV()
            _conferir(_com(cliente, 14, ctypes.POINTER(_GUID), ctypes.POINTER(PV))(
                ctypes.byref(IID_IAudioCaptureClient), ctypes.byref(servico)), "não consegui ler o som")
            proximo = _com(servico, 5, ctypes.POINTER(ctypes.c_uint32))
            pegar = _com(servico, 3, ctypes.POINTER(PV), ctypes.POINTER(ctypes.c_uint32),
                         ctypes.POINTER(ctypes.c_uint32), PV, PV)
            soltar = _com(servico, 4, ctypes.c_uint32)
            _conferir(_com(cliente, 10)(), "não consegui iniciar a captura")
            self._pronta.set()
            quantos, dados, marcas = ctypes.c_uint32(), PV(), ctypes.c_uint32()
            while not self.parada.is_set():
                kernel32.WaitForSingleObject(evento, 200)
                while True:
                    _conferir(proximo(ctypes.byref(quantos)), "a captura parou")
                    if not quantos.value:
                        break
                    _conferir(pegar(ctypes.byref(dados), ctypes.byref(quantos), ctypes.byref(marcas), None, None),
                              "a captura parou")
                    n = quantos.value * QUADRO
                    self.por(bytes(n) if marcas.value & 2 else ctypes.string_at(dados, n))
                    soltar(quantos.value)
            _com(cliente, 11)()
        except ErroCaptura as erro:
            self.erro = str(erro)
        finally:
            for objeto in (servico, cliente):
                if objeto:
                    _com(objeto, 2)()
            kernel32.CloseHandle(evento)
            ole32.CoUninitialize()
            self._pronta.set()

    def fechar(self):
        self.parada.set()
        self._thread.join(2)


class FonteTudo(_Processo):
    """Todo o som do computador, menos o deste programa e dos que ele abriu."""

    def __init__(self):
        super().__init__(os.getpid(), 1)


# ------------------------------------------------------------ sem o leitor de telas
# começo do nome do programa: NVDA, JAWS, Narrador, ZoomText, SuperNova e Virtual Vision
LEITORES = ("nvda", "jfw", "fssynth", "narrator", "zoomtext", "zt.", "ztext", "snova", "supernova", "virtualvision", "vvision")


class _Entrada(ctypes.Structure):       # PROCESSENTRY32W
    _fields_ = [("tam", wintypes.DWORD), ("uso", wintypes.DWORD), ("pid", wintypes.DWORD), ("pilha", ctypes.c_size_t),
                ("modulo", wintypes.DWORD), ("linhas", wintypes.DWORD), ("pai", wintypes.DWORD),
                ("prioridade", ctypes.c_long), ("marcas", wintypes.DWORD), ("nome", ctypes.c_wchar * 260)]


def _processos():
    """{pid: (pid do pai, nome em minúsculas)}"""
    k = ctypes.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Entrada)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    foto, e, r = k.CreateToolhelp32Snapshot(2, 0), _Entrada(), {}
    e.tam = ctypes.sizeof(e)
    if foto in (None, PV(-1).value):
        raise ErroCaptura("o Windows não listou os programas")
    try:
        tem = k.Process32FirstW(foto, ctypes.byref(e))
        while tem:
            r[e.pid] = e.pai, e.nome.lower()
            tem = k.Process32NextW(foto, ctypes.byref(e))
    finally:
        k.CloseHandle(foto)
    return r


def _ascendentes(pid, processos):
    vistos = set()
    while pid in processos and pid not in vistos:
        vistos.add(pid)
        pid = processos[pid][0]
        if pid:
            yield pid


def escolher_programas(tocando, processos, eu):
    """Quais processos capturar, dos que têm som. Cada um leva os filhos junto, então quem é pai deste
    programa ou do leitor fica de fora, e quem já vai com o pai não entra de novo."""
    leitores = {p for p, (_, nome) in processos.items() if nome.startswith(LEITORES)}
    fora = {0, eu} | leitores
    for p in (eu, *leitores):
        fora.update(_ascendentes(p, processos))
    bons = {p for p in tocando if p in processos and p not in fora}
    return {p for p in bons if not bons.intersection(_ascendentes(p, processos))}


def _soltar(*objetos):
    for o in objetos:
        if o:
            _com(o, 2)()


def _tocando():
    """Os processos com som aberto, em todas as saídas do computador. A linha precisa estar com o COM aberto."""
    enumerador, aparelhos, r = PV(), PV(), set()
    quantos, pid = ctypes.c_uint32(), ctypes.c_uint32()
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoCreateInstance.restype = HR
    ole32.CoCreateInstance.argtypes = [ctypes.POINTER(_GUID), PV, wintypes.DWORD, ctypes.POINTER(_GUID), ctypes.POINTER(PV)]
    _conferir(ole32.CoCreateInstance(ctypes.byref(CLSID_Aparelhos), None, 23, ctypes.byref(IID_IMMDeviceEnumerator),
                                     ctypes.byref(enumerador)), "não consegui listar os aparelhos de som")
    try:
        _conferir(_com(enumerador, 3, ctypes.c_int, wintypes.DWORD, ctypes.POINTER(PV))(0, 1, ctypes.byref(aparelhos)),
                  "não consegui listar os aparelhos de som")
        _com(aparelhos, 3, ctypes.POINTER(ctypes.c_uint32))(ctypes.byref(quantos))
        for n in range(quantos.value):
            aparelho, gerente, sessoes, total = PV(), PV(), PV(), ctypes.c_int()
            # um aparelho que acabou de ser desligado falha, e os outros continuam valendo
            if (_com(aparelhos, 4, ctypes.c_uint32, ctypes.POINTER(PV))(n, ctypes.byref(aparelho)) >= 0
                    and _com(aparelho, 3, ctypes.POINTER(_GUID), wintypes.DWORD, PV, ctypes.POINTER(PV))(
                        ctypes.byref(IID_IAudioSessionManager2), 23, None, ctypes.byref(gerente)) >= 0
                    and _com(gerente, 5, ctypes.POINTER(PV))(ctypes.byref(sessoes)) >= 0):
                _com(sessoes, 3, ctypes.POINTER(ctypes.c_int))(ctypes.byref(total))
                for s in range(total.value):
                    sessao, controle, estado = PV(), PV(), ctypes.c_int(2)
                    if (_com(sessoes, 4, ctypes.c_int, ctypes.POINTER(PV))(s, ctypes.byref(sessao)) >= 0
                            and _com(sessao, 0, ctypes.POINTER(_GUID), ctypes.POINTER(PV))(
                                ctypes.byref(IID_IAudioSessionControl2), ctypes.byref(controle)) >= 0):
                        _com(controle, 3, ctypes.POINTER(ctypes.c_int))(ctypes.byref(estado))
                        # 2 é sessão encerrada. A parada entra, para o começo do som não se perder
                        if estado.value != 2 and _com(controle, 14, ctypes.POINTER(ctypes.c_uint32))(ctypes.byref(pid)) >= 0:
                            r.add(pid.value)
                    _soltar(controle, sessao)
            _soltar(sessoes, gerente, aparelho)
    finally:
        _soltar(aparelhos, enumerador)
    return r


class FonteSemLeitor(_Fonte):
    """Todo o som do computador, menos o deste programa e o do leitor de telas."""
    FOLGA, SOBRA = TAXA // 25 * QUADRO, TAXA // 6 * QUADRO         # 40 ms para começar; acima de 166 é atraso
    OLHAR = 0.4                                                    # de quanto em quanto tempo procura programas

    def __init__(self):
        super().__init__()
        self._partes, self._trava_partes = {}, threading.Lock()    # pid: [fonte, som guardado, se já começou]
        self._pronta = threading.Event()
        # se este Windows não captura programas, falha aqui, e não em silêncio
        _Processo(os.getpid(), 0).fechar()
        self._linhas = [threading.Thread(target=f, daemon=True) for f in (self._olhar, self._somar)]
        self._linhas[0].start()
        self._pronta.wait(12)
        if self.erro or not self._pronta.is_set():
            self.parada.set()
            raise ErroCaptura(self.erro or "a captura não respondeu")
        self._linhas[1].start()

    def _olhar(self):
        ole32 = ctypes.WinDLL("ole32")
        ole32.CoInitializeEx(None, 0)
        recusados = set()
        try:
            while not self.parada.is_set():
                try:
                    quero = escolher_programas(_tocando(), _processos(), os.getpid())
                except (ErroCaptura, OSError) as erro:
                    if not self._pronta.is_set():
                        self.erro = str(erro)
                        return
                    logging.warning("Programas com som: %s", erro)
                    self.parada.wait(2)
                    continue
                recusados &= quero
                for pid in [p for p, parte in self._partes.items() if p not in quero or parte[0].erro]:
                    with self._trava_partes:
                        fonte = self._partes.pop(pid)[0]
                    fonte.fechar()
                for pid in quero - self._partes.keys() - recusados:
                    if self.parada.is_set():
                        break
                    try:
                        fonte = _Processo(pid, 0)
                    except ErroCaptura as erro:                    # um programa protegido não derruba os outros
                        logging.warning("Sem o som do processo %d: %s", pid, erro)
                        recusados.add(pid)
                        continue
                    with self._trava_partes:
                        self._partes[pid] = [fonte, bytearray(), False]
                self._pronta.set()
                self.parada.wait(self.OLHAR)
        finally:
            for fonte, *_ in self._partes.values():
                fonte.fechar()
            self._pronta.set()
            ole32.CoUninitialize()

    def _somar(self):
        inicio, feitos = time.perf_counter(), 0
        while not self.parada.wait(0.01):
            quadros = int((time.perf_counter() - inicio) * TAXA) - feitos
            if quadros > TAXA // 4:                                # o computador travou: não tenta recuperar tudo
                feitos += quadros - TAXA // 100
                quadros = TAXA // 100
            feitos += quadros
            soma, bytes_ = None, quadros * QUADRO
            with self._trava_partes:
                partes = list(self._partes.values())
            for parte in partes:
                som = parte[1]
                som += parte[0].tirar()
                if len(som) > self.SOBRA:
                    del som[:len(som) - self.FOLGA]
                if not parte[2] and len(som) < self.FOLGA:
                    continue
                parte[2] = len(som) >= bytes_
                pedaco = array.array("f", bytes(som[:bytes_]).ljust(bytes_, b"\0"))
                del som[:bytes_]
                soma = pedaco if soma is None else array.array("f", map(operator.add, soma, pedaco))
            if soma is not None and quadros:
                self.por(soma.tobytes())

    def fechar(self):
        self.parada.set()
        for linha in self._linhas:
            linha.join(3)


# ------------------------------------------------------------------ endereço local
class AoVivo:
    """Entrega o som da fonte atual como um arquivo sem fim. A fonte pode ser trocada no meio."""

    def __init__(self, fonte, volume=1000):
        self.fonte, self._fechado, self.volume = fonte, threading.Event(), Volume()
        self.volume.valor = volume
        caminho = "/%s.caf" % secrets.token_hex(16)     # ninguém mais adivinha o endereço
        dono = self

        class Atender(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path != caminho:
                    self.send_error(404)
                    return
                self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 32768)
                self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.send_response(200)
                self.send_header("Content-Type", "audio/x-caf")
                self.end_headers()
                # O formato CAF aceita tamanho desconhecido (-1). Com ele o FFmpeg
                # abre na hora; com WAV e AU sem fim ele lê uns 4 segundos antes.
                self.wfile.write(b"caff\0\1\0\0desc" + struct.pack(
                    ">qdIIIIII", 32, float(TAXA), 0x6C70636D, 3, QUADRO, 1, 2, 32) +
                    b"data" + struct.pack(">qI", -1, 0))
                try:
                    dono._servir(self.wfile)
                except OSError:
                    pass          # o TeamTalk fechou a conexão

        self._servidor = ThreadingHTTPServer(("127.0.0.1", 0), Atender)
        self._servidor.daemon_threads = True
        threading.Thread(target=self._servidor.serve_forever, daemon=True).start()
        self.endereco = "http://127.0.0.1:%d%s" % (self._servidor.server_port, caminho)

    def _servir(self, saida):
        folga = TAXA // 10                    # 100 ms de reserva contra engasgos
        saida.write(bytes(folga * QUADRO))
        inicio, enviados = time.perf_counter(), 0
        self.fonte.tirar()
        while not self._fechado.is_set():
            dados = self.fonte.tirar()
            falta = int((time.perf_counter() - inicio) * TAXA) - enviados - TAXA // 20
            if not dados and falta > 0:       # ninguém tocando nada: completa com silêncio
                dados = bytes(falta * QUADRO)
            if dados:
                saida.write(self.volume.passar(dados))
                enviados += len(dados) // QUADRO
            time.sleep(0.01)

    def trocar(self, fonte):
        antiga, self.fonte = self.fonte, fonte
        antiga.fechar()

    def fechar(self):
        self.soltar().fechar()

    def soltar(self):
        """Para de entregar e devolve a fonte ainda viva."""
        self._fechado.set()
        threading.Thread(target=self._servidor.shutdown, daemon=True).start()
        self._servidor.server_close()
        return self.fonte


class ParaMicrofone:
    """Entrega o som da fonte junto com a voz, sem endereço nem fila aqui. Mesmo uso do AoVivo."""
    endereco = ""

    def __init__(self, fonte, entregar):
        self.fonte, self._entregar = fonte, entregar
        fonte.destino = entregar

    def trocar(self, fonte):
        antiga, self.fonte = self.fonte, fonte
        antiga.destino = lambda dados: None
        fonte.destino = self._entregar
        antiga.fechar()

    def soltar(self):
        self.fonte.destino = None
        return self.fonte

    def fechar(self):
        self.fonte.destino = lambda dados: None
        self.fonte.fechar()
