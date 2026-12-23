"""Abre e fecha a lista de usuários online com Esc, muitas vezes, e reaproveita a memória que ela deixou.

    teste_quedas.py velho   repete o defeito das versões até a 1.5 (wx.Timer da janela); deve cair
    teste_quedas.py novo    usa a janela do programa; não pode cair
"""
import faulthandler
import os
import sys

faulthandler.enable()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import wx  # noqa: E402

app = wx.App()
quadro = wx.Frame(None)


class Velha(wx.Dialog):
    def __init__(self):
        super().__init__(quadro)
        self.relogio = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda e: self.GetName(), self.relogio)
        self.relogio.Start(1000)


def criar():
    if sys.argv[1] == "velho":
        return Velha()
    from javes import dialogos
    return dialogos.DialogoOnline(quadro, lambda: [(1, "Ana"), (2, "Beto")], lambda uid: [])


restam, lixo = [12], []


def vez():
    d = criar()
    wx.CallLater(200, d.EndModal, wx.ID_CANCEL)
    d.ShowModal()
    d.Destroy()
    wx.CallAfter(sujar)


def sujar():
    lixo[:] = [b"\x11" * n for n in range(560, 3000, 8) for _ in range(12)]
    restam[0] -= 1
    if restam[0]:
        wx.CallLater(1300, vez)
    else:
        print("não caiu", flush=True)
        os._exit(0)


wx.CallAfter(vez)
app.MainLoop()
