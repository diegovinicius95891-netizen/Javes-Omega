"""Fala pelo NVDA. Sem NVDA aberto, os avisos ficam só na guia Chat e na barra de status."""
import ctypes
import os

from .pastas import EXTERNOS

_DLL = os.path.join(EXTERNOS, "nvdaControllerClient64.dll")

EVENTOS = [
    ("conexao", "Conexão com o servidor"),
    ("entrou_servidor", "Usuário conectou-se ao servidor"),
    ("saiu_servidor", "Usuário desconectou-se do servidor"),
    ("entrou_canal", "Usuário entrou no meu canal"),
    ("saiu_canal", "Usuário saiu do meu canal"),
    ("entrou_outro", "Usuário entrou em outro canal"),
    ("saiu_outro", "Usuário saiu de outro canal"),
    ("msg_canal", "Mensagem de canal recebida"),
    ("msg_privada", "Mensagem privada recebida"),
    ("msg_global", "Mensagem global recebida"),
    ("msg_enviada", "Mensagem enviada"),
    ("arquivos", "Arquivos adicionados ou removidos"),
    ("transferencia", "Transferência de arquivo concluída"),
    ("modo_pergunta", "Usuário ativou o modo de pergunta"),
    ("transmissao", "Início e fim da transmissão de voz"),
    ("opcoes", "Opções ligadas e desligadas"),
]


class Fala:
    def __init__(self, cfg):
        self.cfg = cfg
        self.historico = []
        self.prefixo = lambda: ""              # nome do servidor, quando a janela está atrás de outra
        self.filtro = lambda evento: True      # trocado pela janela, para o não perturbe
        try:
            self.nvda = ctypes.WinDLL(_DLL)
            self.nvda.nvdaController_speakText.argtypes = [ctypes.c_wchar_p]
        except (OSError, AttributeError):
            self.nvda = None

    def disponivel(self):
        return bool(self.nvda) and self.nvda.nvdaController_testIfRunning() == 0

    def dizer(self, texto, interromper=False):
        """Fala sempre. Use para respostas a um comando do usuário."""
        texto = self.prefixo() + texto
        self.historico = self.historico[-49:] + [texto]
        if self.disponivel():
            if interromper:
                self.nvda.nvdaController_cancelSpeech()
            self.nvda.nvdaController_speakText(texto)

    def evento(self, qual, texto):
        """Fala só se a fala e este evento estiverem ligados nas preferências."""
        if self.cfg["fala_ativa"] and self.filtro(qual) and qual not in self.cfg["falas_desligadas"]:
            self.dizer(texto, self.cfg["fala_interrompe"])
