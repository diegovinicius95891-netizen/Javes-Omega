"""O microfone que passa pelo programa: redução de ruído, predefinições e modificador de voz.

O trabalho todo é da modificador.dll, feita de ferramentas/modificador.
"""
import array
import ctypes
import os
import struct
import threading

from .pastas import EXTERNOS

_dll = None


class ErroVoz(Exception):
    pass


def _carregar():
    global _dll
    if _dll is None:
        try:
            d = ctypes.CDLL(os.path.join(EXTERNOS, "modificador.dll"))
        except OSError as erro:
            raise ErroVoz("o arquivo modificador.dll não abriu") from erro
        P, I = ctypes.c_void_p, ctypes.c_int
        for nome, volta, pede in (
                ("quantas", I, []), ("nome", ctypes.c_char_p, [I]), ("abrir", P, [P, P, P, I, I, ctypes.c_wchar_p, I, I, I, I, I]),
                ("voz", None, [P, I]), ("falar", None, [P, I]), ("por_voz", None, [P, I, I, I]),
                ("pc", None, [P, I, I]), ("por_pc", None, [P, P, I]), ("sem_microfone", I, [P]),
                ("predefinidas", I, []), ("pred_nome", ctypes.c_char_p, [I]), ("pred_conta", ctypes.c_char_p, [I]),
                ("pred_musica", I, [I]), ("pred", None, [P, I]), ("reducao", None, [P, ctypes.c_wchar_p]),
                ("estado_reducao", I, [P]), ("gravar", P, [ctypes.c_wchar_p, I]), ("gravadas", I, [P]),
                ("copiar", None, [P, P, I]), ("tratar", I, [ctypes.c_wchar_p, I, P, P, I]),
                ("subir", None, [P, I, I, P]), ("falando", I, [P]), ("recusas", I, [P]), ("erro", I, [P]), ("pular", None, [P, I]), ("fechar", None, [P])):
            f = getattr(d, "mv_" + nome)
            f.restype, f.argtypes = volta, pede
        _dll = d
    return _dll


def vozes():
    """Os nomes das vozes. A primeira é a normal, que não passa pelo modificador."""
    d = _carregar()
    return [d.mv_nome(n).decode("utf-8") for n in range(d.mv_quantas())]


def predefinicoes():
    """[(nome, o que faz, se é para música)]. A primeira é a natural, que não muda nada."""
    d = _carregar()
    return [(d.mv_pred_nome(n).decode("utf-8"), d.mv_pred_conta(n).decode("utf-8"), bool(d.mv_pred_musica(n)))
            for n in range(d.mv_predefinidas())]


def _falhou(erro):
    return ErroVoz("não consegui abrir o microfone (código 0x%08X)" % (erro & 0xFFFFFFFF))


class Gravacao:
    """Um pedaço do microfone, só para a pessoa se ouvir. Nada vai para a sala."""

    def __init__(self, aparelho, segundos):
        self._d, self._total, self._som = _carregar(), 48000 * segundos, None
        self._m = self._d.mv_gravar(aparelho, self._total)
        erro = self._d.mv_erro(self._m) if self._m else -1
        if erro:
            self.fechar()
            raise _falhou(erro)

    def pronta(self):
        """Levanta ErroVoz se o microfone parou no meio."""
        erro = self._d.mv_erro(self._m)
        if erro:
            raise _falhou(erro)
        return self._d.mv_gravadas(self._m) >= self._total

    def guardar(self):
        self._som = (ctypes.c_float * self._total)()
        self._d.mv_copiar(self._m, self._som, self._total)
        self.fechar()

    def wav(self, caminho, reducao, pred, ganho, antes):
        """Grava em arquivo o som tratado; com antes, o original vem primeiro, e um bipe separa os dois.
        ganho em milésimos. Devolve se a redução funcionou."""
        sai = (ctypes.c_float * self._total)()
        certo = bool(self._d.mv_tratar(reducao, pred, self._som, sai, self._total))
        bipe = [.15 * (1 if n // 27 % 2 else -1) if 12000 < n < 18000 else 0 for n in range(30000)]
        tudo = (list(self._som) + bipe if antes else []) + list(sai)
        g = 32767 * ganho / 1000
        pcm = array.array("h", (int(max(-32767, min(32767, x * g))) for x in tudo)).tobytes()
        with open(caminho, "wb") as f:
            f.write(b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " +
                    struct.pack("<IHHIIHH", 16, 1, 1, 48000, 96000, 2, 16) + b"data" + struct.pack("<I", len(pcm)) + pcm)
        return certo

    def fechar(self):
        m, self._m = self._m, None
        if m:
            self._d.mv_fechar(m)


class Volume:
    """O volume do som do computador quando ele sai pela mídia, com o limitador que não deixa estourar."""

    def __init__(self):
        self._d, self._forca, self.valor = _carregar(), ctypes.c_float(), 1000       # em milésimos

    def passar(self, dados):
        som = ctypes.create_string_buffer(dados, len(dados))
        self._d.mv_subir(som, len(dados) // 8, self.valor, ctypes.byref(self._forca))
        return som.raw


class Modificador:
    """Lê o microfone e entrega a voz mudada ao SDK. Precisa ser fechado antes da instância dele."""

    def __init__(self, tt, entregar, qual_canal, canal, sessao, aparelho, voz, formato, pc=None):
        """entregar e qual_canal são funções da DLL do TeamTalk. formato: a taxa e os canais do codec da sala.
        pc: o volume do som do computador, em milésimos, ou None sem ele."""
        self._d, self._trava = _carregar(), threading.Lock()
        self._m = self._d.mv_abrir(tt, ctypes.cast(entregar, ctypes.c_void_p),
                                    ctypes.cast(qual_canal, ctypes.c_void_p), canal, sessao, aparelho, voz, *formato,
                                    pc is not None, pc or 0)
        erro = self.erro() if self._m else -1
        if erro:
            self.fechar()
            raise _falhou(erro)
        self._reducao = ""

    def tratar(self, pred, reducao):
        """A predefinição e a DLL da redução de ruído. Trocar a DLL leva um instante, e a voz não para."""
        self._d.mv_pred(self._m, pred)
        if reducao != self._reducao:
            self._reducao = reducao
            self._d.mv_reducao(self._m, reducao)

    def reducao_parou(self):
        """O motivo de a redução ter parado, ou vazio."""
        return {-1: "não abriu", -2: "o computador não deu conta", -3: "deu erro"}.get(
            self._d.mv_estado_reducao(self._m), "")

    def ajustar(self, voz, falar, por_voz, nivel, ganho, pc=None):
        self._d.mv_voz(self._m, voz)
        self._d.mv_por_voz(self._m, por_voz, nivel, ganho)
        self._d.mv_falar(self._m, falar)
        self._d.mv_pc(self._m, pc is not None, pc or 0)

    def por_pc(self, dados):
        """Som do computador, vindo da linha de execução da captura."""
        with self._trava:
            if self._m:
                self._d.mv_por_pc(self._m, dados, len(dados) // 8)

    def sem_microfone(self):
        return bool(self._d.mv_sem_microfone(self._m))

    def falando(self):
        return bool(self._d.mv_falando(self._m))

    def recusado(self):
        """O SDK está recusando a voz há mais de um segundo."""
        return self._d.mv_recusas(self._m) > 50

    def erro(self):
        return self._d.mv_erro(self._m)

    def pular(self, milesimos):
        """Joga fora um pedaço, quando o SDK está acumulando atraso."""
        self._d.mv_pular(self._m, milesimos // 20)

    def fechar(self):
        with self._trava:
            m, self._m = self._m, None
        if m:
            self._d.mv_fechar(m)
