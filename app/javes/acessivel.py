"""O nome inteiro dos itens da árvore, para o leitor de telas.

O Windows entrega só os primeiros 260 caracteres do texto de um item. A anotação dinâmica do
MSAA troca o nome que o leitor recebe, e nela não há esse limite.
"""
import ctypes
import logging
from ctypes import wintypes

from .captura import PV, ErroCaptura, _com, _conferir, _GUID

CLSID = _GUID("B5F8350B-0548-48B1-A6EE-88BD00B4A5E7")
IID = _GUID("6E26E776-04F0-495D-80E4-3330352E3169")          # IAccPropServices
NOME = _GUID("608D3DF8-8128-4AA7-A428-F55E49267291")         # PROPID_ACC_NAME
CLIENTE, NUMERO_DO_ITEM = 0xFFFFFFFC, 0x112B                 # OBJID_CLIENT e TVM_MAPHTREEITEMTOACCID


class NomesInteiros:
    def __init__(self, arvore):
        self._arvore, self._servico, self._com_nome = arvore, None, {}        # número do item: nome dado
        try:
            ole32 = ctypes.WinDLL("ole32")
            ole32.CoCreateInstance.argtypes = [ctypes.POINTER(_GUID), PV, wintypes.DWORD, ctypes.POINTER(_GUID), ctypes.POINTER(PV)]
            ole32.CoCreateInstance.restype = ctypes.c_int32
            servico = PV()
            _conferir(ole32.CoCreateInstance(ctypes.byref(CLSID), None, 1, ctypes.byref(IID), ctypes.byref(servico)),
                      "sem a anotação de nomes")
            self._servico = servico
        except (OSError, AttributeError, ErroCaptura) as erro:
            logging.warning("Tópicos inteiros: %s", erro)

    def _numero(self, item):
        enviar = ctypes.WinDLL("user32").SendMessageW
        enviar.argtypes, enviar.restype = [wintypes.HWND, wintypes.UINT, PV, PV], ctypes.c_ssize_t
        return enviar(self._arvore.GetHandle(), NUMERO_DO_ITEM, int(item.GetID()), None) & 0xFFFFFFFF

    def por(self, item, nome):
        """Dá o nome inteiro ao item. Devolve se funcionou."""
        if not self._servico:
            return False
        numero = self._numero(item)
        if not numero:
            return False
        if self._com_nome.get(numero) != nome:
            if _com(self._servico, 7, wintypes.HWND, wintypes.DWORD, wintypes.DWORD, _GUID, wintypes.LPCWSTR)(
                    self._arvore.GetHandle(), CLIENTE, numero, NOME, nome) < 0:
                return False
            self._com_nome[numero] = nome
        return True

    def tem(self, item):
        return bool(self._com_nome) and self._numero(item) in self._com_nome

    def _tirar(self, numero):
        if self._com_nome.pop(numero, None) is not None:
            _com(self._servico, 9, wintypes.HWND, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(_GUID), ctypes.c_int)(
                self._arvore.GetHandle(), CLIENTE, numero, ctypes.byref(NOME), 1)

    def tirar(self, item):
        if self._com_nome:
            self._tirar(self._numero(item))

    def tirar_todos(self):
        for numero in list(self._com_nome):
            self._tirar(numero)
