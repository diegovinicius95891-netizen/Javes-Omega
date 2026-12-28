"""Fala pelo NVDA. Sem NVDA aberto, os avisos ficam só na guia Chat e na barra de status.
VozWindows é outra coisa: a voz instalada no Windows, que o Javes Live usa para ler sem passar pelo NVDA."""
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
    ("aparelhos", "Microfone ou saída de som conectados ou desconectados"),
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


class VozWindows:
    """A voz padrão do Windows (SAPI 5). Falhas saem como OSError. Tudo na mesma linha de execução."""
    PAUSE, RESUME, SPEAK, SET_RATE, SET_VOLUME, WAIT = 16, 17, 20, 28, 30, 32     # posições na ISpVoice

    def __init__(self):
        ole32 = ctypes.WinDLL("ole32")
        ole32.CoInitialize(None)
        self._voz = ctypes.c_void_p()
        classe, interface = (ctypes.create_string_buffer(16) for _ in range(2))
        ole32.CLSIDFromString("{96749377-3391-11D2-9EE3-00C04F797396}", classe)
        ole32.CLSIDFromString("{6C44DF74-72B9-4992-A1EC-EF996E0422D4}", interface)
        if ole32.CoCreateInstance(classe, None, 23, interface, ctypes.byref(self._voz)) < 0 or not self._voz:
            raise OSError("não há voz do Windows")

    def _chamar(self, numero, *valores):
        tipos = [ctypes.c_wchar_p if v is None or isinstance(v, str) else ctypes.c_long for v in valores]
        if numero == self.SPEAK:
            valores, tipos = (*valores, None), [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_void_p]
        tabela = ctypes.cast(self._voz, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        r = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *tipos)(tabela[numero])(self._voz, *valores)
        if r < 0:
            raise OSError("a voz do Windows devolveu 0x%08X" % (r & 0xFFFFFFFF))
        return r

    def _tentar(self, numero, *valores):
        """Para o que pode falhar sem importar: a fila segue, e quem fala é que avisa."""
        try:
            return self._chamar(numero, *valores)
        except OSError:
            return 0

    def falar(self, texto, volume, velocidade):
        self.volume(volume)
        self._chamar(self.SET_RATE, max(-10, min(10, round(velocidade / 10))))
        self._chamar(self.SPEAK, texto, 1 | 16)                # sem esperar, e sem tratar o texto como XML

    def volume(self, v):
        self._tentar(self.SET_VOLUME, max(0, min(100, v)))

    def falando(self):
        return self._tentar(self.WAIT, 0) == 1                 # S_FALSE: ainda não acabou

    def pausar(self, sim):
        self._tentar(self.PAUSE if sim else self.RESUME)

    def parar(self):
        self._tentar(self.SPEAK, None, 1 | 2)                  # joga fora o que faltava
        self._tentar(self.RESUME)

    def fechar(self):
        if self._voz:
            self._chamar(2)
            self._voz = None
