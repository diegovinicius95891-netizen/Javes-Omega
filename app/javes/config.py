"""Configurações: valores padrão, leitura e gravação na pasta de dados."""
import base64
import copy
import ctypes
import json
import os
from ctypes import wintypes

from .pastas import DADOS

PASTA = DADOS
ARQUIVO = os.path.join(PASTA, "config.json")

# O que a pessoa pode escolher receber, com o não perturbe ligado ou desligado.
CATEGORIAS = [
    ("msg_privada", "Mensagens privadas"), ("msg_canal", "Mensagens de canal"),
    ("msg_global", "Mensagens globais"), ("canal", "Entradas e saídas no meu canal"),
    ("servidor", "Entradas e saídas no servidor e em outros canais"),
    ("arquivos", "Avisos de arquivos"), ("voz", "Voz dos outros usuários"),
    ("midia", "Música e mídia dos outros usuários"),
]
# evento de som ou de fala -> categoria; o que não está aqui sempre passa
CATEGORIA_DO_EVENTO = {
    "msg_privada": "msg_privada", "msg_canal": "msg_canal", "msg_global": "msg_global",
    "entrou_canal": "canal", "saiu_canal": "canal", "modo_pergunta": "canal",
    "entrou_outro": "servidor", "saiu_outro": "servidor",
    "entrou_servidor": "servidor", "saiu_servidor": "servidor",
    "arquivos": "arquivos", "transferencia": "arquivos",
}

PADRAO = {
    "versao_config": 5,
    # Geral
    "apelido": "Sem nome",
    "genero": 2,                  # 0 masculino, 1 feminino, 2 neutro
    "status_msg": "",
    "ausente_segundos": 180,      # 0 desativa
    "ausente_msg": "",
    "ptt_ativo": False,
    "ptt_teclas": [],             # códigos de tecla virtual do Windows
    "ptt_trava": False,
    "ativacao_voz": False,
    # Exibição
    "mostrar_contagem": True,
    "mostrar_login": False,
    "mostrar_topico": True,
    "mostrar_status": True,
    "mostrar_genero": 1,          # na sala: 0 não mostra, 1 em texto, 2 em emoji
    "mostrar_falando": True,
    "expandir_canais": True,
    "confirmar_saida": False,
    "mostrar_hora": True,
    "abrir_privada": True,
    "mostrar_motd": False,
    "lista_ao_iniciar": True,
    "salvar_historico": True,
    # Conexão
    "conectar_ultimo": False,
    "atualizar_sozinho": True,
    "versao_vista": "",           # última versão cujas novidades foram oferecidas
    "novidades_pendentes": False,
    "reconectar": True,
    "entrar_raiz": True,
    "inscricoes": 0x1 | 0x2 | 0x4 | 0x10 | 0x20 | 0x40 | 0x100,
    "ouvir_a_mim": False,
    "porta_tcp_local": 0,
    "porta_udp_local": 0,
    # Som
    "sistema_som": 0,             # 0 = automático
    "entrada_uid": "",            # vazio = dispositivo padrão
    "saida_uid": "",
    "cancelar_eco": False,
    "ganho_automatico": False,
    "reducao": 0,                 # de ruído: 0 desligada, 1 do TeamTalk, 2 leve, 3 forte
    "reducao_ultima": 2,          # a que o menu liga de volta
    "predefinicao": "",           # do microfone, pelo nome; vazio é a natural
    "volume": 50,
    "microfone": 50,
    "nivel_voz": 2,
    "volume_midia_inicial": 50,   # o quanto eu ouço de mídia, dos outros e minha
    "volumes_usuarios": {},
    # Eventos sonoros
    "sons_ativos": True,
    "sons_volume": 100,
    "sons_pacote": "",
    "sons_desligados": ["transmissao_iniciada", "transmissao_parada"],
    # Fala
    "fala_ativa": True,
    "fala_interrompe": False,
    "falas_desligadas": [],
    # Atalhos alterados pelo usuário: id do comando -> tecla
    "atalhos": {},
    # Não perturbe
    "np_status": "Não perturbe",
    "np_responder": True,
    "np_resposta": "Estou com o não perturbe ativado. Respondo assim que puder.",
    "np_repetir": 60,             # segundos até responder de novo à mesma pessoa; 0 responde uma vez só
    "np_resumo": True,            # mostrar o que chegou, ao desativar
    "np_receber": ["voz", "midia"],
    "normal_receber": [c for c, _ in CATEGORIAS],
    # Mídia e gravação
    "midia_arquivo": "",
    "midia_volume": 50,           # para a sala; 50 é o som original
    "midia_repetir": False,
    "live_ultima": "",            # Javes Live: o código da última live
    "live_voz": "pt-BR-AntonioNeural",
    "live_volume": 100,
    "live_velocidade": 0,         # em por cento, de -50 a 100
    "live_autores": [],           # bloqueados, em minúsculas e sem @
    "live_expressoes": [],        # bloqueadas, em minúsculas
    "pc_sem_leitor": False,       # tira o leitor de telas de "todos os programas"
    "pc_por_microfone": True,     # o áudio do computador sai junto com a voz, e não na mídia
    "clube_email": "",
    "clube_senha": "",            # só se a pessoa quiser continuar conectada; vai protegida pelo Windows
    "gravar_pasta": "",
    "gravar_formato": 2,
    "gravar_separado": False,
    # Servidores
    "servidores": [],
    "ultimo_servidor": None,
    # Licença do SDK (compre a sua na BearWare.dk)
    "licenca_nome": "",
    "licenca_chave": "",
}

SERVIDOR_PADRAO = {
    "nome": "", "endereco": "", "tcp": 10333, "udp": 10333,
    "criptografado": False, "usuario": "", "senha": "", "apelido": "",
    "status_msg": "", "canal": "", "senha_canal": "", "ultimo_canal": True,
    "ca_pem": "", "cert_pem": "", "chave_pem": "", "verificar_par": False,
}

_SECRETOS_SERVIDOR = ("senha", "senha_canal", "chave_pem")


class _Blob(ctypes.Structure):
    _fields_ = [("tam", wintypes.DWORD), ("dados", ctypes.POINTER(ctypes.c_char))]


def _dpapi(dados, proteger):
    """Protege ou abre bytes com a conta do Windows do usuário atual."""
    crypt32 = ctypes.windll.crypt32
    funcao = crypt32.CryptProtectData if proteger else crypt32.CryptUnprotectData
    buf = ctypes.create_string_buffer(dados, len(dados))
    entrada = _Blob(len(dados), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    saida = _Blob()
    if not funcao(ctypes.byref(entrada), None, None, None, None, 1, ctypes.byref(saida)):
        raise OSError("falha ao proteger ou abrir a senha")
    try:
        return ctypes.string_at(saida.dados, saida.tam)
    finally:
        libera = ctypes.windll.kernel32.LocalFree
        libera.argtypes = [ctypes.c_void_p]
        libera(ctypes.cast(saida.dados, ctypes.c_void_p))


def _fechar(texto):
    if not texto:
        return ""
    return "dpapi:" + base64.b64encode(_dpapi(texto.encode("utf-8"), True)).decode("ascii")


def _abrir(texto):
    if not isinstance(texto, str) or not texto.startswith("dpapi:"):
        return texto or ""
    try:
        return _dpapi(base64.b64decode(texto[6:]), False).decode("utf-8")
    except (OSError, ValueError):
        return ""   # config copiada de outro computador ou outra conta


def _converter_segredos(dados, funcao):
    dados = copy.deepcopy(dados)
    lista = list(dados.get("servidores") or [])
    if dados.get("ultimo_servidor"):
        lista.append(dados["ultimo_servidor"])
    for servidor in lista:
        for campo in _SECRETOS_SERVIDOR:
            servidor[campo] = funcao(servidor.get(campo, ""))
    for campo in ("licenca_chave", "clube_senha"):
        dados[campo] = funcao(dados.get(campo, ""))
    return dados


def juntar_lados(teclas):
    """Alguns teclados informam os dois lados de Ctrl, Shift ou Alt em um toque só.
    Exigir os dois faria a tecla nunca funcionar, então vale qualquer lado."""
    for esquerdo, direito, qualquer in ((160, 161, 16), (162, 163, 17), (164, 165, 18)):
        if esquerdo in teclas and direito in teclas:
            teclas = [qualquer if t == esquerdo else t for t in teclas if t != direito]
    return teclas


class Config(dict):
    def __init__(self):
        super().__init__(copy.deepcopy(PADRAO))
        self.aviso = ""
        self.nova = not os.path.isfile(ARQUIVO)
        self.carregar()

    def carregar(self):
        try:
            with open(ARQUIVO, encoding="utf-8") as f:
                lido = _converter_segredos(json.load(f), _abrir)
        except FileNotFoundError:
            return
        except (OSError, ValueError, AttributeError, TypeError):
            reserva = ARQUIVO + ".com-defeito"
            try:
                os.replace(ARQUIVO, reserva)
            except OSError:
                pass
            self.aviso = ("O arquivo de configurações estava danificado. "
                          "Guardei uma cópia em " + reserva + " e voltei para os valores padrão.")
            return
        for chave, valor in lido.items():
            if chave not in PADRAO:
                continue
            padrao = PADRAO[chave]
            if padrao is None or type(valor) is type(padrao):
                self[chave] = valor
        if lido.get("versao_config", 1) < 2:
            # na 0.1 os tópicos vinham escondidos, e escolher a tecla não ligava o recurso
            self["mostrar_topico"] = True
            self["ptt_ativo"] = self["ptt_ativo"] or bool(self["ptt_teclas"])
        if lido.get("versao_config", 1) < 3:
            # até a 1.5 o 50 era o original e o resto só distorcia; e mexer na voz de alguém
            # prendia junto o volume da mídia dessa pessoa
            self["midia_volume"] = min(50, self["midia_volume"])
            self["volumes_usuarios"] = {c: [v[0], None if v[1] == 50 else v[1], *v[2:]]
                                        for c, v in self["volumes_usuarios"].items()}
        if lido.get("versao_config", 1) < 4 and lido.get("reduzir_ruido") is True:
            self["reducao"] = self["reducao_ultima"] = 1
        if 3 <= lido.get("versao_config", 1) < 5 and "midia_volume" in lido:
            self["midia_volume"] = (self["midia_volume"] + 1) // 2      # da 1.6 à 1.11 o original era 100
        self["ptt_teclas"] = juntar_lados(self["ptt_teclas"])
        self["versao_config"] = PADRAO["versao_config"]
        self["servidores"] = [{**SERVIDOR_PADRAO, **s} for s in self["servidores"]]
        if self["ultimo_servidor"]:
            self["ultimo_servidor"] = {**SERVIDOR_PADRAO, **self["ultimo_servidor"]}

    def salvar(self):
        os.makedirs(PASTA, exist_ok=True)
        temporario = ARQUIVO + ".tmp"
        with open(temporario, "w", encoding="utf-8") as f:
            json.dump(_converter_segredos({c: v for c, v in self.items() if c in PADRAO}, _fechar), f, ensure_ascii=False, indent=1)
        os.replace(temporario, ARQUIVO)
