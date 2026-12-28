"""Janela principal. A ordem dos controles e dos menus segue o cliente oficial
(Client/qtTeamTalk/mainwindow.ui): árvore de canais, volume principal,
ganho do microfone, nível de ativação de voz e guias."""
import collections
import ctypes
import logging
import os
import re
import tempfile
import threading
import time
import webbrowser
from ctypes import byref
from datetime import datetime

import wx

from . import NOME, VERSAO, admin, atualizador, captura, dialogos as D, forum, historico, live, pastas, reducao, ttfile
from .acessivel import NomesInteiros
from .config import CATEGORIA_DO_EVENTO, PASTA
from .fala import Fala
from .modificador import ErroVoz, Gravacao, predefinicoes, vozes
from .nucleo import (IGNORAR, Nucleo, T, Tocador, erro_texto, foto, ganho_da_sala, para_volume,
                     partes_de_texto, tamanho_legivel, tempo)
from .relogio import Relogio

E, F, S, R = T.ClientEvent, T.ClientFlags, T.StreamType, T.UserRight
MODO = 0xFF
GENEROS = (0x0, 0x100, 0x1000)                 # masculino, feminino, neutro
GENERO_MASCARA = 0x1100
GENERO_ESCRITO = {1: ("masculino", "feminino", "neutro"), 2: ("\U0001F468", "\U0001F469", "neutro")}
CABE_NA_ARVORE = 240
TODOS = 0xFFF                                  # TT_CLASSROOM_FREEFORALL
TX_MIDIA, MIDIA_PAUSADA = 0x800, 0x2000        # STATUSMODE_* de common.h

# Tipos de inscrição e as teclas do original: Ctrl+número e Ctrl+Shift+número
INSCRICOES = [(0x1, "Mensagens &privadas", "1"), (0x2, "Mensagens de &canal", "2"),
              (0x4, "Mensagens &globais", "3"), (0x10, "&Voz", "4"), (0x20, "V&ídeo", "5"),
              (0x40, "Área de &trabalho", "6"), (0x100, "&Mídia", "8")]
INTERCEPTAR = [(b << 16, n, k) for b, n, k in INSCRICOES if b != 0x4]
PERMISSOES = [(0x1, "&Voz", "Q"), (0x2, "V&ídeo", "W"), (0x10, "Área de &trabalho", "E"),
              (0xC, "&Mídia", "R"), (0x40, "Mensagens de &canal", "T")]

# menu, submenu, id, texto, atalho, marcável. Depois dos dois-pontos do id vai o argumento.
RELER = [(1, "Reler a última mensagem (&1)"), (2, "Reler a penúltima (&2)")] + [
    (n, "Reler a %dª mais nova (&%d)" % (n, n % 10)) for n in range(3, 11)]
COMANDOS = [
    ("C&liente", "", "conectar", "&Conectar ou desconectar...", "F2", False),
    ("C&liente", "", "nova_janela", "Nova &janela do cliente", "Ctrl+N", False),
    ("C&liente", "J&anelas e guias", "proxima_janela", "&Próxima janela do cliente", "Ctrl+Tab", False),
    ("C&liente", "J&anelas e guias", "janela_anterior", "Janela &anterior do cliente", "Ctrl+Shift+Tab", False),
    ("C&liente", "J&anelas e guias", "fechar_janela", "&Fechar esta janela do cliente", "Ctrl+W", False),
    ("C&liente", "J&anelas e guias", "guia:1", "Próxima &guia: Chat, Arquivos, Mídia, Fórum", "Ctrl+PgDn", False),
    ("C&liente", "J&anelas e guias", "guia:-1", "G&uia anterior", "Ctrl+PgUp", False),
    ("C&liente", "", "preferencias", "&Preferências...", "F4", False),
    ("C&liente", "Configuração de &som", "atualizar_som", "&Atualizar dispositivos de som", "", False),
    ("C&liente", "Configuração de &som", "eco", "Cancelamento de &eco", "", True),
    ("C&liente", "Configuração de &som", "agc", "Controle automático de &ganho", "", True),
    ("C&liente", "Configuração de &som", "ruido", "Redução de &ruído", "", True),
    ("C&liente", "Configuração de &som", "qualidade_mic", "&Qualidade do microfone...", "Ctrl+Shift+Q", False),
    ("C&liente", "", "gravar", "&Gravar conversas em disco...", "Ctrl+Alt+A", True),
    ("C&liente", "", "falar_estatisticas", "Falar &estatísticas da conexão", "Ctrl+T", False),
    ("C&liente", "", "historico", "Procurar no &histórico...", "Ctrl+F", False),
] + [("C&liente", "&Reler mensagens", "reler:%d" % n, texto, "Alt+%d" % (n % 10), False) for n, texto in RELER] + [
    ("C&liente", "", "novidades", "Ver as &novidades da versão " + VERSAO, "", False),
    ("C&liente", "", "sair", "Sai&r", "Alt+F4", False),
    ("&Eu", "", "apelido", "Modificar a&pelido...", "F5", False),
    ("&Eu", "", "status", "Modificar s&tatus...", "F6", False),
    ("&Eu", "", "pergunta", "Modo de per&gunta", "Ctrl+F6", True),
    ("&Eu", "", "nao_perturbe", "&Não perturbe", "Ctrl+Shift+N", True),
    ("&Eu", "", "ouvir_me", "&Ouvir a mim mesmo", "Ctrl+Shift+3", True),
    ("&Eu", "", "ptt", "Pres&sionar para falar", "Ctrl+Shift+T", True),
    ("&Eu", "", "ativacao", "Ativação por &voz", "Ctrl+Shift+A", True),
    ("&Eu", "No&tificações", "fala", "&Fala dos eventos", "Ctrl+Alt+S", True),
    ("&Eu", "No&tificações", "sons", "Eventos &sonoros", "Ctrl+Alt+Z", True),
    ("&Usuários", "", "info_usuario", "&Ver informações do usuário...", "Ctrl+I", False),
    ("&Usuários", "", "falar_usuario", "&Falar informações do usuário", "Ctrl+G", False),
    ("&Usuários", "", "mensagens", "&Mensagens...", "Ctrl+E", False),
    ("&Usuários", "", "operador", "Dar ou tirar &operador", "Ctrl+O", False),
    ("&Usuários", "", "volume_usuario", "Vo&lume...", "Ctrl+U", False),
    ("&Usuários", "M&udo", "mudo_voz", "Mudo na &voz", "Ctrl+Shift+M", False),
    ("&Usuários", "M&udo", "mudo_midia", "Mudo na &mídia", "Ctrl+Alt+Shift+M", False),
    ("&Usuários", "Chutar e &banir", "expulsar_canal", "Chutar do &canal", "Ctrl+K", False),
    ("&Usuários", "Chutar e &banir", "banir_canal", "&Banir do canal", "Ctrl+B", False),
    ("&Usuários", "Chutar e &banir", "expulsar_servidor", "Chutar do &servidor", "Ctrl+Alt+K", False),
    ("&Usuários", "Chutar e &banir", "banir_servidor", "Ba&nir do servidor", "Ctrl+Alt+B", False),
] + [("&Usuários", "&Inscrições", "inscrever:%d" % b, n, "Ctrl+" + k, True) for b, n, k in INSCRICOES] + [
    ("&Usuários", "Interce&ptar", "inscrever:%d" % b, n, "Ctrl+Shift+" + k, True) for b, n, k in INTERCEPTAR] + [
    ("&Usuários", "Controle de &transmissão", "permitir:%d" % b, "Permitir " + n.replace("&", ""),
     "Ctrl+Alt+" + k, True) for b, n, k in PERMISSOES] + [
    ("&Usuários", "Controle de &transmissão", "permitir_todos:%d" % b, "Permitir a todos " + n.replace("&", ""),
     "Ctrl+Alt+Shift+" + k, True) for b, n, k in PERMISSOES] + [
    ("&Usuários", "&Avançado", "volume:voz:5", "&Aumentar o volume da voz", "Ctrl+Y", False),
    ("&Usuários", "&Avançado", "volume:voz:-5", "&Diminuir o volume da voz", "Ctrl+H", False),
    ("&Usuários", "&Avançado", "volume:midia:5", "Aumentar o volume da &mídia", "Ctrl+Shift+Y", False),
    ("&Usuários", "&Avançado", "volume:midia:-5", "Diminuir o volume da mí&dia", "Ctrl+Shift+H", False),
    ("&Usuários", "&Avançado", "mover_varios", "Mover &vários usuários...", "Ctrl+Alt+X", False),
    ("&Usuários", "&Avançado", "mover", "Mover para outro &canal...", "Ctrl+Alt+M", False),
    ("&Usuários", "", "mudo_todos", "Mudo para &todos", "Ctrl+M", True),
    ("&Canais", "", "entrar_canal", "&Entrar no canal", "Ctrl+J", False),
    ("&Canais", "", "sair_canal", "&Sair do canal", "Ctrl+L", False),
    ("&Canais", "", "info_canal", "&Ver informações do canal...", "F3", False),
    ("&Canais", "", "falar_canal", "Falar &informações do canal", "Ctrl+Alt+G", False),
    ("&Canais", "", "estado_canal", "&Falar estado do canal", "Ctrl+Shift+G", False),
    ("&Canais", "", "endereco_tt", "&Gerar endereço tt:// do canal", "Ctrl+Shift+R", False),
    ("&Canais", "", "criar_canal", "&Criar canal...", "F7", False),
    ("&Canais", "", "atualizar_canal", "&Atualizar canal...", "Shift+F7", False),
    ("&Canais", "", "excluir_canal", "E&xcluir canal", "F8", False),
    ("&Canais", "", "banidos:canal", "Ba&nidos deste canal...", "", False),
    ("&Canais", "", "enviar_arquivo", "Env&iar arquivo...", "Shift+F5", False),
    ("&Canais", "", "baixar_arquivo", "&Baixar arquivo...", "Shift+F6", False),
    ("&Canais", "", "transferencias", "Ver as &transferências de arquivos", "", False),
    ("&Canais", "", "excluir_arquivo", "Excluir arqui&vo", "Shift+Del", False),
    ("&Servidor", "", "online", "&Usuários online...", "Ctrl+Shift+U", False),
    ("&Servidor", "", "global", "Mensagem &global...", "Ctrl+Shift+E", False),
    ("&Servidor", "", "contas", "&Contas de usuário...", "Ctrl+F9", False),
    ("&Servidor", "", "banidos", "Usuários &banidos...", "Ctrl+Shift+F9", False),
    ("&Servidor", "", "propriedades", "&Propriedades do servidor...", "F9", False),
    ("&Servidor", "", "salvar_servidor", "&Salvar configuração", "Ctrl+Shift+S", False),
    ("&Servidor", "", "estatisticas", "&Estatísticas do servidor...", "Shift+F9", False),
    ("Transmitir (&Y)", "", "modificador", "&Modificador de voz", "", False),
    ("Transmitir (&Y)", "Javes &Live", "live", "&Conectar ou ir para a lista...", "", False),
    ("Transmitir (&Y)", "Javes &Live", "live_pausar", "&Pausar ou retomar a leitura", "", False),
    ("Transmitir (&Y)", "Javes &Live", "live_pular", "P&ular o comentário", "", False),
    ("Transmitir (&Y)", "Javes &Live", "live_limpar", "&Limpar a fila", "", False),
    ("Transmitir (&Y)", "Javes &Live", "live_estado", "Falar o &estado", "", False),
    ("Transmitir (&Y)", "Javes &Live", "live_desconectar", "&Desconectar", "", False),
    ("Transmitir (&Y)", "&Áudio do computador", "pc_tudo:1", "&Todos os programas, menos este, com o microfone", "", False),
    ("Transmitir (&Y)", "&Áudio do computador", "pc_tudo:0", "Todos os programas, menos este, &sem o microfone", "", False),
    ("Transmitir (&Y)", "&Áudio do computador", "pc_programa", "Um &programa aberto...", "", False),
    ("Transmitir (&Y)", "", "transmitir", "&Arquivo do computador, ou parar a transmissão", "Ctrl+S", False),
    ("Transmitir (&Y)", "", "pausar", "&Pausar ou retomar", "Ctrl+P", False),
    ("Transmitir (&Y)", "", "parar_transmissao", "Pa&rar a transmissão", "", False),
    ("Transmitir (&Y)", "", "ir_transmissao", "&Ir para a lista da transmissão", "", False),
    ("A&juda", "", "ajuda", "&Manual", "F1", False),
    ("A&juda", "", "novidades_ajuda", "&Novidades desta versão", "", False),
    ("A&juda", "", "atualizacao_automatica", "Atualização a&utomática", "", True),
    ("A&juda", "", "procurar_atualizacao", "Procurar &atualizações...", "", False),
    ("A&juda", "", "sobre", "&Sobre", "", False),
]
MENU_USUARIO = ["mensagens", "volume_usuario", "mudo_voz", "mudo_midia", "info_usuario",
                "operador", "mover", "expulsar_canal", "banir_canal", "expulsar_servidor", "banir_servidor"]
MENU_CANAL = ["entrar_canal", "sair_canal", "info_canal", "endereco_tt", "criar_canal", "atualizar_canal",
              "excluir_canal", "banidos:canal", "enviar_arquivo"]

TEXTOS = {c[2]: c[3] for c in COMANDOS}


class _Inatividade(ctypes.Structure):
    _fields_ = [("tam", ctypes.c_uint), ("quando", ctypes.c_uint)]


def segundos_parado():
    i = _Inatividade(ctypes.sizeof(_Inatividade), 0)
    if not ctypes.windll.user32.GetLastInputInfo(byref(i)):
        return 0
    return ((ctypes.windll.kernel32.GetTickCount() - i.quando) & 0xFFFFFFFF) / 1000


def _resumo_np(nomes):
    """Quantas mensagens de cada pessoa, começando por quem mandou mais."""
    conta = collections.Counter(nomes).most_common()
    partes = ["%d de %s" % (n, nome) for nome, n in conta[:6]]
    if len(nomes) == 1:
        return "Você recebeu 1 mensagem privada, de %s" % nomes[0]
    if len(conta) == 1:
        return "Você recebeu %d mensagens privadas de %s" % (len(nomes), nomes[0])
    if len(conta) > 6:
        partes.append("e de mais %d pessoa%s" % (len(conta) - 6, "" if len(conta) == 7 else "s"))
    return "Você recebeu %d mensagens privadas: %s" % (len(nomes), ", ".join(partes))


def texto_aparelhos(mudaram, antes, entrada, saida):
    """O aviso de som conectado ou desconectado. mudaram: {id: (nome, se chegou)}; antes: os ids em uso até agora."""
    partes, escolher = [], False
    for uid, (nome, chegou) in sorted(mudaram.items(), key=lambda i: (not i[1][1], not i[0].startswith("{0.0.1"))):
        mic = uid.startswith("{0.0.1")           # assim começam os de gravação no Windows
        uso = entrada if mic else saida
        # fora do WASAPI o id é outro, e o WinMM corta o nome em 31 letras
        em_uso = bool(uso and (uso.szDeviceID == uid or uso.szDeviceName and nome.startswith(uso.szDeviceName[:31])))
        if chegou:
            partes.append("%s: %s%s" % ("Novo microfone conectado" if mic else "Nova saída de som conectada", nome,
                                        ", já em uso" if em_uso else ""))
            escolher = escolher or not em_uso
        else:
            texto = "%s: %s" % ("Microfone desconectado" if mic else "Saída de som desconectada", nome)
            if uso and uid == antes[0 if mic else 1] and not em_uso:
                texto += ". Agora uso %s" % uso.szDeviceName
            partes.append(texto)
    if escolher:
        partes.append("Para escolher, abra as Preferências com F4, guia Sistema de som")
    return ". ".join(partes)


class Grupo:
    """O que as janelas do cliente dividem. Só uma aparece por vez, e só ela usa o microfone."""

    def __init__(self):
        self.janelas, self.atual = [], None
        self.atualizando = False
        self.pronta = ""                 # versão nova já baixada, esperando reiniciar
        self.reiniciar = False
        self.baixador = self.dialogo_baixar = self.dialogo_mic = None      # da redução de ruído forte
        self.ligar_forte = False


class Principal(wx.Frame):
    def __init__(self, cfg, abrir=None, grupo=None):
        super().__init__(None, title=NOME, size=(980, 680))
        self.grupo = grupo or Grupo()
        self.primeira = not self.grupo.janelas
        self.grupo.janelas.append(self)
        self.grupo.atual = self.grupo.atual or self
        self.foco = None                 # onde a pessoa estava, para voltar ao mesmo lugar
        self.conversas = {}              # número do usuário -> mensagens privadas desta sessão
        self.cfg, self.abrir_ao_iniciar = cfg, abrir
        self.fala = Fala(cfg)
        self.fala.prefixo = lambda: "" if self.na_frente() else self._nome_curto() + ": "
        self.n = Nucleo(cfg)
        self._zerar()
        self.servidor = None
        self.ultimo_canal = None         # (caminho, senha) para voltar após reconectar
        self.reconectar_em = 0           # em passos do relógio lento
        self.gravando = None
        self.midia = None                # {"tipo", "titulo", "endereco", "pausado", "duracao", "posicao"}
        self.ao_vivo = None              # captura.AoVivo, quando a transmissão é do computador
        self.programas, self.programa_escolhido = [], 0
        self.aparelhos, self.som_prazo = {}, 0       # o que foi conectado ou tirado, e quando refazer a lista
        self.preferencias = None         # a janela de Preferências, enquanto está aberta
        self.mic_tx = None               # True aberto, False fechado, None como a pessoa deixou
        self.preparando = False
        self.live, self.tocador_live = None, Tocador(self.n)      # live.Sessao, enquanto conectado
        self.tocador_teste, self.testando_mic = Tocador(self.n), False
        self.voz, self.vozes = 0, []     # a voz escolhida no modificador; 0 é a normal, e sempre começa nela
        self.passos = 0
        self.np = None                   # status anterior, enquanto o não perturbe está ativado
        self.np_avisados = {}            # usuário -> hora da última resposta automática
        self.np_perdidas = []            # (pessoa, nome, hora, texto) que chegaram durante o não perturbe
        self.ultimas = collections.deque(maxlen=len(RELER))      # as mais novas ficam no começo
        self.relida = ("", 0.0)          # qual foi relida e quando, para copiar na segunda vez
        self.recebidos = {}              # comando -> contas ou banidos que o servidor mandou
        self.fala.filtro = self.n.filtro = self.recebe
        self.privadas, self.partes = {}, {}
        # número: dict; as que acabaram ficam até a última, para a barra não voltar
        self.transferencias, self.janela_transf, self.transf_escondida = {}, None, False
        self.status_modo, self.ausente_auto = 0, False
        self.status_texto = cfg["status_msg"]
        self.ptt_apertado = self.ptt_ligado = False
        self.eu_falando = False
        self._montar_menu()
        self._montar_janela()
        self.CreateStatusBar()
        self.Bind(wx.EVT_CLOSE, self.ao_fechar)
        self.Bind(wx.EVT_MENU_OPEN, self.ao_abrir_menu)
        self.rapido, self.lento = Relogio(self, self.ao_passo), Relogio(self, self.ao_segundo)
        for erro in self.n.iniciar_som():
            self.registrar(erro)
        if cfg["ativacao_voz"]:
            self.n.aplicar_voz(False, True, None, 0)
        self._mostrar_nivel()
        self.arvore.SetFocus()
        self.rapido.Start(20)
        self.lento.Start(1000)
        wx.CallAfter(self.ao_iniciar)

    def _zerar(self):
        self.usuarios, self.canais, self.itens = {}, {}, {}
        self.arquivos, self.comandos_em_curso, self.senhas = [], {}, {}
        self.comando_atual, self.meu_canal, self.cabeca_fila = 0, 0, False
        self.anunciados, self.mudos = set(), set()
        self.alvo = 0                    # usuário escolhido fora da árvore, na lista de usuários online

    # ================================================================ montagem
    def _montar_menu(self):
        self.ids, self.itens_menu = {}, {}
        barra, menus, subs = wx.MenuBar(), {}, {}
        for menu, sub, ident, texto, atalho, marcavel in COMANDOS:
            if ident == "novidades" and not self.cfg["novidades_pendentes"]:
                continue             # só aparece para quem deixou para ver mais tarde
            if menu not in menus:
                menus[menu] = wx.Menu()
                barra.Append(menus[menu], menu)
            destino = menus[menu]
            if sub:
                if (menu, sub) not in subs:
                    subs[menu, sub] = wx.Menu()
                    destino.AppendSubMenu(subs[menu, sub], sub)
                destino = subs[menu, sub]
            num = wx.NewIdRef()
            self.ids[ident] = num
            tecla = self.cfg["atalhos"].get(ident, atalho)
            item = destino.Append(num, texto + ("\t" + tecla if tecla else ""),
                                  kind=wx.ITEM_CHECK if marcavel else wx.ITEM_NORMAL)
            self.itens_menu[ident] = item
            self.Bind(wx.EVT_MENU, lambda e, i=ident: self.executar(i), id=num)
        antiga = self.GetMenuBar()
        self.SetMenuBar(barra)
        if antiga:
            antiga.Destroy()
        self._marcar_menus()

    def executar(self, ident):
        nome, *argumentos = ident.split(":")
        getattr(self, "cmd_" + nome)(*argumentos)
        self._marcar_menus()

    def _marcar_menus(self):
        c, m = self.cfg, self.itens_menu
        for ident, valor in (("eco", c["cancelar_eco"]), ("agc", c["ganho_automatico"]),
                             ("ruido", bool(c["reducao"])), ("gravar", bool(self.gravando)),
                             ("pergunta", self.status_modo & MODO == 2), ("ouvir_me", c["ouvir_a_mim"]),
                             ("ptt", c["ptt_ativo"]), ("ativacao", self.n.por_voz),
                             ("fala", c["fala_ativa"]), ("sons", c["sons_ativos"]),
                             ("mudo_todos", self.n.tem(F.CLIENT_SNDOUTPUT_MUTE)), ("nao_perturbe", self.np is not None),
                             ("atualizacao_automatica", c["atualizar_sozinho"])):
            m[ident].Check(valor)
        tipo, uid = self.selecionado() if self.itens else (None, 0)
        u = self.usuarios.get(uid) if tipo == "u" else None
        for bit, *_ in INSCRICOES + INTERCEPTAR:
            m["inscrever:%d" % bit].Check(bool(u and u.uLocalSubscriptions & bit))
        cid = u.nChannelID if u else uid if tipo == "c" else self.meu_canal
        livres = self._transmissores(cid) if cid in self.canais else {}
        for bit, *_ in PERMISSOES:
            m["permitir:%d" % bit].Check(bool(u and livres.get(uid, 0) & bit))
            m["permitir_todos:%d" % bit].Check(bool(livres.get(TODOS, 0) & bit))

    def ao_abrir_menu(self, e):
        self._marcar_menus()
        e.Skip()

    def _montar_janela(self):
        p = wx.Panel(self)
        esq = D.Formulario(p, letras=False)
        self.arvore = esq.rotulado("Lista de &canais:", lambda: wx.TreeCtrl(
            p, style=wx.TR_HAS_BUTTONS | wx.TR_LINES_AT_ROOT | wx.TR_SINGLE))
        esq.s.GetItem(self.arvore).SetProportion(1)
        self.volume = esq.nivel("&Volume principal:", self.cfg["volume"])
        self.microfone = esq.nivel("&Ganho do microfone:", self.cfg["microfone"])
        self.nivel = esq.nivel("&Nível de ativação de voz:", self.cfg["nivel_voz"])
        self.rotulo_nivel = self.nivel.GetPrevSibling()
        self.lista_voz = esq.rotulado("Modificador de voz:", lambda: D.ListaTransmissao(
            p, self.voz_texto, self.voz_ajustar, self.voz_acionar))
        self.lista_voz.SetMinSize((-1, 80))
        self.lista_voz.GetPrevSibling().Hide()
        self.lista_voz.Hide()
        self.lista_live = esq.rotulado("Javes Live:", lambda: D.ListaTransmissao(
            p, self.live_texto, self.live_ajustar, self.live_acionar))
        self.lista_live.SetMinSize((-1, 110))
        self.lista_live.GetPrevSibling().Hide()
        self.lista_live.Hide()
        self.transmissao = esq.rotulado("Transmissão:", lambda: D.ListaTransmissao(
            p, self.transmissao_texto, self.transmissao_ajustar, self.transmissao_acionar))
        self.transmissao.SetMinSize((-1, 130))
        self.transmissao.GetPrevSibling().Hide()
        self.transmissao.Hide()
        self.guias = wx.Notebook(p)
        self.guias.SetName("Guias")
        self._guia_chat()
        self._guia_arquivos()
        self._guia_midia()
        self._guia_forum()
        geral = wx.BoxSizer(wx.HORIZONTAL)
        geral.Add(esq.s, 2, wx.EXPAND)
        geral.Add(self.guias, 3, D.BORDA, 4)
        p.SetSizer(geral)
        self.painel_esq = esq.s
        self.volume.Bind(wx.EVT_SLIDER, lambda e: self._mudou_nivel("volume", self.volume))
        self.microfone.Bind(wx.EVT_SLIDER, lambda e: self._mudou_nivel("microfone", self.microfone))
        self.nivel.Bind(wx.EVT_SLIDER, lambda e: self._mudou_nivel("nivel_voz", self.nivel))
        self.arvore.Bind(wx.EVT_TREE_ITEM_ACTIVATED, self.ao_ativar)
        self._resto = None                       # o relógio que lê o fim de um tópico grande
        self.nomes = NomesInteiros(self.arvore)
        self.arvore.Bind(wx.EVT_TREE_SEL_CHANGED, self.ao_focar_item)
        self.arvore.Bind(wx.EVT_SET_FOCUS, self.ao_focar_item)
        self.arvore.Bind(wx.EVT_CONTEXT_MENU, self.ao_menu_contexto)
        self.raiz_vazia()

    def _guia_chat(self):
        p = wx.Panel(self.guias)
        f = D.Formulario(p, letras=False)
        self.chat = f.lista("&Histórico do chat:")
        f.s.GetItem(self.chat).SetProportion(1)
        self.campo = f.rotulado("&Mensagem:", lambda: D.CampoMensagem(p, self.enviar_canal))
        self.botao_enviar = f.botao("&Enviar", self.enviar_canal)
        p.SetSizer(f.s)
        self.chat.Bind(wx.EVT_KEY_DOWN, self.ao_teclar_chat)
        self.guias.AddPage(p, "Chat")

    def _guia_arquivos(self):
        p = wx.Panel(self.guias)
        f = D.Formulario(p, letras=False)
        self.lista_arquivos = f.rotulado("&Arquivos no canal:", lambda: wx.ListCtrl(
            p, style=wx.LC_REPORT | wx.LC_SINGLE_SEL))
        f.s.GetItem(self.lista_arquivos).SetProportion(1)
        for n, (titulo, largura) in enumerate((("Nome", 220), ("Tamanho", 80), ("Dono", 100), ("Enviado em", 140))):
            self.lista_arquivos.InsertColumn(n, titulo, width=largura)
        self.lista_arquivos.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda e: self.cmd_baixar_arquivo())
        f.botao("&Baixar", self.cmd_baixar_arquivo)
        f.botao("E&xcluir", self.cmd_excluir_arquivo)
        f.botao("En&viar arquivo...", self.cmd_enviar_arquivo)
        p.SetSizer(f.s)
        self.guias.AddPage(p, "Arquivos")

    def _guia_midia(self):
        p = wx.Panel(self.guias)
        f = D.Formulario(p, letras=False)
        self.midia_arquivo = f.texto("&Arquivo para transmitir ao canal:", self.cfg["midia_arquivo"])
        f.botao("Pr&ocurar...", self.escolher_midia)
        self.botao_midia = f.botao("Re&produzir", self.reproduzir_ou_pausar)
        f.botao("Pa&rar", lambda: self.parar_midia())
        self.midia_info = f.texto("&Informações da mídia:", "Nenhuma mídia tocando", leitura=True)
        self.midia_posicao = f.nivel("&Posição, em por cento:", 0)
        self.midia_volume = f.nivel("&Volume da transmissão na sala (50 é o som original):", self.cfg["midia_volume"])
        self.midia_volume_eu = f.nivel("Volume da transmissão para &mim (50 é o normal):", self.cfg["volume_midia_inicial"])
        self.midia_repetir = f.caixa("Repe&tir ao terminar", self.cfg["midia_repetir"])
        p.SetSizer(f.s)
        self.midia_posicao.Bind(wx.EVT_SLIDER, lambda e: self.mudar_posicao())
        self.midia_volume.Bind(wx.EVT_SLIDER, lambda e: self.mudar_volume_midia())
        self.midia_volume_eu.Bind(wx.EVT_SLIDER, lambda e: self.mudar_volume_eu())
        self.midia_repetir.Bind(wx.EVT_CHECKBOX, lambda e: self.cfg.__setitem__(
            "midia_repetir", self.midia_repetir.Value))
        self.guias.AddPage(p, "Mídia")

    def _guia_forum(self):
        p = wx.Panel(self.guias)
        f = D.Formulario(p, letras=False)
        self.forum_onde = f.texto("Onde você está no fórum:", "Categorias", leitura=True)
        self.forum_lista = f.rotulado("Fórum. Enter abre, Backspace volta:", lambda: wx.ListBox(
            p, style=wx.LB_SINGLE | wx.WANTS_CHARS))
        f.s.GetItem(self.forum_lista).SetProportion(1)
        f.botao("Voltar", self.forum_voltar)
        f.botao("Atualizar", self.forum_abrir)
        self.forum_botao = f.botao("Criar tópico nesta categoria", self.forum_participar)
        self.forum_conta = f.botao("Entrar com o Clube AGB", self.forum_entrar_ou_sair)
        p.SetSizer(f.s)
        self.guias.AddPage(p, "Fórum")
        # cada nível guarda (tipo, título, número) e a posição de onde a pessoa saiu
        self.forum_pilha, self.forum_itens, self.forum_pedido = [("categorias", "Categorias", 0)], None, 0
        self.forum_posicoes, self.forum_fechado, self.forum_rascunhos = [0], False, {}
        if self.primeira and self.cfg["clube_senha"]:
            forum.conta.guardada = (self.cfg["clube_email"], self.cfg["clube_senha"])
        self._mostrar_conta()
        self.forum_lista.Bind(wx.EVT_KEY_DOWN, self.ao_teclar_forum)
        self.forum_lista.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.forum_entrar())
        self.guias.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, self.ao_trocar_guia)

    # ================================================================ utilidades
    def ao_iniciar(self):
        if not self.primeira:
            self.cmd_conectar()
            return
        atualizador.abriu_bem()
        self.n.tocar("abertura")
        self._oferecer_novidades()
        if self.cfg.aviso:
            D.avisar(self, self.cfg.aviso)
        if self.abrir_ao_iniciar:
            try:
                alvo = self.abrir_ao_iniciar
                s = ttfile.ler_endereco(alvo) if alvo.lower().startswith("tt:") else ttfile.ler_arquivo(alvo)[0]
                self.conectar(s)
            except (OSError, ValueError) as erro:
                D.avisar(self, "Não consegui abrir: %s" % erro)
        elif self.cfg["conectar_ultimo"] and self.cfg["ultimo_servidor"]:
            self.conectar(dict(self.cfg["ultimo_servidor"]))
        elif self.cfg["lista_ao_iniciar"]:
            self.cmd_conectar()

    def registrar(self, texto):
        """Escreve na guia Chat e na barra de status, sem mexer na posição de quem está lendo."""
        if self.cfg["mostrar_hora"]:
            linha = "%s, %s" % (texto, datetime.now().strftime("%H:%M"))
        else:
            linha = texto
        lendo = self.FindFocus() is self.chat
        atual = self.chat.GetSelection()
        D.acrescentar(self.chat, linha)
        if self.chat.Count > 3000:
            self.chat.Delete(0)
            if lendo and atual > 0:
                self.chat.SetSelection(atual - 1)
        if not lendo:
            self.chat.SetSelection(self.chat.Count - 1)
        if self.GetStatusBar():
            self.SetStatusText(texto.replace("\n", " "))

    def avisar_evento(self, evento_fala, texto, som=None):
        self.registrar(texto)
        self.fala.evento(evento_fala, texto)
        if som:
            self.n.tocar(som)

    def opcao(self, texto):
        self.registrar(texto)
        self.fala.evento("opcoes", texto)

    def problema(self, texto):
        """Resposta a um comando que não deu certo: sempre fala."""
        self.registrar(texto)
        self.fala.dizer(texto)

    def nome(self, u):
        if self.cfg["mostrar_login"] and u.szUsername:
            return u.szUsername
        return u.szNickname or u.szUsername or "Sem nome"

    def nome_canal(self, cid):
        c = self.canais.get(cid)
        if not c:
            return "canal desconhecido"
        return c.szName if c.nParentID else (self.n.getServerProperties().szServerName or "canal principal")

    def comando(self, num, tipo, dados=None):
        """Guarda o tipo do comando enviado, para tratar a resposta. Zero ou menos é falha."""
        if num > 0:
            self.comandos_em_curso[num] = (tipo, dados)
            return True
        self.problema("Não consegui enviar o comando ao servidor")
        return False

    def listar(self, num, chegou):
        """Um comando que devolve contas ou banidos. chegou(itens, erro) é chamada uma vez."""
        self.comando(num, "lista", chegou)

    def exigir_conexao(self):
        if self.n.conectado():
            return True
        self.problema("Você não está conectado a um servidor")
        return False

    def exigir_canal(self):
        if self.exigir_conexao() and self.meu_canal:
            return True
        if self.n.conectado():
            self.problema("Você não está em um canal")
        return False

    def selecionado(self):
        i = self.arvore.GetSelection()
        dado = self.arvore.GetItemData(i) if i and i.IsOk() else None
        return dado or (None, 0)

    def usuario_sel(self):
        if not self.exigir_conexao():
            return None
        if self.alvo:
            if self.alvo not in self.usuarios:
                self.problema("Este usuário saiu do servidor")
            return self.usuarios.get(self.alvo)
        tipo, ident = self.selecionado()
        if tipo == "u" and ident in self.usuarios:
            return self.usuarios[ident]
        self.problema("Selecione um usuário na lista de canais")
        return None

    def canal_sel(self):
        """O canal selecionado, ou o canal do usuário selecionado."""
        if not self.exigir_conexao():
            return None
        tipo, ident = self.selecionado()
        if tipo == "u" and ident in self.usuarios:
            ident = self.usuarios[ident].nChannelID
        if ident in self.canais:
            return self.canais[ident]
        self.problema("Selecione um canal na lista de canais")
        return None

    # ================================================================ árvore
    def raiz_vazia(self):
        self.nomes.tirar_todos()
        self.arvore.DeleteAllItems()
        self.itens = {}
        self.arvore.SelectItem(self.arvore.AddRoot("Desconectado"))

    def _na_arvore(self, chave):
        """(o que cabe no item, o resto). O leitor de telas só lê os primeiros 260 caracteres de um item."""
        texto = self.texto_item(chave)
        if len(texto) <= CABE_NA_ARVORE:
            return texto, ""
        corte = texto.rfind(" ", CABE_NA_ARVORE - 60, CABE_NA_ARVORE + 1)
        corte = corte if corte > 0 else CABE_NA_ARVORE
        return texto[:corte], texto[corte:].strip()

    def _nomear(self, chave):
        """O item mostra o que cabe, e o leitor de telas recebe o texto inteiro."""
        if self._na_arvore(chave)[1]:
            self.nomes.por(self.itens[chave], self.texto_item(chave))
        else:
            self.nomes.tirar(self.itens[chave])

    def ao_focar_item(self, e):
        """Se o Windows não aceitou o nome inteiro, fala o fim do tópico depois que o leitor ler o item."""
        e.Skip()
        chave = self.selecionado()
        if self.itens.get(chave) and self.nomes.tem(self.itens[chave]):
            return
        if chave[0] != "c" or chave[1] not in self.canais or not self._na_arvore(chave)[1]:
            return

        def falar():
            if self and self.arvore.HasFocus() and self.selecionado() == chave and chave[1] in self.canais:
                resto = self._na_arvore(chave)[1]
                if resto:
                    self.fala.dizer(resto)
        if self._resto:
            self._resto.Stop()
        self._resto = wx.CallLater(300, falar)

    def texto_item(self, chave):
        tipo, ident = chave
        if tipo == "c":
            c = self.canais[ident]
            texto = self.nome_canal(ident)
            if self.cfg["mostrar_contagem"]:
                texto += " (%d)" % sum(u.nChannelID == ident for u in self.usuarios.values())
            if c.uChannelType & 0x40:
                texto += ", oculto"
            if c.bPassword:
                texto += ", protegido por senha"
            if self.cfg["mostrar_topico"] and c.szTopic:
                texto += ", tópico: " + " ".join(c.szTopic.split())
            return texto
        u = self.usuarios[ident]
        partes = [self.nome(u)]
        modo = u.nStatusMode & MODO
        if self.cfg["mostrar_status"]:
            partes.append({1: "ausente", 2: "pergunta"}.get(modo, "disponível"))
            if u.szStatusMsg:
                partes.append(u.szStatusMsg)
        eu = ident == self.n.getMyUserID()
        if self.cfg["mostrar_falando"] and (self.eu_falando if eu else u.uUserState & T.UserState.USERSTATE_VOICE):
            partes.append("falando")
        if u.nStatusMode & TX_MIDIA:
            partes.append("transmitindo mídia")
        elif u.nStatusMode & MIDIA_PAUSADA:
            partes.append("mídia pausada")
        if (ident, S.STREAMTYPE_VOICE) in self.mudos:
            partes.append("mudo")
        if (ident, S.STREAMTYPE_MEDIAFILE_AUDIO) in self.mudos:
            partes.append("mídia muda")
        if u.nChannelID and self.n.operador(u.nChannelID, ident):
            partes.append("operador")
        if u.uUserType & T.UserType.USERTYPE_ADMIN:
            partes.append("administrador")
        if self.cfg["mostrar_genero"] in GENERO_ESCRITO:
            # como no cliente oficial: quem não informa nada aparece como masculino
            g = 2 if u.nStatusMode & GENEROS[2] else 1 if u.nStatusMode & GENEROS[1] else 0
            partes.append(GENERO_ESCRITO[self.cfg["mostrar_genero"]][g])
        return ", ".join(partes)

    def _ordem(self, chave):
        tipo, ident = chave
        if tipo == "u":
            return 0, self.nome(self.usuarios[ident]).casefold(), ident
        return 1, self.canais[ident].szName.casefold(), ident

    def por_item(self, chave):
        if chave in self.itens:
            self.atualizar_item(chave)
            return
        tipo, ident = chave
        pai = self.canais[ident].nParentID if tipo == "c" else self.usuarios[ident].nChannelID
        if not pai:
            if tipo == "c":
                self.nomes.tirar_todos()
                self.arvore.DeleteAllItems()
                self.itens = {chave: self.arvore.AddRoot(self._na_arvore(chave)[0], data=chave)}
                self._nomear(chave)
                self.arvore.SelectItem(self.itens[chave])
            return
        item_pai = self.itens.get(("c", pai))
        if not item_pai:
            return
        posicao, ordem = 0, self._ordem(chave)
        filho, cookie = self.arvore.GetFirstChild(item_pai)
        while filho.IsOk() and self._ordem(self.arvore.GetItemData(filho)) < ordem:
            posicao += 1
            filho, cookie = self.arvore.GetNextChild(item_pai, cookie)
        self.itens[chave] = self.arvore.InsertItem(item_pai, posicao, self._na_arvore(chave)[0], data=chave)
        self._nomear(chave)
        if tipo == "u":
            self.atualizar_item(("c", pai))
        if self.cfg["expandir_canais"] or pai == self.n.getRootChannelID() or pai == self.meu_canal:
            self.arvore.Expand(item_pai)

    def tirar_item(self, chave):
        item = self.itens.pop(chave, None)
        if not item:
            return
        pai = self.arvore.GetItemParent(item)
        if self.arvore.GetSelection() == item and pai.IsOk():
            vizinho = self.arvore.GetNextSibling(item)
            if not vizinho.IsOk():
                vizinho = self.arvore.GetPrevSibling(item)
            self.arvore.SelectItem(vizinho if vizinho.IsOk() else pai)
        self.nomes.tirar(item)
        self.arvore.Delete(item)

    def atualizar_item(self, chave):
        item = self.itens.get(chave)
        if item:
            self._nomear(chave)
            texto = self._na_arvore(chave)[0]
            if texto != self.arvore.GetItemText(item):   # evita o leitor de tela repetir
                self.arvore.SetItemText(item, texto)

    def ao_ativar(self, e):
        tipo, ident = self.selecionado()
        if tipo == "u":
            self.cmd_mensagens()
        elif tipo == "c":
            self.cmd_sair_canal() if ident == self.meu_canal else self.cmd_entrar_canal()
        else:
            self.cmd_conectar()

    def ao_menu_contexto(self, e):
        tipo, uid = self.selecionado()
        menu = wx.Menu()
        opcoes = self.opcoes_usuario(uid) if tipo == "u" else [
            (i, TEXTOS[i]) for i in (MENU_CANAL if tipo == "c" else ["conectar"])]
        for ident, texto in opcoes:
            menu.Append(self.ids[ident], texto)
        self.arvore.PopupMenu(menu)
        menu.Destroy()

    def opcoes_usuario(self, uid):
        """Os comandos que servem para este usuário e que eu tenho direito de usar."""
        u = self.usuarios.get(uid)
        if not u:
            return []
        fora = set()
        if uid == self.n.getMyUserID():
            fora |= {"mensagens", "expulsar_canal", "banir_canal", "expulsar_servidor", "banir_servidor"}
        if not u.nChannelID:
            fora |= {"operador", "expulsar_canal", "banir_canal"}
        opero = bool(u.nChannelID) and self.n.operador(u.nChannelID)
        if not self.n.pode(R.USERRIGHT_KICK_USERS):
            fora |= {"expulsar_servidor"} | (set() if opero else {"expulsar_canal"})
        if not self.n.pode(R.USERRIGHT_BAN_USERS):
            fora |= {"banir_servidor"} | (set() if opero else {"banir_canal"})
        if not self.n.pode(R.USERRIGHT_MOVE_USERS):
            fora.add("mover")
        return [(i, TEXTOS[i]) for i in MENU_USUARIO if i not in fora]

    # ================================================================ relógios
    def ao_passo(self):
        for _ in range(300):
            msg = self.n.getMessage(0)
            if not msg.nClientEvent:
                break
            self.tratar(msg)
        for j in list(self.privadas.values()):
            j.liberar()
        if self.janela_transf:
            self.janela_transf.liberar()
        self._verificar_ptt()
        if self.som_prazo and time.monotonic() > self.som_prazo:
            self._atualizar_aparelhos()
        if self.live:
            self.live.passo()
        if self.n.modificador and self.n.modificador.erro():
            logging.error("O microfone parou no modificador de voz: 0x%08X", self.n.modificador.erro() & 0xFFFFFFFF)
            self.n.fechar_modificador()
        elif self.n.modificador and self.n.modificador.recusado():
            logging.error("O SDK recusou a voz do modificador; abrindo outra sessão")
            self.n.fechar_modificador()
            self.n.canal_da_sessao = 0
        elif self.n.modificador and self.n.modificador.reducao_parou():
            self._reducao_parou(self.n.modificador.reducao_parou())
        if self.n.voz_pendente:
            self._aplicar_voz()
        falando = self.n.falando()
        if falando != self.eu_falando:
            if self.n.modificador and self.n.por_voz and not self.ptt_ligado and self.mic_tx is not True:
                self.n.tocar("transmissao_iniciada" if falando else "transmissao_parada")
            self.eu_falando = falando
            self.atualizar_item(("u", self.n.getMyUserID()))

    def ao_segundo(self):
        self.passos += 1
        if self is self.grupo.janelas[0] and self.cfg["atualizar_sozinho"] and self.passos % 10800 == 8 and pastas.BASE:
            self.atualizar_programa()
        if self.grupo.pronta and self.na_frente() and self.passos % 15 == 0:
            self._oferecer_reinicio()
        self._volume_proprio()
        if self.transferencias:
            self._mostrar_transferencias()
        if self.live:
            self.lista_live.atualizar()
        if self.reconectar_em:
            self.reconectar_em -= 1
            if not self.reconectar_em:
                self._ligar()
        self._verificar_ausencia()
        self.transmissao.atualizar()
        if self.ao_vivo and self.ao_vivo.fonte.erro:
            erro, self.ao_vivo.fonte.erro = self.ao_vivo.fonte.erro, ""
            self.problema(erro + ". Escolha outro programa na lista da transmissão, ou pare a transmissão")

    def _verificar_ptt(self):
        c = self.cfg
        if not c["ptt_ativo"] or not c["ptt_teclas"] or not self.na_frente():
            return
        apertado = all(D.tecla_apertada(v) for v in c["ptt_teclas"])
        if apertado == self.ptt_apertado:
            return
        self.ptt_apertado = apertado
        if c["ptt_trava"]:
            if apertado:
                self._transmitir_voz(not self.ptt_ligado)
        else:
            self._transmitir_voz(apertado)

    def _transmitir_voz(self, ligar):
        if ligar and not self.meu_canal:
            return
        if ligar == self.ptt_ligado:
            return
        self.ptt_ligado = ligar
        self._aplicar_voz()
        self.n.tocar("tecla_falar")
        if self.cfg["ptt_trava"]:
            self.fala.evento("transmissao", "Falando" if ligar else "Parou de falar")

    def _aplicar_voz(self):
        """Junta a tecla de falar, a ativação por voz e o microfone da transmissão."""
        falar = bool(self.meu_canal) and (self.ptt_ligado or self.mic_tx is True)
        quer = self.cfg["ativacao_voz"] and self.mic_tx is not False and self.na_frente()
        if self.testando_mic:                    # a sala não precisa ouvir o teste
            falar = quer = False
        pc = ganho_da_sala(self.midia_volume.Value) if self._pc_no_microfone() else None
        canal = self.meu_canal if self.na_frente() or falar or pc is not None else 0
        try:
            self.n.aplicar_voz(falar, quer, self.voz if self.lista_voz.IsShown() else None, canal, pc)
        except ErroVoz as erro:
            logging.error("Modificador de voz: %s", erro)
            self.voz = 0
            tratava = self.n.trata()
            self.n.sem_tratamento = True
            self.n.aplicar_audio()
            self.n.aplicar_voz(falar, quer, None, canal)
            self._mostrar_voz()
            self.lista_voz.SetSelection(0)
            if tratava:
                self.problema("As melhorias do microfone pararam: %s. Você está com o microfone normal" % erro)
            else:
                self.problema("O modificador parou: %s. Você está com a voz normal" % erro)
            if pc is not None:
                wx.CallAfter(self.parar_midia)

    def _pc_no_microfone(self):
        return bool(self.midia and self.midia.get("no_microfone"))

    def _verificar_ausencia(self):
        limite = self.cfg["ausente_segundos"]
        if not limite or not self.n.conectado():
            return
        parado = segundos_parado() >= limite
        if parado and not self.ausente_auto and self.status_modo & MODO == 0:
            self.ausente_auto = True
            self.status_modo |= 1
            self.enviar_status(self.cfg["ausente_msg"] or self.status_texto)
        elif not parado and self.ausente_auto:
            self.ausente_auto = False
            self.status_modo &= ~MODO
            self.enviar_status()

    # ================================================================ eventos do SDK
    def tratar(self, m):
        e = m.nClientEvent
        if e == E.CLIENTEVENT_CON_SUCCESS:
            s = self.servidor
            num = self.n.doLogin(s["apelido"] or self.cfg["apelido"], s["usuario"], s["senha"],
                                 "%s %s" % (NOME, VERSAO))
            self.comando(num, "login")
        elif e == E.CLIENTEVENT_CON_FAILED:
            self.n.disconnect()
            self.avisar_evento("conexao", "Não consegui conectar a %s" % self.servidor["nome"])
            if self.ultimo_canal is not None and self.cfg["reconectar"]:
                self.reconectar_em = 5
        elif e == E.CLIENTEVENT_CON_CRYPT_ERROR:
            self.n.disconnect()
            self.problema("Erro de criptografia: %s" % m.clienterrormsg.szErrorMsg)
        elif e == E.CLIENTEVENT_CON_LOST:
            self._conexao_perdida()
        elif e == E.CLIENTEVENT_CMD_PROCESSING:
            if m.bActive:
                self.comando_atual = m.nSource
            else:
                self.comando_atual = 0
                recebidos = self.recebidos.pop(m.nSource, [])
                tipo, dados = self.comandos_em_curso.pop(m.nSource, (None, None))
                if tipo == "lista":
                    wx.CallAfter(dados, recebidos, "")
                elif tipo:
                    self._comando_concluido(tipo, dados)
        elif e == E.CLIENTEVENT_CMD_ERROR:
            tipo, dados = self.comandos_em_curso.pop(m.nSource, (None, None))
            wx.CallAfter(self._erro_comando, m.clienterrormsg.nErrorNo, m.clienterrormsg.szErrorMsg, tipo, dados)
        elif e == E.CLIENTEVENT_CMD_MYSELF_LOGGEDOUT:
            wx.CallAfter(self.desconectar)
        elif e == E.CLIENTEVENT_CMD_MYSELF_KICKED:
            quem = self.nome(m.user) if m.ttType == T.TTType.USER else "usuário desconhecido"
            self.avisar_evento("conexao", "Você foi expulso do %s por %s" % (
                "canal" if m.nSource else "servidor", quem))
            if not m.nSource:
                self.ultimo_canal = None      # expulsão do servidor não reconecta
        elif e == E.CLIENTEVENT_CMD_SERVER_UPDATE:
            self.atualizar_item(("c", self.n.getRootChannelID()))
            self._titulo()
        elif e == E.CLIENTEVENT_CMD_USERACCOUNT:
            self.recebidos.setdefault(self.comando_atual, []).append(T.UserAccount.from_buffer_copy(m.useraccount))
        elif e == E.CLIENTEVENT_CMD_BANNEDUSER:
            self.recebidos.setdefault(self.comando_atual, []).append(T.BannedUser.from_buffer_copy(m.banneduser))
        elif e == E.CLIENTEVENT_CMD_SERVERSTATISTICS:
            wx.CallAfter(self._mostrar_estatisticas, foto(m.serverstatistics))
        elif e in (E.CLIENTEVENT_CMD_CHANNEL_NEW, E.CLIENTEVENT_CMD_CHANNEL_UPDATE):
            self._canal_mudou(m.channel)
        elif e == E.CLIENTEVENT_CMD_CHANNEL_REMOVE:
            self.tirar_item(("c", m.channel.nChannelID))
            self.canais.pop(m.channel.nChannelID, None)
        elif e == E.CLIENTEVENT_CMD_USER_LOGGEDIN:
            u = foto(m.user)
            self.usuarios[u.nUserID] = u
            self._preparar_usuario(u)
            if self._anunciar(u):
                self.avisar_evento("entrou_servidor", "%s conectou-se" % self.nome(u), "entrou_servidor")
        elif e == E.CLIENTEVENT_CMD_USER_LOGGEDOUT:
            u = foto(m.user)
            self.tirar_item(("u", u.nUserID))
            self.usuarios.pop(u.nUserID, None)
            self.anunciados.discard(u.nUserID)
            self._esquecer_conversa(u.nUserID, "%s desconectou, e as mensagens foram apagadas" % self.nome(u))
            if self._anunciar(u):
                self.avisar_evento("saiu_servidor", "%s desconectou-se" % self.nome(u), "saiu_servidor")
        elif e == E.CLIENTEVENT_CMD_USER_UPDATE:
            self._usuario_mudou(foto(m.user))
        elif e == E.CLIENTEVENT_USER_STATECHANGE:
            u = foto(m.user)
            if u.nUserID in self.usuarios:
                self.usuarios[u.nUserID] = u
                self.atualizar_item(("u", u.nUserID))
        elif e == E.CLIENTEVENT_CMD_USER_JOINED:
            self._usuario_entrou(foto(m.user))
        elif e == E.CLIENTEVENT_CMD_USER_LEFT:
            self._usuario_saiu(m.nSource, foto(m.user))
        elif e == E.CLIENTEVENT_CMD_USER_TEXTMSG:
            self._mensagem(m.textmessage)
        elif e in (E.CLIENTEVENT_CMD_FILE_NEW, E.CLIENTEVENT_CMD_FILE_REMOVE):
            self._arquivo_mudou(m.remotefile, e == E.CLIENTEVENT_CMD_FILE_NEW)
        elif e == E.CLIENTEVENT_FILETRANSFER:
            self._transferencia(m.filetransfer)
        elif e == E.CLIENTEVENT_INTERNAL_ERROR:
            self.problema(erro_texto(m.clienterrormsg.nErrorNo, m.clienterrormsg.szErrorMsg))
        elif e == E.CLIENTEVENT_VOICE_ACTIVATION:
            self.n.tocar("transmissao_iniciada" if m.bActive else "transmissao_parada")
        elif e == E.CLIENTEVENT_STREAM_MEDIAFILE:
            self._midia_mudou(m.mediafileinfo)
        elif e in (E.CLIENTEVENT_SOUNDDEVICE_NEW_DEFAULT_INPUT, E.CLIENTEVENT_SOUNDDEVICE_NEW_DEFAULT_OUTPUT,
                   E.CLIENTEVENT_SOUNDDEVICE_NEW_DEFAULT_INPUT_COMDEVICE,
                   E.CLIENTEVENT_SOUNDDEVICE_NEW_DEFAULT_OUTPUT_COMDEVICE):
            self._som_mudou()
        elif e == E.CLIENTEVENT_SOUNDDEVICE_UNPLUGGED:
            self._aparelho_mudou(m.sounddevice, False)
        elif e in (E.CLIENTEVENT_SOUNDDEVICE_ADDED, E.CLIENTEVENT_SOUNDDEVICE_REMOVED):
            self._aparelho_mudou(m.sounddevice, e == E.CLIENTEVENT_SOUNDDEVICE_ADDED)
        elif e == E.CLIENTEVENT_LOCAL_MEDIAFILE and m.nSource == self.tocador_live.numero:
            self.tocador_live.mudou(m.mediafileinfo.nStatus)
        elif e == E.CLIENTEVENT_LOCAL_MEDIAFILE and m.nSource == self.tocador_teste.numero:
            self.tocador_teste.mudou(m.mediafileinfo.nStatus)
        elif e == E.CLIENTEVENT_AUDIOINPUT and self.n.modificador and m.audioinputprogress.uQueueMSec > 400:
            self.n.modificador.pular(m.audioinputprogress.uQueueMSec - 60)

    def _som_mudou(self, forcar=False):
        """Um fone com microfone gera vários avisos de uma vez. Espera acabar, e atualiza uma vez só."""
        if forcar or not self.cfg["entrada_uid"] or not self.cfg["saida_uid"]:
            self.som_prazo = time.monotonic() + 1.5

    def _aparelho_mudou(self, aparelho, chegou):
        self.aparelhos[aparelho.szDeviceID] = aparelho.szDeviceName, chegou
        self._som_mudou(True)

    def _atualizar_aparelhos(self):
        """Refaz a lista de dispositivos, inclusive a das Preferências abertas, e conta o que mudou."""
        self.som_prazo, mudaram, self.aparelhos = 0, self.aparelhos, {}
        antes = [a and (a.szDeviceID or a.szDeviceName) for a in (self.n.entrada, self.n.saida)]
        if self.preferencias:
            self.preferencias.parar_teste()
        self.reiniciar_som()
        if self.preferencias:
            self.preferencias.relistar()
        if mudaram and self is self.grupo.atual:
            self.avisar_evento("aparelhos", texto_aparelhos(mudaram, antes, self.n.entrada, self.n.saida))

    def reiniciar_som(self):
        for erro in self.n.iniciar_som():
            self.problema(erro)
        self._aplicar_voz()

    def _anunciar(self, u):
        """Não anuncia quem já estava lá quando eu entrei, nem a mim mesmo."""
        tipo = self.comandos_em_curso.get(self.comando_atual, (None,))[0]
        return tipo != "login" and u.nUserID != self.n.getMyUserID()

    # ---- conexão
    def conectar(self, servidor):
        self.desconectar(silencio=True)
        self.servidor = servidor
        self.ultimo_canal = None
        self.cfg["ultimo_servidor"] = dict(servidor)
        self.cfg.salvar()
        self._ligar()

    def _ligar(self):
        s = self.servidor
        self.n.disconnect()
        self.registrar("Conectando a %s" % s["nome"])
        if s["criptografado"] and not self._certificados(s):
            self.problema("Não consegui preparar os certificados deste servidor")
            return
        if not self.n.connect(s["endereco"], s["tcp"], s["udp"], self.cfg["porta_tcp_local"],
                              self.cfg["porta_udp_local"], s["criptografado"]):
            self.avisar_evento("conexao", "Não consegui conectar a %s" % s["nome"])
            if self.ultimo_canal is not None and self.cfg["reconectar"]:
                self.reconectar_em = 5

    def _certificados(self, s):
        if not (s["ca_pem"] or s["cert_pem"] or s["chave_pem"]):
            return True
        contexto, temporarios = T.EncryptionContext(), []
        try:
            for campo, dado in (("szCAFile", s["ca_pem"]), ("szCertificateFile", s["cert_pem"]),
                                ("szPrivateKeyFile", s["chave_pem"])):
                if dado:
                    fd, caminho = tempfile.mkstemp(suffix=".pem", dir=PASTA)
                    temporarios.append(caminho)
                    with os.fdopen(fd, "w", encoding="utf-8") as arq:
                        arq.write(dado)
                    setattr(contexto, campo, caminho)
            contexto.bVerifyPeer, contexto.bVerifyClientOnce = s["verificar_par"], True
            contexto.nVerifyDepth = 0 if s["verificar_par"] else -1
            return bool(self.n.setEncryptionContext(contexto))
        finally:
            for caminho in temporarios:
                os.unlink(caminho)

    def _limpar_sessao(self):
        if self.gravando:
            self._parar_gravacao()
        self.parar_midia(avisar=False)
        self.ptt_ligado = False
        self.n.saiu_do_canal()
        self.n.enableVoiceTransmission(False)
        self.n.canal_agc = None
        self.partes.clear()
        for d in self.transferencias.values():
            if d["andando"]:
                d["andando"] = False
                self.problema("A transferência de %s foi interrompida" % d["nome"])
                if d["baixar"]:
                    self._apagar_pedaco(d["caminho"])
        self._mostrar_transferencias()
        for uid in set(self.conversas) | set(self.privadas):
            self._esquecer_conversa(uid, "Você desconectou, e as mensagens foram apagadas")
        self._zerar()
        self.raiz_vazia()
        self.lista_arquivos.DeleteAllItems()
        self._titulo()

    def desconectar(self, silencio=False):
        ligado = self.n.tem(F.CLIENT_CONNECTED) or self.n.tem(F.CLIENT_CONNECTING)
        self.reconectar_em, self.ultimo_canal = 0, None
        if ligado:
            self._guardar_ultimo_canal()
        self.n.disconnect()
        while self.n.getMessage(0).nClientEvent:
            pass
        self._limpar_sessao()
        self.np_perdidas = []
        if ligado and not silencio:
            self.avisar_evento("conexao", "Desconectado do servidor")

    def _guardar_ultimo_canal(self):
        """Lembra o canal no servidor salvo, se a opção estiver marcada nele."""
        s = self.servidor
        if not s or not s["ultimo_canal"] or not self.meu_canal:
            return
        caminho = self.n.getChannelPath(self.meu_canal)
        senha = self.senhas.get(self.meu_canal, "")      # a que o servidor deu a moderadores nunca é guardada
        for salvo in self.cfg["servidores"] + [self.cfg["ultimo_servidor"] or {}]:
            if salvo and all(salvo[c] == s[c] for c in ("nome", "endereco", "tcp", "usuario")):
                salvo["canal"], salvo["senha_canal"] = caminho, senha
        self.cfg.salvar()

    def _conexao_perdida(self):
        if self.meu_canal:
            self.ultimo_canal = (self.n.getChannelPath(self.meu_canal), self.senhas.get(self.meu_canal, ""))
        elif self.ultimo_canal is None:
            self.ultimo_canal = ("", "")
        self.n.disconnect()
        self._limpar_sessao()
        self.avisar_evento("conexao", "Conexão com o servidor perdida", "conexao_perdida")
        if self.cfg["reconectar"]:
            self.reconectar_em = 5

    def _comando_concluido(self, tipo, dados):
        if tipo == "login" and self.n.conectado():
            self._entrou_no_servidor()
        elif tipo == "salvar":
            self.opcao("Configuração do servidor salva")
        elif tipo == "feito":
            self.opcao(dados)
        elif tipo == "mover":
            self._moveu(dados)
        elif tipo == "retorno":
            wx.CallAfter(dados, "")

    def _entrou_no_servidor(self):
        p, s = self.n.getServerProperties(), self.servidor
        self.avisar_evento("conexao", "Conectado a %s" % p.szServerName)
        if p.szMOTD:
            self.registrar("Mensagem do dia: " + p.szMOTD)
            if self.cfg["mostrar_motd"]:
                wx.CallAfter(self._informar, "Mensagem do dia", p.szMOTD)
        if self.np is None:
            self.status_texto = s["status_msg"] or self.cfg["status_msg"]
        self.status_modo = (self.status_modo & ~GENERO_MASCARA) | GENEROS[self.cfg["genero"]]
        self.enviar_status()
        if self.cfg["ouvir_a_mim"]:
            self.n.doSubscribe(self.n.getMyUserID(), T.Subscription.SUBSCRIBE_VOICE)
        conta = self.n.getMyUserAccount()
        caminho, senha = self.ultimo_canal or (conta.szInitChannel or s["canal"], s["senha_canal"])
        self.ultimo_canal = ("", "")
        cid = self.n.getChannelIDFromPath(caminho) if caminho else 0
        if cid > 0:
            self.senhas[cid] = senha
            self.comando(self.n.doJoinChannelByID(cid, senha or self._senha_de_moderador(cid)), "entrar", cid)
        elif self.cfg["entrar_raiz"]:
            if caminho:
                self.registrar("Não encontrei o canal %s" % caminho)
            raiz = self.n.getRootChannelID()
            self.comando(self.n.doJoinChannelByID(raiz, ""), "entrar", raiz)

    def _erro_comando(self, codigo, original, tipo, dados):
        if tipo == "mover":
            self._moveu(dados, erro_texto(codigo, original))
            return
        if tipo == "retorno":
            dados(erro_texto(codigo, original))
            return
        if tipo == "lista":
            dados([], erro_texto(codigo, original))
            return
        if tipo == "login" and codigo == 2002:
            self.trazer()
            self.problema(erro_texto(codigo))
            s = self.servidor
            usuario = D.pedir_texto(self, "Nome de usuário ou senha incorretos.\nNome de usuário:", "Entrar", s["usuario"])
            senha = usuario is not None and D.pedir_texto(self, "Senha:", "Entrar", senha=True)
            if usuario is None or senha is None:
                self.desconectar()
                return
            s["usuario"], s["senha"] = usuario, senha
            self.cfg["ultimo_servidor"] = dict(s)
            if self.n.tem(F.CLIENT_CONNECTED):
                self.comando(self.n.doLogin(s["apelido"] or self.cfg["apelido"], usuario, senha,
                                            "%s %s" % (NOME, VERSAO)), "login")
            else:
                self._ligar()
            return
        if tipo == "entrar" and codigo == 2001:
            self.senhas.pop(dados, None)
            self.problema(erro_texto(codigo))
            self.entrar(dados, perguntar=True)
            return
        self.problema(erro_texto(codigo, original))
        if tipo == "login":
            self.desconectar()

    def _titulo(self):
        partes = []
        if self.n.conectado():
            if self.meu_canal in self.canais and self.canais[self.meu_canal].nParentID:
                partes.append(self.nome_canal(self.meu_canal))
            partes.append(self.n.getServerProperties().szServerName)
        nome = NOME
        if len(self.grupo.janelas) > 1:
            nome += ", janela %d de %d" % (self.grupo.janelas.index(self) + 1, len(self.grupo.janelas))
        self.SetTitle(" - ".join(partes + [nome]))

    # ---- várias janelas do cliente
    def na_frente(self):
        return self.grupo.atual is self

    def _nome_curto(self):
        if self.servidor and self.n.conectado():
            return self.n.getServerProperties().szServerName or self.servidor["nome"]
        return "Janela %d" % (self.grupo.janelas.index(self) + 1 if self in self.grupo.janelas else 0)

    def trazer(self):
        """Mostra esta janela no lugar da que está na frente e passa o microfone para ela."""
        antes = self.grupo.atual
        if antes is self:
            self.Raise()
            return
        if antes:
            foco = wx.Window.FindFocus()
            if foco and foco.GetTopLevelParent() is antes:
                antes.foco = foco
            if antes.IsMaximized():
                self.Maximize()
            else:
                self.SetRect(antes.GetRect())
        self.grupo.atual = self
        if antes and antes in self.grupo.janelas:
            antes.ptt_apertado = False
            antes._transmitir_voz(False)
            antes._aplicar_voz()
        self._aplicar_voz()
        self._mostrar_nivel()
        self._marcar_menus()
        self.Show()
        self.Raise()
        (self.foco or self.arvore).SetFocus()
        if antes:
            antes.Hide()

    def cmd_nova_janela(self):
        nova = Principal(self.cfg, grupo=self.grupo)
        for j in self.grupo.janelas:
            j._titulo()
        nova.trazer()

    def _trocar_janela(self, sentido):
        js = self.grupo.janelas
        if len(js) == 1:
            self.guias.AdvanceSelection(sentido > 0)     # com uma janela só, troca de guia
        else:
            js[(js.index(self) + sentido) % len(js)].trazer()

    def cmd_proxima_janela(self):
        self._trocar_janela(1)

    def cmd_janela_anterior(self):
        self._trocar_janela(-1)

    def cmd_guia(self, sentido):
        self.guias.AdvanceSelection(int(sentido) > 0)

    def cmd_fechar_janela(self):
        js = self.grupo.janelas
        if len(js) == 1:
            self.problema("Só esta janela está aberta. Para sair do programa, use Alt F4")
            return
        if (self.midia or self.gravando or self._transferindo()) and not D.confirmar(
                self, "Esta janela está transmitindo, gravando ou transferindo arquivos. Fechar mesmo assim?"):
            return
        js[(js.index(self) + 1) % len(js)].trazer()
        wx.CallAfter(self._encerrar)

    # ---- canais e usuários
    def _canal_mudou(self, canal):
        c = foto(canal)
        antigo = self.canais.get(c.nChannelID)
        self.canais[c.nChannelID] = c
        if antigo and antigo.szName != c.szName:
            self._reordenar(("c", c.nChannelID))
        self.por_item(("c", c.nChannelID))
        for u in self.usuarios.values():      # mudou o canal, podem ter mudado os operadores
            if u.nChannelID == c.nChannelID:
                self.atualizar_item(("u", u.nUserID))
        if c.nChannelID == self.meu_canal:
            self._ajustar_ao_canal(self.n.getChannel(c.nChannelID))
            self._titulo()
            if c.uChannelType & T.ChannelType.CHANNEL_SOLO_TRANSMIT:
                cabeca = canal.transmitUsersQueue[0] == self.n.getMyUserID()
                if cabeca != self.cabeca_fila:
                    self.n.tocar("fila_inicio" if cabeca else "fila_fim")
                self.cabeca_fila = cabeca

    def _reordenar(self, chave):
        """Recoloca um usuário na ordem alfabética. Canais com filhos só mudam o texto."""
        item = self.itens.get(chave)
        if item and not self.arvore.ItemHasChildren(item) and self.arvore.GetItemParent(item).IsOk() \
                and self.arvore.GetSelection() != item:
            self.nomes.tirar(self.itens[chave])
            self.arvore.Delete(self.itens.pop(chave))

    def _ajustar_ao_canal(self, canal):
        self.n.canal_agc = canal.audiocfg
        self.n.aplicar_audio()
        self.microfone.Enable(not canal.audiocfg.bEnableAGC)

    @staticmethod
    def chave_volume(u):
        return u.szUsername + "|" + u.szNickname

    def _preparar_usuario(self, u):
        """Inscrições padrão e volume guardado, uma vez para cada usuário que aparece."""
        if u.nUserID in self.anunciados or u.nUserID == self.n.getMyUserID():
            return
        self.anunciados.add(u.nUserID)
        tirar = u.uLocalSubscriptions & 0x1F7 & ~self.cfg["inscricoes"]
        if tirar:
            self.n.doUnsubscribe(u.nUserID, tirar)
        self._aplicar_mudo(u.nUserID)
        self._aplicar_volume(u)

    def _aplicar_volume(self, u):
        """O volume que eu escolhi para a pessoa. Sem escolha, a mídia segue as Preferências."""
        voz, midia, *lados = self.cfg["volumes_usuarios"].get(self.chave_volume(u)) or (50, None)
        self.n.volume_usuario(u.nUserID, voz, self.cfg["volume_midia_inicial"] if midia is None else midia)
        if lados:
            self.n.estereo_usuario(u.nUserID, *lados)

    def _usuario_mudou(self, u):
        antigo = self.usuarios.get(u.nUserID)
        self.usuarios[u.nUserID] = u
        if antigo and self.nome(antigo) != self.nome(u):
            self.registrar("%s agora se chama %s" % (self.nome(antigo), self.nome(u)))
            self._reordenar(("u", u.nUserID))
        if u.nChannelID:
            self.por_item(("u", u.nUserID))
        if antigo and u.nStatusMode & MODO == 2 != antigo.nStatusMode & MODO and u.nUserID != self.n.getMyUserID():
            self.avisar_evento("modo_pergunta", "%s ativou o modo de pergunta" % self.nome(u), "modo_pergunta")

    def _usuario_entrou(self, u):
        self.usuarios[u.nUserID] = u
        self._preparar_usuario(u)
        eu = u.nUserID == self.n.getMyUserID()
        if eu:
            self.meu_canal = u.nChannelID
        self.por_item(("u", u.nUserID))
        if eu:
            canal = self.n.getChannel(u.nChannelID)
            self.cabeca_fila = False
            self._ajustar_ao_canal(canal)
            self._aplicar_voz()
            self.listar_arquivos()
            self._titulo()
            item = self.itens.get(("c", u.nChannelID))
            if item:
                self.arvore.Expand(item)
            nome = self.nome_canal(u.nChannelID)
            self.avisar_evento("conexao", "Entrou no canal %s" % nome)
            if canal.szTopic:
                self.registrar("Tópico: " + canal.szTopic)
        elif self._anunciar(u):
            if u.nChannelID == self.meu_canal:
                self.avisar_evento("entrou_canal", "%s entrou no canal" % self.nome(u), "entrou_canal")
            else:
                self.avisar_evento("entrou_outro", "%s entrou no canal %s" % (
                    self.nome(u), self.nome_canal(u.nChannelID)))
        if self.gravando and self.gravando["separado"]:
            self._gravar_usuario(u.nUserID, True)

    def _usuario_saiu(self, canal, u):
        eu = u.nUserID == self.n.getMyUserID()
        meu = canal == self.meu_canal
        self.tirar_item(("u", u.nUserID))
        u.nChannelID = 0
        self.usuarios[u.nUserID] = u
        self.atualizar_item(("c", canal))
        if eu:
            if self.gravando:
                self._parar_gravacao()
                self.opcao("Gravação encerrada porque você saiu do canal")
            self.meu_canal = 0
            self._transmitir_voz(False)
            self.n.saiu_do_canal()
            if self.comandos_em_curso.get(self.comando_atual, (None,))[0] != "entrar":
                self.parar_midia()       # trocar de canal não derruba a transmissão
            self.arquivos = []
            self._mostrar_arquivos()
            self._titulo()
            if self.comandos_em_curso.get(self.comando_atual, (None,))[0] != "entrar":
                self.avisar_evento("conexao", "Saiu do canal %s" % self.nome_canal(canal))
        elif self._anunciar(u):
            if meu:
                self.avisar_evento("saiu_canal", "%s saiu do canal" % self.nome(u), "saiu_canal")
            else:
                self.avisar_evento("saiu_outro", "%s saiu do canal %s" % (self.nome(u), self.nome_canal(canal)))

    # ---- mensagens
    def _mensagem(self, m):
        chave = (m.nMsgType, m.nFromUserID, m.nToUserID, m.nChannelID)
        texto = self.partes.pop(chave, "") + m.szMessage
        if m.bMore and len(texto) < 100_000:
            self.partes[chave] = texto
            return
        tipos, eu = T.TextMsgType, self.n.getMyUserID()
        meu = m.nFromUserID == eu
        autor = self.usuarios.get(m.nFromUserID)
        de = self.nome(autor) if autor else m.szFromUsername or "Servidor"
        if m.nMsgType == tipos.MSGTYPE_CHANNEL:
            canal = self.nome_canal(m.nChannelID)
            self.registrar("%s: %s" % (de, texto) if m.nChannelID == self.meu_canal
                           else "%s, no canal %s: %s" % (de, canal, texto))
            self._historico("canal", canal, de, texto)
            if meu:
                self.n.tocar("msg_canal_enviada")
                self.fala.evento("msg_enviada", "Mensagem enviada")
            else:
                self.ultimas.appendleft(("%s, no canal: %s" % (de, texto), 0))
                self.n.tocar("msg_canal")
                self.fala.evento("msg_canal", "%s: %s" % (de, texto))
        elif m.nMsgType == tipos.MSGTYPE_USER:
            # O SDK não informa o destinatário, então com a interceptação ligada
            # não dá para saber se a mensagem era para mim.
            espiando = autor and autor.uLocalSubscriptions & T.Subscription.SUBSCRIBE_INTERCEPT_USER_MSG
            if espiando and not meu:
                self.registrar("Mensagem privada ou interceptada de %s: %s" % (de, texto))
                return
            pessoa = (autor.szNickname, autor.szUsername) if autor else (de, m.szFromUsername)
            if not meu:
                self.ultimas.appendleft(("%s, no privado: %s" % (de, texto), m.nFromUserID))
                if self.np is not None:
                    self.np_perdidas.append((pessoa, de, datetime.now(), texto))
            self.n.tocar("msg_privada")
            self.fala.evento("msg_privada", "Mensagem privada de %s: %s" % (de, texto))
            if autor and not meu:
                self._responder_sozinho(autor)
            if autor and (self.cfg["abrir_privada"] and self.recebe("msg_privada") or m.nFromUserID in self.privadas):
                self.janela_privada(autor, focar=False)
            self._guardar_privada(m.nFromUserID, de, texto, False)
        elif m.nMsgType == tipos.MSGTYPE_BROADCAST:
            self._historico("global", "", de, texto)
            if not meu:
                self.ultimas.appendleft(("%s, para todos: %s" % (de, texto), 0))
            self.avisar_evento("msg_global", "Mensagem global de %s: %s" % (de, texto), "msg_global")

    def _guardar_privada(self, uid, nome, texto, minha):
        """As mensagens com a pessoa ficam só na memória, enquanto ela e eu estivermos conectados."""
        agora = datetime.now()
        self.conversas.setdefault(uid, []).append((agora, texto, minha))
        if uid in self.privadas:
            self.privadas[uid].juntar(self._linha_privada(agora, texto, minha, nome))

    def _linha_privada(self, quando, texto, minha, nome):
        linha = "%s: %s" % ("Você" if minha else nome, texto)
        return linha + quando.strftime(", %H:%M") if self.cfg["mostrar_hora"] else linha

    def _conversa(self, u):
        return [self._linha_privada(q, t, m, self.nome(u)) for q, t, m in self.conversas.get(u.nUserID, [])]

    def _esquecer_conversa(self, uid, aviso):
        self.conversas.pop(uid, None)
        ficam = [i for i in self.ultimas if i[1] != uid]
        self.ultimas.clear()
        self.ultimas.extend(ficam)
        janela = self.privadas.pop(uid, None)
        if janela:
            janela.acabou(aviso)

    def _janela_fechou(self, janela):
        if self.privadas.get(janela.uid) is janela:
            del self.privadas[janela.uid]

    def _historico(self, tipo, canal, de, texto):
        if self.cfg["salvar_historico"] and self.servidor:
            try:
                historico.gravar(self.servidor, tipo, canal, de, texto)
            except OSError as erro:
                self.cfg["salvar_historico"] = False
                self.registrar("Não consegui guardar o histórico, então desliguei essa opção: %s" % erro)

    def enviar_texto(self, texto, tipo, uid=0, canal=0):
        return all(self.comando(self.n.doTextMessage(parte), "mensagem")
                   for parte in partes_de_texto(texto, tipo, uid, canal))

    def enviar_canal(self):
        texto = self.campo.Value.strip()
        if texto and self.exigir_canal() and self.enviar_texto(
                texto, T.TextMsgType.MSGTYPE_CHANNEL, canal=self.meu_canal):
            self.campo.Clear()

    def enviar_privada(self, uid, texto):
        if not self.exigir_conexao():
            return False
        if uid not in self.usuarios:
            self.problema("Este usuário não está mais conectado")
            return False
        if not self.enviar_texto(texto, T.TextMsgType.MSGTYPE_USER, uid=uid):
            return False
        u = self.usuarios[uid]
        self._viu_privadas((u.szNickname, u.szUsername))
        self._guardar_privada(uid, self.nome(u), texto, True)
        self.n.tocar("msg_privada_enviada")
        self.fala.evento("msg_enviada", "Mensagem enviada")
        return True

    def janela_privada(self, u, focar=True):
        j = self.privadas.get(u.nUserID)
        if not j:
            j = self.privadas[u.nUserID] = D.JanelaPrivada(
                self, u.nUserID, self.nome(u), self.enviar_privada, self._janela_fechou,
                self._conversa(u))
            j.Show() if focar else j.ShowWithoutActivating()
        if focar:
            self._viu_privadas((u.szNickname, u.szUsername))
            j.Raise()
            j.campo.SetFocus()
        return j

    def _viu_privadas(self, pessoa):
        """Quem já teve a conversa aberta não entra no resumo do não perturbe."""
        self.np_perdidas = [p for p in self.np_perdidas if p[0] != pessoa]

    def cmd_reler(self, numero):
        """Fala uma das últimas mensagens. O mesmo atalho duas vezes seguidas copia."""
        n = int(numero)
        if n > len(self.ultimas):
            self.fala.dizer("Nenhuma mensagem recebida ainda" if not self.ultimas else
                            "Só há 1 mensagem" if len(self.ultimas) == 1 else
                            "Só há %d mensagens" % len(self.ultimas), True)
            return
        (texto, _), (antes, quando) = self.ultimas[n - 1], self.relida
        if antes == texto and time.monotonic() - quando < 1 and D.copiar(texto):
            self.relida = ("", 0.0)
            self.fala.dizer("Copiado", True)
            return
        self.relida = (texto, time.monotonic())
        self.fala.dizer(texto, True)

    def ao_teclar_chat(self, e):
        linha = D.inteiro(self.chat)
        if e.GetKeyCode() == ord("C") and e.ControlDown():
            if D.copiar(linha):
                self.fala.dizer("Copiado")
        elif e.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            link = re.search(r"https?://[^\s,]+", linha)
            if link:
                webbrowser.open(link.group())
            elif linha:
                self._informar("Mensagem", linha)
        else:
            e.Skip()

    def _informar(self, titulo, texto):
        with D.DialogoTexto(self, titulo, texto) as d:
            d.ShowModal()

    # ---- arquivos
    def listar_arquivos(self):
        self.arquivos = [foto(a) for a in self.n.getChannelFiles(self.meu_canal)] if self.meu_canal else []
        self._mostrar_arquivos()

    def _mostrar_arquivos(self):
        self.arquivos.sort(key=lambda a: a.szFileName.casefold())
        lista = self.lista_arquivos
        antes = lista.GetFirstSelected()
        lista.DeleteAllItems()
        for n, a in enumerate(self.arquivos):
            lista.InsertItem(n, a.szFileName)
            for coluna, valor in enumerate((tamanho_legivel(a.nFileSize), a.szUsername, a.szUploadTime), 1):
                lista.SetItem(n, coluna, valor)
        if self.arquivos:
            n = max(0, min(antes, len(self.arquivos) - 1))
            lista.Select(n)
            lista.Focus(n)

    def _arquivo_mudou(self, arquivo, novo):
        if arquivo.nChannelID != self.meu_canal:
            return
        self.listar_arquivos()
        if self.comandos_em_curso.get(self.comando_atual, (None,))[0] not in ("login", "entrar"):
            self.avisar_evento("arquivos", "Arquivo %s %s" % (
                arquivo.szFileName, "adicionado por " + arquivo.szUsername if novo else "removido"), "arquivos")

    def _transferencia(self, t):
        nome, S = t.szRemoteFileName, T.FileTransferStatus
        d = self.transferencias.get(t.nTransferID)
        if not d and t.nStatus == S.FILETRANSFER_ACTIVE:
            d = self.transferencias[t.nTransferID] = {
                "nome": nome, "baixar": bool(t.bInbound), "caminho": t.szLocalFilePath, "inicio": time.monotonic(),
                "total": 0, "feito": 0, "andando": True, "fim": ""}
            self.transf_escondida = False
        if d:
            d["total"], d["feito"] = t.nFileSize, t.nTransferred
            if t.nStatus in (S.FILETRANSFER_FINISHED, S.FILETRANSFER_ERROR):
                d["andando"], d["fim"] = False, "concluído" if t.nStatus == S.FILETRANSFER_FINISHED else "falhou"
        if t.nStatus == S.FILETRANSFER_ACTIVE:
            self.SetStatusText("%s %s" % ("Baixando" if t.bInbound else "Enviando", nome))
        elif t.nStatus == S.FILETRANSFER_FINISHED:
            self.avisar_evento("transferencia", "%s: %s" % (
                nome, "baixado" if t.bInbound else "enviado"), "transferencia")
        elif t.nStatus == S.FILETRANSFER_ERROR:
            self.problema("A transferência de %s falhou" % nome)
            if d and d["baixar"] and d["feito"]:
                self._apagar_pedaco(d["caminho"])
        self._mostrar_transferencias()

    def _transferindo(self):
        return any(d["andando"] for d in self.transferencias.values())

    def _mostrar_transferencias(self, pedida=False):
        """A janela só aparece se demorar mais de um segundo, e some quando tudo acaba."""
        ts = self.transferencias
        if not self._transferindo():
            ts.clear()
            if self.janela_transf:
                self.janela_transf.Close()
            return
        if not self.janela_transf:
            if not pedida and (self.transf_escondida or time.monotonic() - max(d["inicio"] for d in ts.values()) < 1):
                return
            self.transf_escondida = False
            self.janela_transf = D.JanelaTransferencias(self, self._texto_transferencia, self.parar_transferencia,
                                                        self._transf_fechou, self._encher_transferencias)
            self._encher_transferencias()
            if pedida or self.na_frente():
                self.janela_transf.Show()
            else:
                self.janela_transf.ShowWithoutActivating()
        self._encher_transferencias()

    def _encher_transferencias(self):
        ts, info = self.transferencias, T.FileTransfer()
        for n, d in ts.items():              # o SDK só avisa o começo e o fim
            if d["andando"] and T._GetFileTransferInfo(self.n._tt, n, T.byref(info)):
                d["feito"] = info.nTransferred
        total = sum(d["total"] for d in ts.values())
        self.janela_transf.mostrar(list(ts), 100 * sum(d["feito"] for d in ts.values()) // total if total else 0)

    def _transf_fechou(self):
        self.janela_transf, self.transf_escondida = None, True

    def _texto_transferencia(self, numero):
        d = self.transferencias.get(numero)
        if not d:
            return ""
        if not d["andando"]:
            return "%s: %s" % (d["nome"], d["fim"])
        texto = "%s %s: %d por cento, %s de %s" % (
            "Baixando" if d["baixar"] else "Enviando", d["nome"], 100 * d["feito"] // d["total"] if d["total"] else 0,
            tamanho_legivel(d["feito"]), tamanho_legivel(d["total"]))
        por_segundo = d["feito"] / max(0.5, time.monotonic() - d["inicio"])
        if por_segundo >= 1 and d["total"] > d["feito"]:
            texto += ", faltam " + tempo((d["total"] - d["feito"]) / por_segundo)
        return texto

    def parar_transferencia(self, numero=None):
        """Para uma, ou todas. O pedaço baixado é apagado; o que já tinha acabado fica."""
        parados = []
        for n, d in self.transferencias.items():
            if d["andando"] and numero in (None, n):
                T._CancelFileTransfer(self.n._tt, n)
                d["andando"], d["fim"], d["total"] = False, "parado", d["feito"]
                parados.append(d["nome"])
                if d["baixar"]:
                    self._apagar_pedaco(d["caminho"])
        if parados:
            self.opcao("%s: transferência parada" % parados[0] if len(parados) == 1 else
                       "%d transferências paradas" % len(parados))
        self._mostrar_transferencias()

    def _apagar_pedaco(self, caminho, vezes=10):
        # o SDK leva um instante para soltar o arquivo
        try:
            os.remove(caminho)
        except FileNotFoundError:
            pass
        except OSError as erro:
            if vezes:
                wx.CallLater(300, self._apagar_pedaco, caminho, vezes - 1)
            else:
                logging.warning("Não apaguei o pedaço baixado: %s", erro)

    def cmd_transferencias(self):
        if not self._transferindo():
            self.problema("Nenhum arquivo está sendo transferido")
            return
        self._mostrar_transferencias(True)
        self.janela_transf.Raise()
        self.janela_transf.lista.SetFocus()

    def arquivo_sel(self):
        if not self.exigir_canal():
            return None
        n = self.lista_arquivos.GetFirstSelected()
        if 0 <= n < len(self.arquivos):
            return self.arquivos[n]
        self.problema("Selecione um arquivo na guia Arquivos")
        return None

    # ---- mídia
    def escolher_midia(self):
        with wx.FileDialog(self, "Transmitir arquivo de mídia", style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
                           wildcard="Mídia|*.mp3;*.wav;*.wma;*.ogg;*.opus;*.flac;*.m4a;*.aac;*.mp4;*.avi;*.wmv|"
                                    "Todos os arquivos|*.*") as d:
            if d.ShowModal() != wx.ID_OK:
                return False
            self.midia_arquivo.Value = self.cfg["midia_arquivo"] = d.GetPath()
            return True

    def tocar_midia(self):
        caminho = self.midia_arquivo.Value.strip().strip('"')
        if not caminho:
            self.problema("Escolha um arquivo primeiro")
            return
        self.cfg["midia_arquivo"] = caminho
        self.iniciar_midia("arquivo", caminho, os.path.basename(caminho))

    def pode_transmitir(self):
        if not self.exigir_canal():
            return False
        if not self.n.pode(R.USERRIGHT_TRANSMIT_MEDIAFILE_AUDIO):
            self.problema("Você não tem permissão para transmitir mídia neste servidor")
            return False
        return True

    def iniciar_midia(self, tipo, endereco, titulo):
        if not self.pode_transmitir():
            return False
        self.parar_midia(avisar=False)
        if not self.n.transmitir(endereco, 50 if tipo == "pc" else self.midia_volume.Value):   # ali o AoVivo dá o volume
            logging.error("O SDK recusou transmitir %s (%s)", endereco, tipo)
            self.problema("Não consegui transmitir %s" % titulo)
            return False
        self.midia = {"tipo": tipo, "titulo": titulo, "endereco": endereco,
                      "pausado": False, "duracao": 0, "posicao": 0}
        self._volume_proprio()
        self.status_modo = self.status_modo & ~MIDIA_PAUSADA | TX_MIDIA
        self.enviar_status()
        self._mostrar_midia()
        return True

    def reproduzir_ou_pausar(self):
        self.cmd_pausar() if self.midia else self.tocar_midia()

    def parar_midia(self, avisar=True):
        no_microfone = self._pc_no_microfone()
        if self.midia and not no_microfone:
            self.n.stopStreamingMediaFileToChannel()
        if self.ao_vivo:
            self.ao_vivo.fechar()
            self.ao_vivo = None
        if self.mic_tx is not None:
            self.mic_tx = None
            if not no_microfone:
                self._aplicar_voz()
        if not self.midia:
            return
        self.midia = None
        if no_microfone:
            self._aplicar_voz()
        self.status_modo &= ~(TX_MIDIA | MIDIA_PAUSADA)
        self.enviar_status()
        self._mostrar_midia()
        if avisar:
            self.opcao("Transmissão encerrada")

    def _midia_mudou(self, info):
        M = T.MediaFileStatus
        if not self.midia or self._pc_no_microfone():      # aí é só o resto da mídia que acabou de parar
            return
        ao_vivo = self.midia["tipo"] == "pc"
        if not ao_vivo and info.nStatus in (M.MFS_STARTED, M.MFS_PLAYING, M.MFS_PAUSED):
            self.midia["duracao"], self.midia["posicao"] = info.uDurationMSec, info.uElapsedMSec
        if info.nStatus == M.MFS_STARTED:
            if not self.midia.get("anunciada"):      # avançar e voltar também gera este evento
                self.midia["anunciada"] = True
                self.opcao("Transmitindo %s" % self.midia["titulo"])
        elif info.nStatus == M.MFS_ERROR:
            logging.error("Erro do SDK durante a transmissão de %s", self.midia["endereco"])
            self.parar_midia(avisar=False)
            self.problema("Erro ao transmitir a mídia")
        elif info.nStatus == M.MFS_FINISHED:
            if ao_vivo:      # não deveria acabar; recomeça com a mesma fonte
                self.n.transmitir(self.midia["endereco"], 50)
                return
            repetir, atual = self.cfg["midia_repetir"], dict(self.midia)
            self.parar_midia(avisar=not repetir)
            if repetir:
                self.iniciar_midia(atual["tipo"], atual["endereco"], atual["titulo"])
        self._mostrar_midia()

    # ---- lista da transmissão
    def _mostrar_transmissao(self):
        """A lista só existe na tela enquanto há uma transmissão."""
        linhas = []
        if self.midia:
            linhas = ["titulo", "volume", "volume_eu", "microfone"]
            if self.midia["tipo"] == "pc":
                linhas.insert(1, "enviar")
                if not self.midia.get("programa"):
                    linhas.append("sem_leitor")
                else:
                    linhas += ["programa", "trocar", "atualizar"]
            else:
                linhas.insert(1, "tempo")
                linhas.append("pausar")
            linhas.append("parar")
        self._mostrar_lista(self.transmissao, linhas)

    def _mostrar_lista(self, lista, linhas):
        if linhas and linhas != lista.linhas:
            lista.montar(linhas)
        aparece = bool(linhas)
        if aparece == lista.IsShown():
            return
        if not aparece:
            if lista.HasFocus():
                self.arvore.SetFocus()
            lista.montar([])
        lista.GetPrevSibling().Show(aparece)
        lista.Show(aparece)
        self.arvore.GetParent().Layout()
        self.arvore.GetParent().Refresh()

    # ---- modificador de voz
    def cmd_modificador(self):
        if not self.vozes:
            try:
                self.vozes = vozes()
            except ErroVoz as erro:
                self.problema("Não consegui abrir o modificador de voz: %s" % erro)
                return
        self._mostrar_voz(True)
        self.lista_voz.SetFocus()

    def _mostrar_voz(self, abrir=False):
        self._mostrar_lista(self.lista_voz, ["voz", "ouvir", "fechar"] if abrir or self.lista_voz.IsShown() else [])
        self.lista_voz.atualizar(tudo=True)

    def voz_texto(self, linha):
        if linha == "voz":
            return "Voz: %s, %d de %d. Seta esquerda ou direita troca" % (
                self.vozes[self.voz], self.voz + 1, len(self.vozes))
        if linha == "ouvir":
            return "Ouvir a mim mesmo: %s. Enter muda" % ("ligado" if self.cfg["ouvir_a_mim"] else "desligado")
        return "Fechar e voltar à voz normal. Enter"

    def voz_ajustar(self, linha, sentido, com_control):
        if linha == "voz":
            self.voz = (self.voz + sentido) % len(self.vozes)
            pedida = self.voz
            self._aplicar_voz()
            if self.voz == pedida:               # senão já saiu o aviso de que não deu
                self._responder_lista(self.vozes[self.voz], self.lista_voz)
        elif linha == "ouvir" and self.cfg["ouvir_a_mim"] != (sentido > 0):
            self.voz_acionar(linha)

    def voz_acionar(self, linha):
        if linha == "voz":
            self.fala.dizer(self.vozes[self.voz], True)
        elif linha == "ouvir":
            self.executar("ouvir_me")
            self.lista_voz.atualizar(tudo=True)
        elif linha == "fechar":
            self.voz = 0
            self._mostrar_lista(self.lista_voz, [])
            self._aplicar_voz()
            self.opcao("Modificador fechado, voz normal")

    # ---- Javes Live
    def cmd_live(self):
        if not self.live:
            self._pedir_live()
        if self.live:
            self.lista_live.SetFocus()

    def _pedir_live(self):
        antiga = self.cfg["live_ultima"]
        while True:
            texto = D.pedir_texto(self, "Link ou código da live do YouTube:", "Javes Live", antiga)
            if texto is None:
                return
            video = live.achar_id(texto)
            if video:
                break
            D.avisar(self, "Não achei o código da live nesse texto. Cole o link da live, ou o código de 11 letras.")
            antiga = texto
        self._fechar_live()
        self.cfg["live_ultima"] = video
        try:
            nova = live.Sessao(video, self.cfg, self.tocador_live, lambda texto, falhou: (self.problema if falhou else self.opcao)(texto),
                               lambda: self._fechar_live())
        except OSError as erro:
            self.problema("Não consegui abrir o Javes Live: %s" % erro)
            return
        self.live = nova
        self._mostrar_lista(self.lista_live, ["estado", "ultimo", "pausar", "pular", "limpar", "voz", "volume", "velocidade",
                                              "filtros", "comentarios", "trocar", "desconectar"])
        self.fala.dizer("Conectando")

    def _fechar_live(self):
        if self.live:
            self.live.fechar()
            self.live = None
            self._mostrar_lista(self.lista_live, [])

    def _com_live(self):
        if not self.live:
            self.problema("O Javes Live está desconectado")
        return self.live

    def cmd_live_pausar(self):
        s = self._com_live()
        if s:
            s.pausar(not s.pausada)
            self._responder_lista("Leitura em pausa" if s.pausada else "Lendo", self.lista_live)

    def cmd_live_pular(self):
        s = self._com_live()
        if s:
            self._responder_lista("Pulado" if s.pular() else "Nada sendo lido", self.lista_live)

    def cmd_live_limpar(self):
        s = self._com_live()
        if s:
            n = s.limpar()
            self._responder_lista("%d comentário%s fora da fila" % (n, "" if n == 1 else "s") if n else
                                  "A fila já estava vazia", self.lista_live)

    def cmd_live_estado(self):
        s = self._com_live()
        if s:
            self.fala.dizer("Javes Live " + s.descricao(), True)

    def cmd_live_desconectar(self):
        if self._com_live():
            self._fechar_live()
            self.opcao("Javes Live desconectado")

    def live_texto(self, linha):
        s, c = self.live, self.cfg
        if linha == "estado":
            return "Estado: " + s.descricao()
        if linha == "ultimo":
            return "Último lido: " + ("%s: %s" % (s.ultimo.autor, s.ultimo.texto) if s.ultimo else "nenhum ainda")
        if linha == "voz":
            return "Voz: %s. Seta esquerda ou direita troca" % dict(live.VOZES).get(c["live_voz"], "")
        if linha == "volume":
            return "Volume: %d por cento. Seta esquerda diminui, seta direita aumenta" % c["live_volume"]
        if linha == "velocidade":
            return "Velocidade: %s. Seta esquerda diminui, seta direita aumenta" % self._velocidade_live()
        return {"pausar": "Retomar a leitura. Enter" if s.pausada else "Pausar a leitura. Enter",
                "pular": "Pular o comentário. Enter", "limpar": "Limpar a fila. Enter",
                "filtros": "Filtros de pessoas e palavras. Enter",
                "comentarios": "Ver os comentários desta live. Enter",
                "trocar": "Trocar de live. Enter", "desconectar": "Desconectar. Enter"}[linha]

    def _velocidade_live(self):
        v = self.cfg["live_velocidade"]
        return "normal" if not v else "%d por cento mais %s" % (abs(v), "rápida" if v > 0 else "lenta")

    def live_ajustar(self, linha, sentido, com_control):
        s, c = self.live, self.cfg
        if not s:
            return
        if linha in ("volume", "volume_eu"):
            c["live_volume"] = max(0, min(100, c["live_volume"] + 5 * sentido))
            s.mudou_volume()
            self._responder_lista("%d por cento" % c["live_volume"], self.lista_live)
        elif linha == "voz":
            ids = [i for i, _ in live.VOZES]
            c["live_voz"] = ids[((ids.index(c["live_voz"]) if c["live_voz"] in ids else 0) + sentido) % len(ids)]
            self._responder_lista(dict(live.VOZES)[c["live_voz"]], self.lista_live)
        elif linha == "velocidade":
            c["live_velocidade"] = max(-50, min(100, c["live_velocidade"] + 10 * sentido))
            self._responder_lista(self._velocidade_live(), self.lista_live)

    def live_acionar(self, linha):
        s = self.live
        if not s or not linha:
            return
        if linha in ("pausar", "pular", "limpar", "desconectar"):
            self.executar("live_" + linha)
        elif linha == "trocar":
            self._pedir_live()
            if self.live:
                self.lista_live.SetFocus()
        elif linha == "comentarios":
            if s.recebidos:
                self._informar("Comentários da live, do mais novo para o mais antigo", "\n".join(reversed(s.recebidos)))
            else:
                self.problema("Nenhum comentário chegou ainda")
        elif linha == "filtros":
            with D.DialogoFiltrosLive(self, self.cfg["live_autores"], self.cfg["live_expressoes"]) as d:
                if d.ShowModal() == wx.ID_OK:
                    self.cfg["live_autores"], self.cfg["live_expressoes"] = d.resultado()
                    self.cfg.salvar()
        else:
            self.lista_live.atualizar(tudo=True)
            self.fala.dizer(self.live_texto(linha).split(". Seta")[0], True)

    def _texto_microfone(self):
        return {True: "aberto", False: "fechado"}.get(
            self.mic_tx, "aberto por voz" if self.cfg["ativacao_voz"] else "pela tecla de falar")

    def transmissao_texto(self, linha):
        m = self.midia
        if linha == "titulo":
            return "Transmitindo: %s" % m["titulo"]
        if linha == "enviar":
            return "Enviar por: %s. Seta esquerda ou direita troca" % (
                "microfone, junto com a voz" if self._pc_no_microfone() else "mídia")
        if linha == "tempo":
            return ("Tempo: %s de %s. Seta esquerda ou direita volta ou avança 10 segundos, com Control 1 minuto"
                    % (tempo(m["posicao"] // 1000), tempo(m["duracao"] // 1000)))
        if linha == "volume":
            return ("Volume na sala: %d por cento, e 50 é o som original. Seta esquerda diminui, seta direita aumenta"
                    % self.midia_volume.Value)
        if linha == "volume_eu":
            if m["tipo"] == "pc":
                return "Volume para mim: use o controle de volume do programa que está tocando"
            return ("Volume para mim: %d por cento. Seta esquerda diminui, seta direita aumenta"
                    % self.midia_volume_eu.Value)
        if linha == "microfone":
            return "Microfone: %s. Seta esquerda fecha, seta direita abre" % self._texto_microfone()
        if linha == "sem_leitor":
            return "Retirar o leitor de telas da transmissão: %s. Seta esquerda ou direita muda" % (
                "ligado" if self.cfg["pc_sem_leitor"] else "desligado")
        if linha == "programa":
            nome = self.programas[self.programa_escolhido][1] if self.programas else "nenhum programa aberto"
            return "Escolher outro programa: %s. Seta esquerda ou direita escolhe" % nome
        return {"trocar": "Trocar para o programa escolhido. Enter",
                "atualizar": "Atualizar a lista de programas. Enter",
                "pausar": "Continuar. Enter" if m["pausado"] else "Pausar. Enter",
                "parar": "Parar a transmissão. Enter"}[linha]

    def _responder_lista(self, texto, lista=None):
        """Atualiza a linha e fala só o valor novo, no lugar da linha inteira."""
        (lista or self.transmissao).atualizar(tudo=True)
        wx.CallLater(60, self.fala.dizer, texto, True)

    def transmissao_ajustar(self, linha, sentido, com_control):
        m = self.midia
        if not m or not linha:
            return
        if linha == "tempo" and m["duracao"]:
            passo = (60000 if com_control else 10000) * sentido
            m["posicao"] = max(0, min(m["duracao"] - 1000, m["posicao"] + passo))
            self._ir_para(m["posicao"])
            self._mostrar_midia()
            self._responder_lista(tempo(m["posicao"] // 1000))
        elif linha == "enviar":
            self.enviar_pc_por(not self._pc_no_microfone())
        elif linha == "volume":
            self.midia_volume.Value = max(0, min(100, self.midia_volume.Value + 5 * sentido))
            self.mudar_volume_midia()
            self._responder_lista("%d por cento na sala" % self.midia_volume.Value)
        elif linha == "volume_eu" and m["tipo"] == "pc":
            self.fala.dizer("Use o controle de volume do programa que está tocando", True)
        elif linha == "volume_eu":
            self.midia_volume_eu.Value = max(0, min(100, self.midia_volume_eu.Value + 5 * sentido))
            self.mudar_volume_eu()
            self._responder_lista("%d por cento para mim" % self.midia_volume_eu.Value)
        elif linha == "microfone":
            self.abrir_microfone(sentido > 0)
        elif linha == "sem_leitor":
            self.tirar_leitor(not self.cfg["pc_sem_leitor"])
        elif linha == "programa" and self.programas:
            self.programa_escolhido = (self.programa_escolhido + sentido) % len(self.programas)
            self._responder_lista(self.programas[self.programa_escolhido][1])

    def transmissao_acionar(self, linha):
        if not linha or not self.midia:
            return
        if linha == "parar":
            self.parar_midia()
        elif linha == "pausar":
            self.cmd_pausar()
            self.transmissao.atualizar(tudo=True)
        elif linha == "microfone":
            self.abrir_microfone(self.mic_tx is not True)
        elif linha == "enviar":
            self.enviar_pc_por(not self._pc_no_microfone())
        elif linha == "sem_leitor":
            self.tirar_leitor(not self.cfg["pc_sem_leitor"])
        elif linha == "atualizar":
            self.listar_programas()
            self._responder_lista("%d programas" % len(self.programas))
        elif linha in ("programa", "trocar"):
            if self.programas:
                self.transmitir_programa(*self.programas[self.programa_escolhido])
            else:
                self.problema("Nenhum programa aberto. Atualize a lista")
        else:
            self.fala.dizer(self.transmissao_texto(linha).split(". Seta")[0], True)

    def abrir_microfone(self, abrir):
        self.mic_tx = abrir
        self._aplicar_voz()
        self._responder_lista("Microfone aberto" if abrir else "Microfone fechado")

    def listar_programas(self, pid=0):
        antes = pid or (self.programas[self.programa_escolhido][0] if self.programas else 0)
        self.programas = captura.programas_abertos()
        self.programa_escolhido = next((n for n, (p, _) in enumerate(self.programas) if p == antes), 0)

    # ---- áudio do computador
    def _em_fundo(self, funcao, ao_terminar):
        """Roda algo demorado sem travar a janela e devolve (resultado, erro)."""
        def rodar():
            try:
                resultado, erro = funcao(), ""
            except (captura.ErroCaptura, forum.ErroForum) as e:
                resultado, erro = None, str(e)
            except Exception as e:           # sem isto a pessoa ficaria esperando para sempre
                logging.exception("Falha em segundo plano")
                resultado, erro = None, "Erro inesperado: %s" % e
            wx.CallAfter(ao_terminar, resultado, erro)
        threading.Thread(target=rodar, daemon=True).start()

    def _transmitir_fonte(self, criar, titulo, microfone=None, pid=0):
        if self.preparando or not self.pode_transmitir():
            return
        self.preparando = True
        self.fala.dizer("Preparando")

        def pronta(fonte, erro):
            self.preparando = False
            if erro:
                self.problema("Não consegui capturar o som: " + erro)
                return
            if self.ao_vivo and self.midia and pid and self.midia.get("programa"):
                self.ao_vivo.trocar(fonte)          # troca o programa sem parar a transmissão
                self.midia.update(titulo=titulo, programa=pid)
                if microfone is not None:
                    self.mic_tx = microfone
                    self._aplicar_voz()
                self.transmissao.atualizar(tudo=True)
                self.opcao("Transmitindo " + titulo)
                return
            if not self._comecar_pc(fonte, titulo, self.cfg["pc_por_microfone"], pid, microfone):
                fonte.fechar()
                return
            if pid:
                self.listar_programas(pid)
            self._mostrar_midia()
        self._em_fundo(criar, pronta)

    def _comecar_pc(self, fonte, titulo, no_microfone, pid, microfone):
        """Começa a mandar a fonte pela mídia ou junto com a voz. Se não der, a fonte continua viva."""
        if no_microfone and not self.n.pode(R.USERRIGHT_TRANSMIT_VOICE):
            no_microfone = False
        if not no_microfone:
            vivo = captura.AoVivo(fonte, ganho_da_sala(self.midia_volume.Value))
            if not self.iniciar_midia("pc", vivo.endereco, titulo):
                vivo.soltar()
                return False
        else:
            if not self.pode_transmitir():
                return False
            self.parar_midia(avisar=False)
            vivo = captura.ParaMicrofone(fonte, self.n.por_pc)
            self.midia = {"tipo": "pc", "titulo": titulo, "endereco": "", "no_microfone": True,
                          "pausado": False, "duracao": 0, "posicao": 0}
        self.ao_vivo, self.midia["programa"], self.mic_tx = vivo, pid, microfone
        self._aplicar_voz()
        if no_microfone:
            self.opcao("Transmitindo %s pelo microfone" % titulo)
            if self.n.modificador and self.n.modificador.sem_microfone():
                self.problema("Nenhum microfone abriu. Só o som do computador está indo")
        return True

    def enviar_pc_por(self, no_microfone):
        """Troca o caminho sem parar de capturar."""
        if not self.midia or not self.ao_vivo or self.preparando:
            return
        if no_microfone and not self.n.pode(R.USERRIGHT_TRANSMIT_VOICE):
            self.problema("Você não tem permissão para falar neste servidor")
            return
        titulo, pid, microfone = self.midia["titulo"], self.midia.get("programa"), self.mic_tx
        fonte, self.ao_vivo = self.ao_vivo.soltar(), None
        self.parar_midia(avisar=False)
        if not self._comecar_pc(fonte, titulo, no_microfone, pid, microfone):
            fonte.fechar()
            return
        self.cfg["pc_por_microfone"] = no_microfone
        self._mostrar_midia()
        self._responder_lista("Pelo microfone" if no_microfone else "Pela mídia")

    def _fonte_tudo(self):
        return captura.FonteSemLeitor if self.cfg["pc_sem_leitor"] else captura.FonteTudo

    def _titulo_tudo(self):
        return "todos os programas, menos este" + (" e o leitor de telas" if self.cfg["pc_sem_leitor"] else "")

    def cmd_pc_tudo(self, microfone):
        self._transmitir_fonte(self._fonte_tudo(), self._titulo_tudo(), microfone == "1")

    def tirar_leitor(self, tirar):
        """Troca a captura sem parar a transmissão. Se a nova não abrir, a antiga continua."""
        if self.preparando or not self.ao_vivo:
            return
        antes, self.cfg["pc_sem_leitor"], self.preparando = self.cfg["pc_sem_leitor"], tirar, True

        def pronta(fonte, erro):
            self.preparando = False
            if erro or not self.ao_vivo or self.midia.get("programa"):
                if fonte:
                    fonte.fechar()
                if erro:
                    self.cfg["pc_sem_leitor"] = antes
                    self.problema("Não consegui mudar: " + erro)
                    self.transmissao.atualizar(tudo=True)
                return
            self.ao_vivo.trocar(fonte)
            self.midia["titulo"] = self._titulo_tudo()
            self._mostrar_midia()
            self._responder_lista("Leitor de telas fora da transmissão" if tirar else "Leitor de telas na transmissão")
        self._em_fundo(self._fonte_tudo(), pronta)

    def cmd_pc_programa(self):
        if not self.pode_transmitir():
            return
        with D.DialogoPrograma(self) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            (pid, nome), microfone = d.escolhido(), d.microfone.Value
        self.transmitir_programa(pid, nome, microfone)

    def transmitir_programa(self, pid, nome, microfone=None):
        self._transmitir_fonte(lambda: captura.FontePrograma(pid), nome, microfone, pid)

    def _ir_para(self, posicao):
        self.n.atualizar_transmissao(self.midia_volume.Value, self.midia["pausado"], posicao)

    def cmd_parar_transmissao(self):
        if self.midia:
            self.parar_midia()
        else:
            self.problema("Nada está sendo transmitido")

    def cmd_ir_transmissao(self):
        if self.midia:
            self.transmissao.SetFocus()
        else:
            self.problema("Nada está sendo transmitido")

    def _mostrar_midia(self):
        self.botao_midia.SetLabel("Re&produzir" if not self.midia else
                                  "Co&ntinuar" if self.midia["pausado"] else "&Pausar")
        if not self.midia:
            texto, posicao = "Nenhuma mídia tocando", 0
        elif self.midia["tipo"] == "pc":
            texto, posicao = "Áudio do computador: " + self.midia["titulo"], 0
        else:
            d, p = self.midia["duracao"], self.midia["posicao"]
            posicao = min(100, 100 * p // d) if d else 0
            texto = "%s, %s de %s" % (self.midia["titulo"],
                                      "%d:%02d" % divmod(p // 1000, 60), "%d:%02d" % divmod(d // 1000, 60))
        foco = self.FindFocus()
        if foco is not self.midia_info and self.midia_info.Value != texto:
            self.midia_info.ChangeValue(texto)
        if foco is not self.midia_posicao and self.midia_posicao.Value != posicao:
            self.midia_posicao.SetValue(posicao)
        self._mostrar_transmissao()

    def mudar_posicao(self):
        if self.midia and self.midia["duracao"]:
            alvo = self.midia["duracao"] * self.midia_posicao.Value // 100
            self._ir_para(alvo)

    # ---- guia Fórum
    def ao_trocar_guia(self, e):
        e.Skip()
        if e.GetEventObject() is self.guias and e.GetSelection() == 3 and self.forum_itens is None:
            self.forum_abrir()

    def ao_teclar_forum(self, e):
        k = e.GetKeyCode()
        if k in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            self.forum_entrar()
        elif k == wx.WXK_BACK:
            self.forum_voltar()
        elif k == ord("C") and e.ControlDown():
            item = self._item_forum()
            if item:
                D.copiar(item.get("corpo") or item["texto"])
        elif k == wx.WXK_TAB and not e.ControlDown():
            self.forum_lista.Navigate(wx.NavigationKeyEvent.IsBackward if e.ShiftDown()
                                      else wx.NavigationKeyEvent.IsForward)
        else:
            e.Skip()

    def _item_forum(self):
        n = self.forum_lista.GetSelection()
        return self.forum_itens[n] if self.forum_itens and 0 <= n < len(self.forum_itens) else None

    def forum_abrir(self):
        """Lê a página do nível atual sem travar a janela."""
        tipo, titulo, numero = self.forum_pilha[-1]
        self.forum_pedido += 1
        pedido = self.forum_pedido
        self.forum_itens = self.forum_itens or []
        self.fala.dizer("Abrindo " + titulo)

        def chegou(resultado, erro):
            if not self or pedido != self.forum_pedido:
                return                       # a pessoa já foi para outro lugar
            itens, self.forum_fechado = resultado or ([], False)
            if erro:
                self.forum_itens = None if len(self.forum_pilha) == 1 else []
                self.fala.dizer(erro)
            else:
                self.forum_itens = itens
            vazio = erro or {"topicos": "Ainda não há tópicos nesta categoria",
                             "mensagens": "Este tópico não tem mensagens públicas"}.get(tipo, "Nada por aqui")
            self.forum_onde.ChangeValue(titulo)
            self.forum_botao.SetLabel("Criar tópico nesta categoria" if tipo != "mensagens" else
                                      "Tópico fechado para respostas" if self.forum_fechado else
                                      "Responder neste tópico")
            self.forum_lista.Set([i["texto"] for i in itens] or [vazio])
            self.forum_lista.SetSelection(min(self.forum_posicoes[-1], self.forum_lista.Count - 1))
            self._mostrar_conta()
            if not erro:
                nome = {"categorias": "categorias", "topicos": "tópicos", "mensagens": "mensagens"}[tipo]
                self.fala.dizer("%s, %d %s" % (titulo, len(itens), nome[:-1] if len(itens) == 1 else nome)
                                if itens else vazio)
        self._em_fundo(lambda: getattr(forum, tipo)(numero), chegou)

    def forum_entrar(self):
        item = self._item_forum()
        if not item:
            return
        tipo = self.forum_pilha[-1][0]
        if tipo == "mensagens":
            self._informar(item["titulo"], item["corpo"])
            return
        self.forum_posicoes[-1] = self.forum_lista.GetSelection()
        self.forum_pilha.append(("topicos" if tipo == "categorias" else "mensagens", item["titulo"], item["id"]))
        self.forum_posicoes.append(0)
        self.forum_abrir()

    def forum_voltar(self):
        if len(self.forum_pilha) == 1:
            self.fala.dizer("Você já está nas categorias")
            return
        self.forum_pilha.pop()
        self.forum_posicoes.pop()
        self.forum_lista.SetFocus()
        self.forum_abrir()

    def _mostrar_conta(self):
        """Acerta o botão da conta e o que fica guardado dela."""
        conta = forum.conta
        senha = conta.guardada[1] if conta.guardada else ""
        if senha != self.cfg["clube_senha"]:
            self.cfg["clube_senha"] = senha
            try:
                self.cfg.salvar()
            except OSError:
                logging.exception("Não consegui salvar as configurações")
        rotulo = "Entrar com o Clube AGB"
        if conta.lembrada():
            rotulo = "Sair da conta de " + (conta.nome or self.cfg["clube_email"])
        for j in self.grupo.janelas:
            if hasattr(j, "forum_conta") and j.forum_conta.Label != rotulo:
                j.forum_conta.SetLabel(rotulo)

    def forum_entrar_ou_sair(self):
        if not forum.conta.lembrada():
            self._forum_login(lambda: None)
            return
        if not D.escolher_sim(self, "Sair da conta do Clube AGB? Para participar do fórum de novo, vai precisar "
                              "da senha.", "Clube AGB", "&Sair da conta", "&Cancelar"):
            return

        def saiu(confirmado, _erro):
            self._mostrar_conta()
            self.fala.dizer("Você saiu do Clube AGB" if confirmado else
                            "Você saiu neste programa. O servidor não confirmou, e o acesso vence sozinho")
        self._em_fundo(forum.conta.sair, saiu)

    def _forum_login(self, depois):
        def chegou(permissoes, erro):
            if not self:
                return
            if erro:
                self.problema(erro)
                return
            with D.DialogoEntrarClube(self, self.fala.dizer, self._em_fundo, forum.conta, permissoes,
                                      self.cfg["clube_email"]) as d:
                entrou = d.ShowModal() == wx.ID_OK
                if entrou:
                    self.cfg["clube_email"] = d.email.Value.strip()
            self._mostrar_conta()
            if entrou:
                self.fala.dizer("Você entrou como " + forum.conta.nome)
                depois()
        self.fala.dizer("Falando com o Clube AGB")
        self._em_fundo(forum.conta.permissoes, chegou)

    def _forum_regras(self, depois):
        def chegou(regras, erro):
            if not self:
                return
            if erro:
                self.problema(erro)
                return
            with D.DialogoRegras(self, self.fala.dizer, self._em_fundo, forum.conta, *regras) as d:
                aceitou = d.ShowModal() == wx.ID_OK
            if aceitou and forum.conta.aceitou:
                depois()
        self.fala.dizer("Abrindo as regras do fórum")
        self._em_fundo(forum.regras, chegou)

    def forum_participar(self):
        """Responde ou cria um tópico. No caminho, pede a entrada na conta e o aceite das regras, se faltarem."""
        tipo, titulo, numero = self.forum_pilha[-1]
        if tipo == "mensagens" and self.forum_fechado:
            self.problema("Este tópico está fechado e não aceita respostas")
            return
        if tipo == "categorias":
            item = self._item_forum()
            if not item:
                self.problema("Escolha uma categoria na lista")
                return
            titulo, numero = item["titulo"], item["id"]
        responder = tipo == "mensagens"
        self._forum_liberado(lambda: self._forum_escrever(responder, titulo, numero))

    def _forum_liberado(self, depois):
        if not forum.conta.aberta() and forum.conta.guardada:
            def renovou(_, erro):
                if not self:
                    return
                self._mostrar_conta()
                if erro:
                    self.problema(erro)
                    if forum.conta.guardada:         # falta de internet; a senha continua valendo
                        return
                self._forum_liberado(depois)
            self.fala.dizer("Entrando no Clube AGB")
            self._em_fundo(forum.conta.renovar, renovou)
        elif not forum.conta.aberta():
            self._forum_login(lambda: self._forum_liberado(depois))
        elif forum.conta.suspensa:
            self.problema("A participação da tua conta no fórum está suspensa")
        elif not forum.conta.aceitou:
            self._forum_regras(lambda: self._forum_liberado(depois))
        else:
            depois()

    def _forum_escrever(self, responder, titulo, numero):
        conta = forum.conta
        with D.DialogoEscreverForum(
                self, ("Responder em " if responder else "Criar tópico em ") + titulo, self.fala.dizer, self._em_fundo,
                (lambda _t, texto: conta.responder(numero, texto)) if responder else
                (lambda t, texto: conta.criar(numero, t, texto)),
                (forum.LIMITE_TITULO, forum.LIMITE_TEXTO), not responder,
                self.forum_rascunhos.pop((responder, numero), ("", ""))) as d:
            enviou = d.ShowModal() == wx.ID_OK
            if not enviou and any(d.rascunho()):     # volta quando a pessoa abrir de novo
                self.forum_rascunhos[responder, numero] = d.rascunho()
            recado = d.resultado
        self._mostrar_conta()
        if enviou:
            self.registrar(recado)
            self.fala.dizer(recado)
            if self.forum_pilha[-1][0] != "categorias":
                self.forum_posicoes[-1] = 9999 if responder else 0
                self.forum_abrir()

    def mudar_volume_eu(self):
        self._volume_proprio()

    def _volume_proprio(self):
        """Quanto eu ouço da minha transmissão, que volta para mim pelo servidor.

        A volta já vem com o volume da sala, então ele é descontado aqui: aumentar para os
        outros não aumenta para mim. No áudio do computador eu já ouço o próprio programa, e
        a volta fica muda."""
        if not self.midia or not self.n.conectado() or self._pc_no_microfone():
            return
        eu = self.n.getMyUserID()
        quero, sala = para_volume(self.midia_volume_eu.Value), ganho_da_sala(self.midia_volume.Value)
        if self.midia["tipo"] == "pc":
            quero = 0
        elif sala:
            quero = min(32000, quero * 1000 // sala)
        u = self.n.getUser(eu)
        if u.nVolumeMediaFile != quero:
            T._SetUserVolume(self.n._tt, eu, S.STREAMTYPE_MEDIAFILE_AUDIO, quero)
        if self.midia["tipo"] != "pc" and not u.uLocalSubscriptions & 0x100 and not self.midia.get("assinou"):
            self.midia["assinou"] = True
            self.n.doSubscribe(eu, 0x100)

    def mudar_volume_midia(self):
        self.cfg["midia_volume"] = self.midia_volume.Value
        if self._pc_no_microfone():
            self._aplicar_voz()
        elif self.midia and self.midia["tipo"] == "pc":
            self.ao_vivo.volume.valor = ganho_da_sala(self.midia_volume.Value)
        elif self.midia:
            self.n.atualizar_transmissao(self.midia_volume.Value, self.midia["pausado"], IGNORAR)
            self._volume_proprio()

    # ================================================================ comandos
    def _mudou_nivel(self, chave, controle):
        self.cfg[chave] = controle.Value
        if chave == "volume":
            T._SetSoundOutputVolume(self.n._tt, para_volume(controle.Value))
        elif chave == "microfone":
            T._SetSoundInputGainLevel(self.n._tt, para_volume(controle.Value))
        else:
            T._SetVoiceActivationLevel(self.n._tt, controle.Value)
        if self.n.modificador:
            self._aplicar_voz()

    def _mostrar_nivel(self):
        """O nível de ativação só aparece com a ativação por voz ligada, como no original."""
        ligada = self.n.por_voz
        self.rotulo_nivel.Show(ligada)
        self.nivel.Show(ligada)
        self.Layout()
        self.painel_esq.Layout()

    def enviar_status(self, texto=None):
        if self.n.conectado():
            self.n.doChangeStatus(self.status_modo, self.status_texto if texto is None else texto)

    # ---- menu Cliente
    def cmd_conectar(self):
        if self.reconectar_em or self.n.tem(F.CLIENT_CONNECTED) or self.n.tem(F.CLIENT_CONNECTING):
            self.desconectar()
            return
        with D.DialogoConectar(self, self.cfg) as d:
            if d.ShowModal() == wx.ID_OK:
                self.conectar(d.escolhido)

    def cmd_preferencias(self):
        som = ("sistema_som", "entrada_uid", "saida_uid", "cancelar_eco", "ganho_automatico")
        antes = {k: self.cfg[k] for k in som + ("apelido", "status_msg", "genero", "atalhos", "volume_midia_inicial")}
        comandos = [(c[2], (c[1] + ": " + c[3] if c[1] else c[3]).replace("&", "").rstrip("."), c[4]) for c in COMANDOS]
        with D.Preferencias(self, self.cfg, self.n, comandos) as d:
            self.preferencias = d
            try:
                if d.ShowModal() != wx.ID_OK:
                    return
            finally:
                self.preferencias = None
        self.cfg.salvar()
        for j in self.grupo.janelas:
            j._aplicar_preferencias(antes, som)

    def _aplicar_preferencias(self, antes, som):
        c = self.cfg
        if any(antes[k] != c[k] for k in som):
            self.reiniciar_som()
        if antes["volume_midia_inicial"] != c["volume_midia_inicial"]:
            for u in self.usuarios.values():
                if u.nUserID != self.n.getMyUserID():
                    self._aplicar_volume(u)
            self.midia_volume_eu.Value = c["volume_midia_inicial"]
            self._volume_proprio()
        if antes["atalhos"] != c["atalhos"]:
            self._montar_menu()
        if self.n.conectado():
            if antes["apelido"] != c["apelido"] and not self.servidor["apelido"]:
                self.comando(self.n.doChangeNickname(c["apelido"]), "apelido")
            if antes["status_msg"] != c["status_msg"] or antes["genero"] != c["genero"]:
                if not self.servidor["status_msg"]:
                    self.status_texto = c["status_msg"]
                self.status_modo = (self.status_modo & ~GENERO_MASCARA) | GENEROS[c["genero"]]
                self.enviar_status()
        elif antes["status_msg"] != c["status_msg"]:
            self.status_texto = c["status_msg"]
        if self.np is not None:
            self.status_texto = c["np_status"]
            self.enviar_status()
        self._aplicar_mudos()
        if not c["ptt_ativo"]:
            self._transmitir_voz(False)
        for chave in list(self.itens):
            self.atualizar_item(chave)

    def cmd_atualizar_som(self):
        self.reiniciar_som()
        self.opcao("Dispositivos de som atualizados. Microfone: %s. Saída: %s" % (
            self.n.entrada.szDeviceName if self.n.entrada else "nenhum",
            self.n.saida.szDeviceName if self.n.saida else "nenhuma"))

    def _alternar_som(self, chave, nome):
        self.cfg[chave] = not self.cfg[chave]
        self.reiniciar_som()
        self.opcao("%s %s" % (nome, "ligado" if self.cfg[chave] else "desligado"))

    def cmd_eco(self):
        self._alternar_som("cancelar_eco", "Cancelamento de eco")

    def cmd_agc(self):
        self._alternar_som("ganho_automatico", "Ganho automático")

    def cmd_ruido(self):
        self.mudar_reducao(0 if self.cfg["reducao"] else self.cfg["reducao_ultima"])
        self.opcao("Redução de ruído: %s" % reducao.NOMES[self.cfg["reducao"]].split(",")[0].lower())

    # ---- qualidade do microfone
    def cmd_qualidade_mic(self, pai=None):
        try:
            lista = predefinicoes()
        except ErroVoz as erro:
            self.problema("Não consegui abrir as melhorias do microfone: %s" % erro)
            return
        with D.DialogoMicrofone(pai or self, self, lista) as d:
            self.grupo.dialogo_mic = d
            d.ShowModal()
            self.grupo.dialogo_mic = None
            d.encerrar()

    def _microfone_mudou(self, tratava):
        self.cfg.salvar()
        for j in self.grupo.janelas:
            j.n.sem_tratamento = False
            j.n.aplicar_audio()
            j._aplicar_voz()
            j._marcar_menus()
        if self.grupo.dialogo_mic:
            self.grupo.dialogo_mic.atualizar()
        if self.cfg["cancelar_eco"] and self.n.trata() and not tratava:
            self.problema("Com isso, o cancelamento de eco não funciona. Use fone")

    def mudar_reducao(self, modo):
        """Escolher outra enquanto a forte baixa é desistir de ligar a forte no fim, mas não de baixar."""
        self.grupo.ligar_forte = False
        tratava = self.n.trata()
        self.cfg["reducao"] = modo
        if modo:
            self.cfg["reducao_ultima"] = modo
        self._microfone_mudou(tratava)

    def mudar_predefinicao(self, nome):
        tratava = self.n.trata()
        self.cfg["predefinicao"] = nome
        self._microfone_mudou(tratava)

    def baixar_forte(self):
        """Enquanto baixa, fica a leve."""
        self.mudar_reducao(reducao.LEVE)
        self.grupo.ligar_forte = True
        if not self.grupo.baixador:
            self.grupo.baixador = reducao.Baixador(lambda erro: wx.CallAfter(self._baixou_forte, erro))

    def parar_de_baixar(self):
        if self.grupo.baixador:
            self.grupo.baixador.cancelar()
            self.grupo.baixador = None
            self.grupo.ligar_forte = False
            self.opcao("Parei de baixar. Você está com a redução leve")

    def _baixou_forte(self, erro):
        j = self.grupo.atual if self not in self.grupo.janelas else self
        if not j or not self.grupo.baixador:
            return
        self.grupo.baixador = None
        if self.grupo.dialogo_baixar:
            self.grupo.dialogo_baixar.EndModal(wx.ID_OK)
        if erro:
            self.grupo.ligar_forte = False
            j.problema("A redução forte não foi baixada: %s" % erro)
        elif self.grupo.ligar_forte:
            j.mudar_reducao(reducao.FORTE)
            j.opcao("Redução forte pronta e ligada")
        else:
            j.opcao("Redução forte baixada. Para usar, escolha em Qualidade do microfone")

    def remover_forte(self):
        try:
            reducao.remover()
        except OSError as erro:
            logging.error("Remover a redução forte: %r", erro)
            self.problema("Não consegui remover a redução forte")
            return
        if self.cfg["reducao"] == reducao.FORTE:
            self.mudar_reducao(reducao.LEVE)
        self.opcao("Redução forte removida")

    def _reducao_parou(self, motivo):
        """O computador não deu conta, ou a DLL falhou: passa para a mais simples que houver."""
        modo = self.cfg["reducao"]
        logging.error("Redução de ruído %d: %s", modo, motivo)
        self.mudar_reducao(modo - 1 if modo > reducao.SIMPLES else reducao.DESLIGADA)
        self.problema("A redução de ruído parou, porque %s. Passei para a %s" % (
            motivo, reducao.NOMES[self.cfg["reducao"]].split(",")[0].lower()))

    def gravar_teste(self, segundos):
        """Começa a gravar o microfone sem a sala ouvir. None se não deu."""
        self.testando_mic = True
        self._aplicar_voz()
        try:
            return Gravacao(self.n._mic_windows(), segundos)
        except ErroVoz as erro:
            self.fim_do_teste()
            self.problema("Não deu para gravar: %s" % erro)
            return None

    def fim_do_teste(self):
        self.testando_mic = False
        self._aplicar_voz()

    def cmd_gravar(self):
        if self.gravando:
            self._parar_gravacao()
            self.opcao("Gravação encerrada")
            return
        if not self.exigir_canal():
            return
        canal = self.n.getChannel(self.meu_canal)
        if canal.uChannelType & T.ChannelType.CHANNEL_NO_RECORDING and not self.n.pode(R.USERRIGHT_RECORD_VOICE):
            self.problema("Este canal não permite gravação")
            return
        with D.DialogoGravar(self, self.cfg) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            self.cfg["gravar_pasta"], self.cfg["gravar_separado"] = d.pasta.Value, bool(d.modo.Selection)
            self.cfg["gravar_formato"] = d.FORMATOS[d.formato.Selection][0]
        if not self.meu_canal:
            return
        formato = self.cfg["gravar_formato"]
        self.gravando = {"separado": self.cfg["gravar_separado"]}
        if self.gravando["separado"]:
            for uid in list(self.usuarios):
                self._gravar_usuario(uid, True)
        else:
            nome = datetime.now().strftime("%Y-%m-%d %H-%M-%S") + (".wav" if formato == 2 else ".mp3")
            destino = os.path.join(self.cfg["gravar_pasta"], nome)
            if not T._StartRecordingMuxedAudioFile(self.n._tt, byref(canal.audiocodec), destino, formato):
                self.gravando = None
                self.problema("Não consegui começar a gravação")
                return
        self.opcao("Gravando")

    def _gravar_usuario(self, uid, ligar):
        self.n.setUserMediaStorageDir(uid, self.cfg["gravar_pasta"] if ligar else "", "",
                                      self.cfg["gravar_formato"] if ligar else 0)

    def _parar_gravacao(self):
        if self.gravando["separado"]:
            for uid in list(self.usuarios):
                self._gravar_usuario(uid, False)
        else:
            T._StopRecordingMuxedAudioFile(self.n._tt)
        self.gravando = None

    def cmd_falar_estatisticas(self):
        if not self.exigir_conexao():
            return
        e = T.ClientStatistics()
        T._GetClientStatistics(self.n._tt, byref(e))

        def ping(v):
            return "%d milissegundos" % v if v >= 0 else "ainda não medido"
        self.fala.dizer("Ping da voz: %s. Ping dos comandos: %s. Recebido: %s. Enviado: %s" % (
            ping(e.nUdpPingTimeMs), ping(e.nTcpPingTimeMs),
            tamanho_legivel(e.nUdpBytesRecv), tamanho_legivel(e.nUdpBytesSent)))

    def cmd_historico(self):
        with D.DialogoHistorico(self) as d:
            d.ShowModal()

    def cmd_sair(self):
        self.Close()

    # ---- menu Eu
    def cmd_apelido(self):
        eu = self.usuarios.get(self.n.getMyUserID()) if self.n.conectado() else None
        novo = D.pedir_texto(self, "Novo apelido:", "Modificar apelido", eu.szNickname if eu else self.cfg["apelido"])
        if novo and novo.strip():
            self.cfg["apelido"] = novo.strip()
            self.cfg.salvar()
            if self.n.conectado():
                self.comando(self.n.doChangeNickname(novo.strip()), "feito", "Apelido alterado para " + novo.strip())

    def cmd_status(self):
        with D.DialogoStatus(self, self.status_modo & MODO, self.status_texto) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            self.status_modo = self.status_modo & ~MODO | d.modo.Selection
            self.status_texto = d.mensagem.Value
        self.ausente_auto = False
        self.enviar_status()

    def cmd_pergunta(self):
        ligar = self.status_modo & MODO != 2
        self.status_modo = self.status_modo & ~MODO | (2 if ligar else 0)
        self.ausente_auto = False
        self.enviar_status()
        self.opcao("Modo de pergunta %s" % ("ligado" if ligar else "desligado"))

    def cmd_ouvir_me(self):
        ligar = self.cfg["ouvir_a_mim"] = not self.cfg["ouvir_a_mim"]
        if self.n.conectado():
            f = self.n.doSubscribe if ligar else self.n.doUnsubscribe
            self.comando(f(self.n.getMyUserID(), T.Subscription.SUBSCRIBE_VOICE), "inscricao")
        self.opcao("Ouvir a mim mesmo %s" % ("ligado" if ligar else "desligado"))

    def cmd_ptt(self):
        ligar = not self.cfg["ptt_ativo"]
        if ligar and not self.cfg["ptt_teclas"]:
            with D.DialogoTeclas(self) as d:
                if d.ShowModal() != wx.ID_OK:
                    return
                self.cfg["ptt_teclas"] = d.teclas
        if not ligar:
            self._transmitir_voz(False)
        self.cfg["ptt_ativo"], self.ptt_apertado = ligar, False
        self.cfg.salvar()
        self.opcao("Pressionar para falar ligado. Tecla: %s" % D.nome_teclas(self.cfg["ptt_teclas"])
                   if ligar else "Pressionar para falar desligado")

    def cmd_ativacao(self):
        ligar = self.cfg["ativacao_voz"] = not self.cfg["ativacao_voz"]
        if self.mic_tx is False:
            self.mic_tx = None       # a pessoa pediu o microfone por voz de volta
        self._aplicar_voz()
        if ligar and not self.n.por_voz:
            self.cfg["ativacao_voz"] = not ligar
            self.problema("Não consegui mudar a ativação por voz")
            return
        self.n.tocar("voz_ligada" if ligar else "voz_desligada")
        self._mostrar_nivel()
        self.opcao("Ativação por voz %s" % ("ligada" if ligar else "desligada"))

    # ---- não perturbe
    def recebe(self, evento):
        """Diz se um evento ou uma categoria passa, com o não perturbe como está agora."""
        categoria = CATEGORIA_DO_EVENTO.get(evento, evento)
        if categoria not in CATEGORIA_DO_EVENTO.values() and categoria not in ("voz", "midia"):
            return True
        return categoria in self.cfg["np_receber" if self.np is not None else "normal_receber"]

    def cmd_nao_perturbe(self):
        if self.np is None:
            self.np = (self.status_modo & MODO, self.status_texto)
            self.status_modo = self.status_modo & ~MODO | 1
            self.status_texto = self.cfg["np_status"]
            self.np_avisados.clear()
            self.np_perdidas = []
        else:
            modo, self.status_texto = self.np
            self.status_modo = self.status_modo & ~MODO | modo
            self.np = None
        self.ausente_auto = False
        self.enviar_status()
        self._aplicar_mudos()
        perdidas, resumo = self.np_perdidas if self.np is None else [], ""
        if perdidas:
            resumo = _resumo_np([de for _, de, _, _ in perdidas])
        self.registrar("Não perturbe %s" % ("desativado" if self.np is None else "ativado") +
                       (". " + resumo if resumo else ""))
        self.fala.evento("opcoes", "Não perturbe %s" % ("desativado" if self.np is None else "ativado"))
        if resumo:
            self.np_perdidas = []
            self.fala.dizer(resumo)
            if self.cfg["np_resumo"]:
                wx.CallAfter(self._mostrar_perdidas, resumo, perdidas)

    def _mostrar_perdidas(self, resumo, perdidas):
        with D.DialogoPerdidas(self, resumo, [
                (pessoa, "%s: %s, %s" % (de, texto, quando.strftime("%H:%M")))
                for pessoa, de, quando, texto in perdidas]) as d:
            d.ShowModal()
            pessoa = d.abrir
        if not pessoa:
            return
        u = next((u for u in self.usuarios.values() if (u.szNickname, u.szUsername) == pessoa), None)
        if u:
            self.janela_privada(u)
        else:
            self.problema("%s não está mais conectado" % pessoa[0])

    def _responder_sozinho(self, autor):
        if self.np is None or not self.cfg["np_responder"] or not self.cfg["np_resposta"].strip():
            return
        agora = time.monotonic()
        antes, espera = self.np_avisados.get(autor.nUserID), self.cfg["np_repetir"]
        # nunca antes de 10 segundos, para dois programas não ficarem se respondendo
        if antes is not None and (not espera or agora - antes < max(10, espera)):
            return
        self.np_avisados[autor.nUserID] = agora
        texto = self.cfg["np_resposta"].strip()
        if self.enviar_texto(texto, T.TextMsgType.MSGTYPE_USER, uid=autor.nUserID):
            self._guardar_privada(autor.nUserID, self.nome(autor), texto + " (resposta automática)", True)

    def _aplicar_mudo(self, uid):
        for tipo, categoria in ((S.STREAMTYPE_VOICE, "voz"), (S.STREAMTYPE_MEDIAFILE_AUDIO, "midia")):
            self.n.mudo_usuario(uid, tipo, (uid, tipo) in self.mudos or not self.recebe(categoria))

    def _aplicar_mudos(self):
        for uid in self.usuarios:
            if uid != self.n.getMyUserID():
                self._aplicar_mudo(uid)

    def cmd_fala(self):
        self.cfg["fala_ativa"] = not self.cfg["fala_ativa"]
        self.fala.dizer("Fala dos eventos %s" % ("ligada" if self.cfg["fala_ativa"] else "desligada"))

    def cmd_sons(self):
        self.cfg["sons_ativos"] = not self.cfg["sons_ativos"]
        self.opcao("Eventos sonoros %s" % ("ligados" if self.cfg["sons_ativos"] else "desligados"))

    # ---- menu Usuários
    def _texto_usuario(self, u):
        modo = {0: "Disponível", 1: "Ausente", 2: "Pergunta"}.get(u.nStatusMode & MODO, "Disponível")
        linhas = ["Apelido: " + (u.szNickname or "nenhum"), "Nome de usuário: " + (u.szUsername or "nenhum"),
                  "Status: " + modo + (", " + u.szStatusMsg if u.szStatusMsg else ""),
                  "Tipo: " + ("Administrador" if u.uUserType & T.UserType.USERTYPE_ADMIN else "Usuário comum")]
        if u.nChannelID:
            linhas.append("Canal: " + self.nome_canal(u.nChannelID))
        if u.szIPAddress:
            linhas.append("Endereço IP: " + u.szIPAddress)
        v = u.uVersion
        # quem já diz a própria versão não precisa da versão do SDK atrás
        linhas.append("Programa: " + (u.szClientName if re.search(r"\d\.\d", u.szClientName) else "%s %d.%d.%d" % (
            u.szClientName, v >> 16 & 255, v >> 8 & 255, v & 255)))
        linhas.append("Número: %d" % u.nUserID)
        e = self.n.getUserStatistics(u.nUserID)
        total = e.nVoicePacketsRecv + e.nVoicePacketsLost
        if total:
            linhas.append("Pacotes de voz perdidos: %.1f%%" % (100 * e.nVoicePacketsLost / total))
        return "\n".join(linhas)

    def cmd_info_usuario(self):
        u = self.usuario_sel()
        if u:
            self._informar("Informações de " + self.nome(u), self._texto_usuario(u))

    def cmd_falar_usuario(self):
        u = self.usuario_sel()
        if u:
            self.fala.dizer(self._texto_usuario(u).replace("\n", ". "))

    def cmd_mensagens(self):
        u = self.usuario_sel()
        if u:
            self.janela_privada(u)

    def cmd_operador(self):
        u = self.usuario_sel()
        if not u or not u.nChannelID:
            return
        dar = not self.n.operador(u.nChannelID, u.nUserID)
        nome, texto = self.nome(u), "%s agora é operador" if dar else "%s não é mais operador"
        canal = self.n.getChannel(u.nChannelID)
        if self.n.operador(u.nChannelID) or self.n.pode(R.USERRIGHT_OPERATOR_ENABLE):
            num = self.n.doChannelOp(u.nUserID, u.nChannelID, dar)
        else:
            senha = D.pedir_texto(self, "Senha de operador:", "Dar ou tirar operador", canal.szOpPassword, senha=True)
            if senha is None:
                return
            num = self.n.doChannelOpEx(u.nUserID, u.nChannelID, senha, dar)
        self.comando(num, "feito", texto % nome)

    def cmd_volume_usuario(self):
        u = self.usuario_sel()
        if not u:
            return
        with D.DialogoVolume(self, self.n, self.n.getUser(u.nUserID), self.nome(u)) as d:
            d.ShowModal()
            self._guardar_volume(u, d.valores())

    def _guardar_volume(self, u, valores):
        if valores[1] == self.cfg["volume_midia_inicial"]:
            valores = [valores[0], None, *valores[2:]]
        if valores == [50, None, True, True]:
            self.cfg["volumes_usuarios"].pop(self.chave_volume(u), None)
        else:
            self.cfg["volumes_usuarios"][self.chave_volume(u)] = valores

    def cmd_volume(self, qual, passo):
        u = self.usuario_sel()
        if not u:
            return
        v = self.n.getUser(u.nUserID)
        voz, midia = D.para_percentual(v.nVolumeVoice), D.para_percentual(v.nVolumeMediaFile)
        novo = max(0, min(100, (voz if qual == "voz" else midia) + int(passo)))
        voz, midia = (novo, midia) if qual == "voz" else (voz, novo)
        self.n.volume_usuario(u.nUserID, **{qual: novo})
        self._guardar_volume(u, [voz, midia, bool(v.stereoPlaybackVoice[0]), bool(v.stereoPlaybackVoice[1])])
        self.fala.dizer("%s de %s, %d por cento" % ("Voz" if qual == "voz" else "Mídia", self.nome(u), novo), True)

    def _mudo(self, tipo, nome):
        u = self.usuario_sel()
        if u:
            self.mudos ^= {(u.nUserID, tipo)}
            self._aplicar_mudo(u.nUserID)
            self.atualizar_item(("u", u.nUserID))
            self.opcao("%s de %s %s" % (nome, self.nome(u),
                                        "sem som" if (u.nUserID, tipo) in self.mudos else "com som"))

    def cmd_mudo_voz(self):
        self._mudo(S.STREAMTYPE_VOICE, "Voz")

    def cmd_mudo_midia(self):
        self._mudo(S.STREAMTYPE_MEDIAFILE_AUDIO, "Mídia")

    def cmd_inscrever(self, bit):
        bit, u = int(bit), self.usuario_sel()
        if not u:
            return
        intercepta = bit >= 0x10000
        nome = next(n for b, n, _ in INSCRICOES + INTERCEPTAR if b == bit).replace("&", "")
        if intercepta and not self.n.admin():
            self.problema("Só administradores podem interceptar")
            return
        ligar = not u.uLocalSubscriptions & bit
        texto = "%s%s de %s: %s" % ("Interceptar " if intercepta else "", nome, self.nome(u),
                                    "ligado" if ligar else "desligado")
        funcao = self.n.doSubscribe if ligar else self.n.doUnsubscribe
        self.comando(funcao(u.nUserID, bit), "feito", texto)

    # ---- quem pode transmitir na sala de aula
    def _transmissores(self, cid):
        """transmitUsers do canal, como {usuário: tipos}. TODOS vale para o canal inteiro."""
        livres = {}
        for uid, tipos in self.n.getChannel(cid).transmitUsers:
            if not uid:
                break
            livres[uid] = tipos
        return livres

    def _permitir(self, cid, uid, bit, quem):
        canal = self.n.getChannel(cid)
        if not canal.uChannelType & T.ChannelType.CHANNEL_CLASSROOM:
            self.problema("Este comando só vale em canal do tipo sala de aula")
            return
        if not self.n.operador(cid) and not self.n.pode(R.USERRIGHT_MODIFY_CHANNELS):
            self.problema("Só o operador do canal pode fazer isso")
            return
        livres = self._transmissores(cid)
        ligar = not livres.get(uid, 0) & bit
        livres[uid] = livres.get(uid, 0) | bit if ligar else livres.get(uid, 0) & ~bit
        lista = [(i, tipos) for i, tipos in livres.items() if tipos][:127]
        for n in range(128):
            canal.transmitUsers[n][0], canal.transmitUsers[n][1] = lista[n] if n < len(lista) else (0, 0)
        nome = next(n for b, n, _ in PERMISSOES if b == bit).replace("&", "")
        self.comando(self.n.doUpdateChannel(canal), "feito", "%s para %s: %s" % (
            nome, quem, "permitido" if ligar else "bloqueado"))

    def cmd_permitir(self, bit):
        u = self.usuario_sel()
        if u and u.nChannelID:
            self._permitir(u.nChannelID, u.nUserID, int(bit), self.nome(u))

    def cmd_permitir_todos(self, bit):
        c = self.canal_sel()
        if c:
            self._permitir(c.nChannelID, TODOS, int(bit), "todos")

    def cmd_mover_varios(self):
        """Marca várias pessoas e leva todas para um canal só."""
        if not self.exigir_conexao():
            return
        tipo, ident = self.selecionado()
        sala = self.meu_canal or (self.usuarios[ident].nChannelID if tipo == "u" and ident in self.usuarios else 0)
        gente = [(u.nUserID, "%s, %s" % (self.nome(u), self.nome_canal(u.nChannelID) if u.nChannelID
                                         else "fora dos canais"), u.nChannelID) for u in self._por_nome()]
        canais = sorted(((cid, self._caminho(cid)) for cid in self.canais), key=lambda i: i[1].casefold())
        with D.DialogoMover(self, gente, canais, sala, self.nome_canal(sala) if sala else "",
                            ident if tipo == "u" else 0, ident if tipo == "c" else self.meu_canal,
                            self.fala.dizer) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            marcados, destino = d.marcados(), d.canal()
        vao = [uid for uid in marcados if uid in self.usuarios and self.usuarios[uid].nChannelID != destino]
        if destino not in self.canais:
            self.problema("Este canal não existe mais")
        elif not vao:
            self.problema("Quem você marcou já está neste canal")
        else:
            lote = {"faltam": len(vao), "foram": 0, "erros": set(), "destino": self.nome_canal(destino)}
            for uid in vao:
                self.comando(self.n.doMoveUser(uid, destino), "mover", lote)

    def _moveu(self, lote, erro=""):
        """Junta as respostas do servidor em um aviso só."""
        lote["faltam"] -= 1
        if erro:
            lote["erros"].add(erro)
        else:
            lote["foram"] += 1
        if lote["faltam"]:
            return
        n = lote["foram"]
        texto = "%d usuário%s para %s" % (n, " movido" if n == 1 else "s movidos", lote["destino"])
        if lote["erros"]:
            self.problema("%s. Nem todos foram: %s" % (texto, ". ".join(sorted(lote["erros"]))))
        else:
            self.opcao(texto)

    def _caminho(self, cid):
        """O caminho do canal sem as barras das pontas. O principal aparece pelo nome."""
        return self.n.getChannelPath(cid).strip("/") or self.nome_canal(cid)

    def _por_nome(self):
        return sorted(self.usuarios.values(), key=lambda u: self.nome(u).casefold())

    def _expulsar(self, do_canal, banir):
        u = self.usuario_sel()
        if not u:
            return
        canal = u.nChannelID if do_canal else 0
        if do_canal and not canal:
            self.problema("Este usuário não está em um canal")
            return
        nome = self.nome(u)
        lugar = "canal" if do_canal else "servidor"
        if banir:
            B = T.BanType
            opcoes = [(B.BANTYPE_IPADDR, "Pelo endereço IP. Vale para qualquer conta que venha da internet dele")]
            if u.szUsername:
                opcoes.append((B.BANTYPE_USERNAME, "Pela conta %s. Vale para todos que usam essa conta" % u.szUsername))
            with D.DialogoEscolha(self, "Banir %s do %s" % (nome, lugar), "&Como banir:", opcoes) as d:
                como = d.escolher()
            if not como:
                return
            # o banimento vai primeiro, enquanto o usuário ainda está lá
            self.comando(self.n.doBanUserEx(u.nUserID, como | (B.BANTYPE_CHANNEL if do_canal else 0)), "banir")
        elif not D.confirmar(self, "Chutar %s do %s?" % (nome, lugar)):
            return
        self.comando(self.n.doKickUser(u.nUserID, canal), "feito",
                     "%s foi %s" % (nome, "banido" if banir else "chutado"))

    def cmd_expulsar_canal(self):
        self._expulsar(True, False)

    def cmd_banir_canal(self):
        self._expulsar(True, True)

    def cmd_expulsar_servidor(self):
        self._expulsar(False, False)

    def cmd_banir_servidor(self):
        self._expulsar(False, True)

    def cmd_mover(self):
        u = self.usuario_sel()
        if not u:
            return
        itens = sorted(((cid, self._caminho(cid)) for cid in self.canais if cid != u.nChannelID),
                       key=lambda i: i[1].casefold())
        with D.DialogoEscolha(self, "Mover " + self.nome(u), "&Canal de destino:", itens) as d:
            destino = d.escolher()
        if destino:
            self.comando(self.n.doMoveUser(u.nUserID, destino), "feito", "%s foi movido" % self.nome(u))

    def cmd_mudo_todos(self):
        mudo = not self.n.tem(F.CLIENT_SNDOUTPUT_MUTE)
        if not mudo:
            T._SetSoundOutputMute(self.n._tt, False)
        self.n.tocar("mudo_ligado" if mudo else "mudo_desligado")
        if mudo:
            T._SetSoundOutputMute(self.n._tt, True)
        self.opcao("Mudo para todos %s" % ("ligado" if mudo else "desligado"))

    # ---- menu Canais
    def _senha_de_moderador(self, cid):
        """A senha da sala, se o servidor a mostrou a mim. Ele só faz isso para quem tem o direito de mudar
        os canais ou é operador deste; confiro de novo aqui, porque o direito pode ter acabado."""
        automaticos = list(self.n.getMyUserAccount().autoOperatorChannels)
        if not (self.n.pode(R.USERRIGHT_MODIFY_CHANNELS) or self.n.operador(cid) or cid in automaticos):
            return ""
        c = self.n.getChannel(cid)
        return c.szPassword if c.bPassword else ""

    def entrar(self, cid, perguntar=False):
        c = self.canais.get(cid)
        if not c:
            return
        senha = self.senhas.get(cid, "")
        if perguntar or c.bPassword and not senha:
            pronta = "" if perguntar else self._senha_de_moderador(cid)      # Enter de novo e entra
            senha = D.pedir_texto(self, "Senha do canal %s%s:" % (self.nome_canal(cid), ", já preenchida" if pronta else ""),
                                  "Entrar no canal", pronta, senha=True)
            if senha is None:
                return
            if senha == pronta:
                self.senhas.pop(cid, None)
                self.comando(self.n.doJoinChannelByID(cid, senha), "entrar", cid)
                return
        self.senhas[cid] = senha
        self.comando(self.n.doJoinChannelByID(cid, senha), "entrar", cid)

    def cmd_entrar_canal(self):
        c = self.canal_sel()
        if c:
            self.entrar(c.nChannelID)

    def cmd_sair_canal(self):
        if self.exigir_canal():
            self.comando(self.n.doLeaveChannel(), "sair")

    def cmd_info_canal(self):
        c = self.canal_sel()
        if c:
            texto = D.texto_canal(self.n.getChannel(c.nChannelID), self.n.getChannelPath(c.nChannelID),
                                  sum(u.nChannelID == c.nChannelID for u in self.usuarios.values()))
            self._informar("Informações do canal", texto)

    def cmd_falar_canal(self):
        c = self.canal_sel()
        if c:
            self.fala.dizer(D.texto_canal(
                self.n.getChannel(c.nChannelID), self.n.getChannelPath(c.nChannelID),
                sum(u.nChannelID == c.nChannelID for u in self.usuarios.values())).replace("\n", ". "))

    def cmd_estado_canal(self):
        if not self.exigir_canal():
            return
        gente = [u for u in self.usuarios.values() if u.nChannelID == self.meu_canal]
        falando = [self.nome(u) for u in gente if u.uUserState & T.UserState.USERSTATE_VOICE]
        midia = [self.nome(u) for u in gente if u.nStatusMode & TX_MIDIA]
        texto = "Canal %s, %d usuário%s" % (self.nome_canal(self.meu_canal), len(gente), "" if len(gente) == 1 else "s")
        texto += ". Falando: " + ", ".join(falando) if falando else ". Ninguém falando"
        if midia:
            texto += ". Transmitindo mídia: " + ", ".join(midia)
        self.fala.dizer(texto)

    def cmd_endereco_tt(self):
        c = self.canal_sel()
        if c and D.copiar(ttfile.gerar_endereco(self.servidor, self.n.getChannelPath(c.nChannelID))):
            self.opcao("Endereço copiado, sem nenhuma senha")

    def cmd_criar_canal(self):
        c = self.canal_sel()
        if not c:
            return
        novo = T.Channel()
        novo.nParentID, novo.nMaxUsers = c.nChannelID, self.n.getServerProperties().nMaxUsers or 100
        with D.DialogoCanal(self, novo, True) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            entrar = d.entrar.Value
        self.comando(self.n.doJoinChannel(novo) if entrar else self.n.doMakeChannel(novo),
                     "feito", "Canal %s criado" % novo.szName)

    def cmd_atualizar_canal(self):
        c = self.canal_sel()
        if not c:
            return
        canal = self.n.getChannel(c.nChannelID)
        with D.DialogoCanal(self, canal, False) as d:
            if d.ShowModal() == wx.ID_OK:
                self.comando(self.n.doUpdateChannel(canal), "feito", "Canal atualizado")

    def cmd_excluir_canal(self):
        c = self.canal_sel()
        if c and D.confirmar(self, "Excluir o canal %s, com seus subcanais e arquivos?" % self.nome_canal(c.nChannelID)):
            self.comando(self.n.doRemoveChannel(c.nChannelID), "feito", "Canal excluído")

    def cmd_transmitir(self):
        if self.midia:
            self.parar_midia()
            return
        if self.pode_transmitir() and self.escolher_midia():
            self.tocar_midia()

    def cmd_pausar(self):
        if not self.midia:
            self.problema("Nenhuma mídia está sendo transmitida")
            return
        if self.midia["tipo"] == "pc":
            self.problema("O áudio do computador é ao vivo, não dá para pausar. Você pode parar a transmissão")
            return
        pausado = not self.midia["pausado"]
        self.n.atualizar_transmissao(self.midia_volume.Value, pausado)
        self.midia["pausado"] = pausado
        self.status_modo = self.status_modo & ~(TX_MIDIA | MIDIA_PAUSADA) | (MIDIA_PAUSADA if pausado else TX_MIDIA)
        self.enviar_status()
        self._mostrar_midia()
        self.opcao("Mídia pausada" if pausado else "Mídia retomada")

    def cmd_enviar_arquivo(self):
        if not self.exigir_canal():
            return
        with wx.FileDialog(self, "Enviar arquivos ao canal",
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            for caminho in d.GetPaths():
                self.comando(self.n.doSendFile(self.meu_canal, caminho), "arquivo")

    def cmd_baixar_arquivo(self):
        a = self.arquivo_sel()
        if not a:
            return
        # o nome vem do servidor: só a última parte, sem caracteres inválidos
        nome = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", a.szFileName)
        with wx.FileDialog(self, "Salvar arquivo", defaultFile=nome,
                           style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as d:
            if d.ShowModal() == wx.ID_OK:
                self.comando(self.n.doRecvFile(a.nChannelID, a.nFileID, d.GetPath()), "arquivo")

    def cmd_excluir_arquivo(self):
        a = self.arquivo_sel()
        if a and D.confirmar(self, "Excluir o arquivo %s do servidor?" % a.szFileName):
            self.comando(self.n.doDeleteFile(a.nChannelID, a.nFileID), "arquivo")

    # ---- menu Servidor
    def _linha_online(self, u):
        status = {1: "ausente", 2: "pergunta"}.get(u.nStatusMode & MODO, "disponível")
        if u.szStatusMsg:
            status += ", " + u.szStatusMsg
        return "Usuário: %s; Conta: %s; Status: %s" % (
            u.szNickname or "sem apelido", u.szUsername or "sem conta", status)

    def cmd_online(self):
        uid, comando = 0, "abrir"
        while comando and self.exigir_conexao():
            with D.DialogoOnline(self, lambda: [(u.nUserID, self._linha_online(u)) for u in self._por_nome()],
                                 self.opcoes_usuario, uid) as d:
                d.ShowModal()
                uid, comando = d.uid, d.comando
            if not comando:
                break
            self.alvo = uid
            try:
                self.executar(comando)
            finally:
                self.alvo = 0
            if comando == "mensagens":       # a conversa abriu; a lista ficaria na frente dela
                break

    def cmd_global(self):
        if not self.exigir_conexao():
            return
        texto = D.pedir_texto(self, "Mensagem para todos os usuários do servidor:", "Mensagem global", linhas=True)
        if texto and texto.strip():
            self.enviar_texto(texto.strip(), T.TextMsgType.MSGTYPE_BROADCAST)

    def canais_para_conta(self):
        """[(número, caminho, nome para ler)], em ordem alfabética, com o principal primeiro."""
        raiz = self.n.getRootChannelID()
        return sorted(((cid, self.n.getChannelPath(cid), self._caminho(cid)) for cid in self.canais),
                      key=lambda c: (c[0] != raiz, c[2].casefold()))

    def cmd_contas(self):
        if not self.exigir_conexao():
            return
        if not self.n.admin():
            self.problema("Só administradores do servidor mexem nas contas")
            return
        with admin.DialogoContas(self, self.servidor["usuario"]) as d:
            d.ShowModal()

    def cmd_banidos(self, onde=""):
        if not self.exigir_conexao():
            return
        canal = 0
        if onde:
            tipo, canal = self.selecionado()
            if tipo != "c":
                canal = self.usuarios[canal].nChannelID if tipo == "u" and canal in self.usuarios else self.meu_canal
            if not canal:
                self.problema("Escolha um canal na lista")
                return
        if not self.n.pode(R.USERRIGHT_BAN_USERS) and not (canal and self.n.operador(canal)):
            self.problema("Você não tem permissão para ver os banidos " + ("deste canal" if canal else "do servidor"))
            return
        with admin.DialogoBanidos(self, canal) as d:
            d.ShowModal()

    def cmd_propriedades(self):
        if not self.exigir_conexao():
            return
        p, editar = self.n.getServerProperties(), self.n.pode(R.USERRIGHT_UPDATE_SERVERPROPERTIES)
        with D.DialogoPropriedades(self, p, editar) as d:
            if d.ShowModal() != wx.ID_OK or not editar:
                return
            d.aplicar()
        self.comando(self.n.doUpdateServer(p), "feito", "Propriedades do servidor alteradas")

    def cmd_salvar_servidor(self):
        if self.exigir_conexao():
            self.comando(self.n.doSaveConfig(), "salvar")

    def cmd_estatisticas(self):
        if self.exigir_conexao():
            self.comando(self.n.doQueryServerStats(), "estatisticas")

    def _mostrar_estatisticas(self, e):
        horas, resto = divmod(e.nUptimeMSec // 1000, 3600)
        self._informar("Estatísticas do servidor", "\n".join((
            "Tempo ligado: %d horas e %d minutos" % (horas, resto // 60),
            "Usuários atendidos: %d" % e.nUsersServed, "Pico de usuários: %d" % e.nUsersPeak,
            "Total enviado: " + tamanho_legivel(e.nTotalBytesTX), "Total recebido: " + tamanho_legivel(e.nTotalBytesRX),
            "Voz enviada: " + tamanho_legivel(e.nVoiceBytesTX), "Voz recebida: " + tamanho_legivel(e.nVoiceBytesRX))))

    # ---- menu Ajuda
    def cmd_ajuda(self):
        caminho = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "LEIA-ME.txt")
        try:
            with open(caminho, encoding="utf-8-sig") as f:
                self._informar("Manual", f.read())
        except OSError:
            self.problema("Não encontrei o arquivo LEIA-ME.txt")

    def cmd_sobre(self):
        self._informar("Sobre", "%s %s\nCliente alternativo para servidores TeamTalk.\n"
                       "Usa o TeamTalk 5 SDK, versão %s, copyright BearWare.dk.\n"
                       "Este programa não é feito nem apoiado pela BearWare.dk." % (NOME, VERSAO, T.getVersion()))

    # ================================================================ atualização
    def _oferecer_novidades(self):
        if self.cfg["versao_vista"] == VERSAO:
            return
        primeira = self.cfg.nova and not self.cfg["versao_vista"]
        self.cfg["versao_vista"] = VERSAO
        if not primeira:                       # quem acabou de instalar não tem o que comparar
            agora = D.escolher_sim(self, "O %s foi atualizado para a versão %s. Quer ver as novidades agora?"
                                   % (NOME, VERSAO), "Novidades", "Ver &agora", "Mais &tarde")
            self.cfg["novidades_pendentes"] = not agora
            self._montar_menu()
            if agora:
                self.cmd_novidades_ajuda()
        self.cfg.salvar()

    def cmd_novidades(self):
        self.cmd_novidades_ajuda()
        self.cfg["novidades_pendentes"] = False
        self.cfg.salvar()
        wx.CallAfter(self._montar_menu)

    def cmd_novidades_ajuda(self):
        self._informar("Novidades", atualizador.novidades())

    def cmd_atualizacao_automatica(self):
        ligar = self.cfg["atualizar_sozinho"] = not self.cfg["atualizar_sozinho"]
        self.cfg.salvar()
        self.opcao("Atualização automática %s" % ("ligada" if ligar else "desligada"))
        if ligar and pastas.BASE:
            self.atualizar_programa()

    def cmd_procurar_atualizacao(self):
        if self.grupo.pronta:
            self._oferecer_reinicio(True)
        elif self.grupo.atualizando:
            self.problema("A atualização já está sendo baixada")
        else:
            self.fala.dizer("Procurando atualizações")
            self.atualizar_programa(True)

    def atualizar_programa(self, pedida=False):
        """Procura e baixa em outra linha de execução. Sozinha, só fala quando há novidade."""
        if self.grupo.atualizando or self.grupo.pronta:
            return
        self.grupo.pronta = atualizador.pronta()     # baixada antes, mas outra cópia aberta impediu a troca
        if self.grupo.pronta:
            if pedida:
                self._oferecer_reinicio(True)
            return
        self.grupo.atualizando = True

        def rodar():
            versao, erro = "", ""
            try:
                novo = atualizador.procurar()
                if novo:
                    versao = novo["versao"]
                    wx.CallAfter(self.opcao, "Baixando a versão %s do %s" % (versao, NOME))
                    atualizador.instalar(novo)
            except atualizador.ErroAtualizacao as e:
                erro = str(e)
            except Exception as e:
                logging.exception("Falha ao atualizar")
                erro = "Erro inesperado: %s" % e
            wx.CallAfter(terminou, versao, erro)

        def terminou(versao, erro):
            self.grupo.atualizando = False
            if erro:
                logging.error("Atualização: %s", erro)
                if pedida or versao:
                    self.problema("Não consegui atualizar. " + erro)
            elif versao:
                self.grupo.pronta = versao
                self._oferecer_reinicio(pedida)
            elif pedida:
                D.avisar(self, "Você já tem a versão mais nova, a %s." % VERSAO)
        threading.Thread(target=rodar, daemon=True).start()

    def _oferecer_reinicio(self, pedida=False):
        """Pergunta uma vez só, e nunca no meio de uma fala, transmissão ou janela aberta."""
        if not pedida and (self.grupo.pronta == self.cfg.get("_oferecida") or self.midia or self.gravando or
                           self._transferindo() or self.ptt_ligado or not self.IsEnabled() or
                           not self.IsActive()):
            return
        self.cfg["_oferecida"] = self.grupo.pronta
        if D.escolher_sim(self, "A versão %s já foi baixada. Reiniciar o %s agora para usar? Se preferir, "
                          "ela entra sozinha na próxima vez que você abrir." % (self.grupo.pronta, NOME),
                          "Atualização pronta", "&Reiniciar agora", "&Depois"):
            self.grupo.reiniciar = True
            self.Close(True)

    # ================================================================ saída
    def ao_fechar(self, e):
        """Alt F4 sai do programa inteiro, com todas as janelas do cliente."""
        quantas = len(self.grupo.janelas)
        pergunta = "Sair do %s?" % NOME if quantas == 1 else \
            "Sair do %s e fechar as %d janelas do cliente?" % (NOME, quantas)
        transferindo = any(j._transferindo() for j in self.grupo.janelas)
        if transferindo:
            pergunta = "Há arquivos sendo transferidos, e eles vão parar. " + pergunta
        if e.CanVeto() and (self.cfg["confirmar_saida"] or quantas > 1 or transferindo) and not D.confirmar(self, pergunta):
            e.Veto()
            return
        for j in [j for j in self.grupo.janelas if j is not self] + [self]:
            j._encerrar()

    def _encerrar(self):
        """Fecha esta janela. A última também encerra o que é do programa todo."""
        self.rapido.Stop()
        self.lento.Stop()
        if self.live:
            self.live.fechar()
            self.live = None
        self.desconectar(silencio=True)
        try:
            self.cfg.salvar()
        except OSError as erro:
            D.avisar(self, "Não consegui salvar as configurações: %s" % erro)
        self.n.closeTeamTalk()
        self.grupo.janelas.remove(self)
        for j in self.grupo.janelas:
            j._titulo()
        if not self.grupo.janelas:
            if forum.conta.aberta():         # encerra o acesso no Clube AGB, sem segurar a saída por muito tempo
                sair = threading.Thread(target=forum.conta.encerrar, daemon=True)
                sair.start()
                sair.join(4)
            if self.grupo.reiniciar:
                os.startfile(os.path.join(pastas.BASE, "Javes_Omega.exe"), arguments="--depois-de %d" % os.getpid())
        self.Destroy()
