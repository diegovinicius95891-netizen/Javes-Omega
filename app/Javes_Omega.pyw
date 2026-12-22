"""Ponto de entrada. Aceita um arquivo .tt ou um endereço tt:// como argumento."""
import logging
import os
import struct
import sys
import webbrowser

if struct.calcsize("P") != 8:
    sys.exit("O programa precisa do Python de 64 bits, porque a DLL do TeamTalk é de 64 bits.")

import wx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from javes import NOME, pastas  # noqa: E402

PAGINA_SDK = "https://bearware.dk/?p=419"


def pedir_sdk():
    """O SDK do TeamTalk é da BearWare.dk e não vem junto. Devolve False se a pessoa desistir."""
    while not pastas.achar_sdk():
        with wx.MessageDialog(None, "Falta o SDK do TeamTalk, da BearWare.dk, que não vem com este programa. "
                              "Se você já tem o SDK neste computador, escolha a pasta dele. "
                              "Senão, abra a página oficial, baixe a edição para Windows de 64 bits "
                              "e abra o arquivo baixado em uma pasta.",
                              NOME, wx.YES_NO | wx.CANCEL | wx.ICON_INFORMATION) as d:
            d.SetYesNoCancelLabels("&Escolher a pasta", "&Página oficial", "&Sair")
            resposta = d.ShowModal()
        if resposta == wx.ID_NO:
            webbrowser.open(PAGINA_SDK)
        elif resposta != wx.ID_YES:
            return False
        else:
            with wx.DirDialog(None, "Pasta do SDK do TeamTalk") as d:
                if d.ShowModal() != wx.ID_OK:
                    continue
                with wx.BusyCursor():
                    achada = pastas.procurar_sdk(d.GetPath())
                    if achada:
                        pastas.guardar_sdk(achada)
            if not achada:
                wx.MessageBox("Não encontrei o SDK nesta pasta. Ela precisa ter as pastas TeamTalk_DLL e TeamTalkPy.",
                              NOME, wx.OK | wx.ICON_WARNING)
    return True


def main():
    pastas.preparar()
    registro = os.path.join(pastas.DADOS, "erros.log")
    logging.basicConfig(filename=registro, encoding="utf-8", format="%(asctime)s %(message)s")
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
