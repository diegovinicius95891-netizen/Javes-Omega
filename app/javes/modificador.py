"""Modificador de voz. O trabalho todo é da modificador.dll, feita de ferramentas/modificador."""
import ctypes
import os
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
                ("falando", I, [P]), ("recusas", I, [P]), ("erro", I, [P]), ("pular", None, [P, I]), ("fechar", None, [P])):
            f = getattr(d, "mv_" + nome)
            f.restype, f.argtypes = volta, pede
        _dll = d
    return _dll


def vozes():
    """Os nomes das vozes. A primeira é a normal, que não passa pelo modificador."""
    d = _carregar()
    return [d.mv_nome(n).decode("utf-8") for n in range(d.mv_quantas())]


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
            raise ErroVoz("não consegui abrir o microfone (código 0x%08X)" % (erro & 0xFFFFFFFF))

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
