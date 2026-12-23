"""Fecha uma janela com relógio, reaproveita a memória que ela deixou e espera o relógio bater.

    teste_quedas.py velho   o jeito das versões até a 1.5 (wx.Timer da janela)
    teste_quedas.py novo    o Relogio do programa, na mesma situação; não pode cair
    teste_quedas.py lista   a lista de usuários online do programa; não pode cair

O coletor do Python fica desligado: no programa ele passa em hora incerta, e por isso a queda
era aleatória. Até ele passar, a janela fechada segura o relógio, porque o formulário e ela se
referem um ao outro.
"""
import ctypes
import faulthandler
import gc
import os
import sys

faulthandler.enable()
gc.disable()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import wx  # noqa: E402
from wx import siplib  # noqa: E402

from javes import dialogos  # noqa: E402
from javes.relogio import Relogio  # noqa: E402

MODO = sys.argv[1]
app = wx.App()
quadro = wx.Frame(None)
c = ctypes.cdll.ucrtbase
c._msize.argtypes, c._msize.restype = [ctypes.c_void_p], ctypes.c_size_t
c.malloc.argtypes, c.malloc.restype = [ctypes.c_size_t], ctypes.c_void_p
batidas = []


class Janela(wx.Dialog):
    def __init__(self):
        super().__init__(quadro)
        self.eu = self                       # o ciclo que a janela real tem
        if MODO == "velho":
            self.relogio = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, lambda e: batidas.append(1), self.relogio)
        else:
            self.relogio = Relogio(self, lambda: batidas.append(1))
        self.relogio.Start(300)


def abrir():
    if MODO == "lista":
        d = dialogos.DialogoOnline(quadro, lambda: batidas.append(1) or [(1, "Ana")], lambda uid: [])
    else:
        d = Janela()
    onde = siplib.unwrapinstance(d)
    tamanho = c._msize(onde)
    wx.CallLater(1000, d.EndModal, wx.ID_CANCEL)
    d.ShowModal()
    d.Destroy()
    wx.CallLater(150, sujar, onde, tamanho, d.relogio)


def sujar(onde, tamanho, relogio):
    achou = False
    for _ in range(200000):
        p = c.malloc(tamanho)
        ctypes.memset(p, 0x11, tamanho)
        if p == onde:
            achou = True
            break
    print("bateu", len(batidas), "vezes; memória reaproveitada:", achou,
          "; relógio ainda batendo:", relogio.IsRunning(), flush=True)
    wx.CallLater(2500, fim, relogio)


def fim(relogio):
    print("não caiu; relógio batendo:", relogio.IsRunning(), flush=True)
    os._exit(0)


# O relatório do Windows dá o deslocamento da queda dentro da biblioteca; aqui sai o mesmo número.
class Registro(ctypes.Structure):
    _fields_ = [("codigo", ctypes.c_uint32), ("marcas", ctypes.c_uint32), ("outro", ctypes.c_void_p), ("endereco", ctypes.c_void_p)]


@ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.POINTER(ctypes.POINTER(Registro)))
def anotar(info):
    r = info[0][0]
    if r.codigo == 0xC0000005:
        k = ctypes.windll.kernel32
        k.GetModuleHandleW.argtypes, k.GetModuleHandleW.restype = [ctypes.c_wchar_p], ctypes.c_void_p
        base = k.GetModuleHandleW("wxbase34u_vc_x64.dll") or 0
        print("queda em wxbase34u_vc_x64.dll +", hex((r.endereco or 0) - base), flush=True)
    return 0


ctypes.windll.kernel32.AddVectoredExceptionHandler(1, anotar)
wx.CallAfter(abrir)
app.MainLoop()
