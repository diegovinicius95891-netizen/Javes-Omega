"""O relógio das janelas.

O wx.Timer(janela) continua batendo depois que a janela é destruída, e o próximo aviso vai para
um endereço de memória que já não é dela: o programa inteiro fecha, sem mensagem nenhuma. Foi o
que derrubava as versões até a 1.5. Este aqui é dono de si mesmo e para sozinho quando a janela
acaba. Use sempre ele, nunca o wx.Timer direto.
"""
import wx


class Relogio(wx.Timer):
    def __init__(self, janela, funcao):
        super().__init__()
        self._janela, self._funcao = janela, funcao

    def Notify(self):
        if self._janela:
            self._funcao()
        else:                                # o wx diz que é falsa a janela já destruída
            self.Stop()
