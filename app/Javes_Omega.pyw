"""Ponto de entrada. Aceita um arquivo .tt ou um endereço tt:// como argumento."""
import faulthandler
import logging
import os
import struct
import sys
import threading
import time
import webbrowser

if struct.calcsize("P") != 8:
    sys.exit("O programa precisa do Python de 64 bits, porque a DLL do TeamTalk é de 64 bits.")

import wx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from javes import NOME, VERSAO, pastas, reducao, sdk  # noqa: E402
from javes.fala import Fala  # noqa: E402
from javes.relogio import Relogio  # noqa: E402


def _perguntar(texto, *botoes):
    """Pergunta com três botões. Devolve 0, 1 ou 2; Esc vale o último."""
    with wx.MessageDialog(None, texto, NOME, wx.YES_NO | wx.CANCEL | wx.ICON_INFORMATION) as d:
        d.SetYesNoCancelLabels(*botoes)
        return {wx.ID_YES: 0, wx.ID_NO: 1}.get(d.ShowModal(), 2)


class _Baixando(wx.Dialog):
    """Mostra o andamento em texto e fala de 20 em 20 por cento."""

    def __init__(self):
        super().__init__(None, title=NOME)
        self.por, self.falado, self.erro, self.fim, self.cancelar = 0, 0, None, False, False
        self.fala = Fala({})
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(wx.StaticText(self, label="&Andamento:"), 0, wx.ALL, 6)
        self.texto = wx.TextCtrl(self, value="Baixando o SDK do TeamTalk: 0 por cento",
                                 style=wx.TE_READONLY, size=(380, -1))
        s.Add(self.texto, 0, wx.ALL | wx.EXPAND, 6)
        s.Add(wx.Button(self, wx.ID_CANCEL, "&Cancelar"), 0, wx.ALL | wx.ALIGN_RIGHT, 6)
        self.SetSizerAndFit(s)
        self.CentreOnScreen()
        self.relogio = Relogio(self, self.passo)
        self.Bind(wx.EVT_BUTTON, lambda e: self.parar(), id=wx.ID_CANCEL)
        self.Bind(wx.EVT_CLOSE, lambda e: self.parar())
        self.linha = threading.Thread(target=self.rodar, daemon=True)
        self.linha.start()
        self.relogio.Start(200)

    def parar(self):
        self.cancelar = True
        self.texto.ChangeValue("Cancelando")

    def andar(self, por):
        self.por = por
        if self.cancelar:
            raise sdk.Cancelado()

    def rodar(self):
        try:
            sdk.instalar(self.andar)
        except sdk.Cancelado:
            pass
        except sdk.ErroSDK as e:
            self.erro = str(e)
        except Exception as e:
            logging.exception("Falha ao baixar o SDK")
            self.erro = "Erro inesperado: %s" % e
        self.fim = True

    def passo(self):
        if self.fim:
            self.relogio.Stop()
            self.EndModal(wx.ID_OK)
        elif not self.cancelar:
            texto = "Baixando o SDK do TeamTalk: %d por cento" % self.por if self.por < 99 else \
                "Preparando o SDK e os sons"
            if texto != self.texto.Value:
                self.texto.ChangeValue(texto)
            if self.por >= self.falado + 20:
                self.falado = self.por
                self.fala.dizer("%d por cento" % self.por)


def _baixar_sdk():
    """Devolve o erro, ou None se deu certo ou se a pessoa cancelou."""
    with _Baixando() as d:
        d.ShowModal()
        return d.erro


def _escolher_sdk():
    with wx.DirDialog(None, "Pasta do SDK do TeamTalk") as d:
        if d.ShowModal() != wx.ID_OK:
            return
        with wx.BusyCursor():
            achada = pastas.procurar_sdk(d.GetPath())
            if achada:
                pastas.guardar_sdk(achada)
    if not achada:
        wx.MessageBox("Não encontrei o SDK nesta pasta. Ela precisa ter as pastas TeamTalk_DLL e TeamTalkPy.",
                      NOME, wx.OK | wx.ICON_WARNING)


def pedir_sdk():
    """O SDK do TeamTalk é da BearWare.dk e não vem junto. Devolve False se a pessoa desistir."""
    while not pastas.achar_sdk():
        resposta = _perguntar(
            "Para funcionar, o programa precisa do SDK do TeamTalk, da empresa BearWare.dk. "
            "Posso baixar agora do site oficial dela. É só nesta primeira vez.\n\n"
            "É a versão de teste, e a BearWare informa que ela vale por 30 dias. "
            "Ao baixar, você aceita a licença do SDK, que fica guardada junto com ele.",
            "&Baixar agora", "&Já tenho, escolher a pasta", "&Sair")
        if resposta == 2:
            return False
        if resposta == 1:
            _escolher_sdk()
            continue
        erro = _baixar_sdk()
        if erro:
            resposta = _perguntar("Não consegui baixar o SDK. %s." % erro.rstrip("."),
                                  "&Tentar de novo", "&Abrir a página oficial", "&Sair")
            if resposta == 2:
                return False
            if resposta == 1:
                webbrowser.open(sdk.PAGINA)
    return True


def _anotar_quedas():
    """Uma queda dentro de uma DLL não passa pelo erros.log. Aqui fica onde o programa estava."""
    caminho = os.path.join(pastas.DADOS, "quedas.log")
    try:
        grande = os.path.getsize(caminho) > 300_000
    except OSError:
        grande = False
    arquivo = open(caminho, "w" if grande else "a", encoding="utf-8")
    arquivo.write("Abriu a %s em %s\n" % (VERSAO, time.strftime("%d/%m/%Y %H:%M:%S")))
    arquivo.flush()
    faulthandler.enable(arquivo)
    return arquivo                           # precisa continuar aberto


def main():
    pastas.preparar()
    reducao.limpar()
    registro = os.path.join(pastas.DADOS, "erros.log")
    logging.basicConfig(filename=registro, encoding="utf-8", format="%(asctime)s %(message)s")
    quedas = _anotar_quedas()  # noqa: F841
    threading.excepthook = lambda a: logging.error("Erro em segundo plano", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    app = wx.App()
    app.SetAppName("Javes_Omega")
    app.SetAppDisplayName(NOME)
    app.idioma = wx.Locale(wx.LANGUAGE_PORTUGUESE_BRAZILIAN, wx.LOCALE_LOAD_DEFAULT)
    avisou = []

    def ao_errar(tipo, valor, rastro):
        logging.error("Erro não tratado", exc_info=(tipo, valor, rastro))
        if not avisou:
            avisou.append(True)
            wx.CallAfter(wx.MessageBox, "Aconteceu um erro: %s\n\nOs detalhes estão em %s" % (valor, registro),
                         NOME, wx.OK | wx.ICON_ERROR)

    sys.excepthook = ao_errar
    try:
        if not pedir_sdk():
            return 0
        from javes.config import Config
        from javes.principal import Principal
        janela = Principal(Config(), sys.argv[1] if len(sys.argv) > 1 else None)
    except Exception as erro:
        logging.exception("Falha ao iniciar")
        wx.MessageBox("Não consegui iniciar: %s\n\nOs detalhes estão em %s" % (erro, registro),
                      NOME, wx.OK | wx.ICON_ERROR)
        return 1
    janela.Show()
    app.MainLoop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
