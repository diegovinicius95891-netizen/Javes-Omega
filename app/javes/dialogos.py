"""Janelas de diálogo. Todos os controles são nativos do Windows e têm rótulo antes."""
import ctypes
import os
import re

import wx

from . import NOME, historico, pastas, reducao, ttfile
from .relogio import Relogio
from .captura import programas_abertos
from .config import CATEGORIAS, SERVIDOR_PADRAO, juntar_lados
from .fala import EVENTOS
from .modificador import ErroVoz
from .nucleo import SONS, T, codec_padrao, pacotes_de_som, para_percentual, tamanho_legivel

BORDA = wx.ALL | wx.EXPAND


def avisar(pai, texto, titulo=NOME):
    wx.MessageBox(texto, titulo, wx.OK | wx.ICON_INFORMATION, pai)


def confirmar(pai, texto, titulo=NOME):
    return wx.MessageBox(texto, titulo, wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, pai) == wx.YES


def escolher_sim(pai, texto, titulo, sim, nao):
    """Pergunta com dois botões de nome próprio. Devolve True para o primeiro."""
    # a caixa do próprio Windows não deixaria o Tab funcionar na conversa privada aberta ao lado
    with wx.GenericMessageDialog(pai, texto, titulo, wx.YES_NO | wx.ICON_INFORMATION) as d:
        d.SetYesNoLabels(sim, nao)
        return d.ShowModal() == wx.ID_YES


def pedir_texto(pai, pergunta, titulo, valor="", senha=False, linhas=False):
    """Devolve o texto digitado, ou None se a pessoa cancelar."""
    estilo = wx.OK | wx.CANCEL | (wx.TE_PASSWORD if senha else 0) | (wx.TE_MULTILINE if linhas else 0)
    with wx.TextEntryDialog(pai, pergunta, titulo, valor, estilo) as d:
        return d.GetValue() if d.ShowModal() == wx.ID_OK else None


class Deslizante(wx.Slider):
    """Seta para baixo diminui e para cima aumenta. O Windows faz o contrário, então a
    tecla é trocada pela equivalente antes de chegar ao controle, que avisa o leitor de tela."""

    TROCAS = {wx.WXK_UP: 0x27, wx.WXK_DOWN: 0x25, wx.WXK_PAGEUP: 0x22, wx.WXK_PAGEDOWN: 0x21}

    def __init__(self, pai, valor):
        super().__init__(pai, value=int(valor), minValue=0, maxValue=100)
        self.SetPageSize(10)
        self.trocando = False
        self.Bind(wx.EVT_KEY_DOWN, self.ao_teclar)

    def ao_teclar(self, e):
        tecla = self.TROCAS.get(e.GetKeyCode())
        if self.trocando or tecla is None or e.HasModifiers():
            e.Skip()
            return
        self.trocando = True
        try:
            for mensagem in (0x100, 0x101):      # WM_KEYDOWN, WM_KEYUP
                ctypes.windll.user32.SendMessageW(ctypes.c_void_p(self.Handle), mensagem, tecla, 0)
        finally:
            self.trocando = False


class Formulario:
    """Ajuda a criar pares de rótulo e campo, na ordem que o leitor de tela precisa."""

    def __init__(self, janela, letras=True):
        self.j, self.letras = janela, letras
        self.s = wx.BoxSizer(wx.VERTICAL)

    def _letra(self, rotulo):
        """Na janela principal as letras de Alt ficam só para os menus."""
        return rotulo if self.letras else rotulo.replace("&", "")

    def rotulado(self, rotulo, criar):
        self.s.Add(wx.StaticText(self.j, label=self._letra(rotulo)), 0, wx.LEFT | wx.TOP, 6)
        c = criar()
        c.SetName(rotulo.replace("&", "").rstrip(":"))
        self.s.Add(c, 0, BORDA, 4)
        return c

    def texto(self, rotulo, valor="", senha=False, leitura=False, linhas=False):
        estilo = ((wx.TE_PASSWORD if senha else 0) | (wx.TE_READONLY if leitura else 0) |
                  (wx.TE_MULTILINE if linhas else 0))
        c = self.rotulado(rotulo, lambda: wx.TextCtrl(self.j, value=str(valor), style=estilo))
        if linhas:
            c.SetMinSize((420, 90))
        return c

    def numero(self, rotulo, valor, minimo, maximo):
        return self.rotulado(rotulo, lambda: wx.SpinCtrl(
            self.j, value=str(valor), min=minimo, max=maximo, initial=max(minimo, min(maximo, valor))))

    def escolha(self, rotulo, opcoes, indice=0):
        c = self.rotulado(rotulo, lambda: wx.Choice(self.j, choices=list(opcoes)))
        if opcoes:
            c.SetSelection(max(0, min(indice, len(opcoes) - 1)))
        return c

    def nivel(self, rotulo, valor):
        return self.rotulado(rotulo, lambda: Deslizante(self.j, valor))

    def caixa(self, rotulo, valor=False):
        c = wx.CheckBox(self.j, label=self._letra(rotulo))
        c.SetValue(bool(valor))
        self.s.Add(c, 0, BORDA, 4)
        return c

    def botao(self, rotulo, acao):
        b = wx.Button(self.j, label=self._letra(rotulo))
        b.Bind(wx.EVT_BUTTON, lambda e: acao())
        self.s.Add(b, 0, wx.ALL, 4)
        return b

    def lista(self, rotulo, itens=()):
        c = self.rotulado(rotulo, lambda: wx.ListBox(self.j, choices=list(itens), style=wx.LB_SINGLE))
        c.SetMinSize((420, 160))
        return c


class Dialogo(wx.Dialog):
    def __init__(self, pai, titulo):
        super().__init__(pai, title=titulo, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.f = Formulario(self)

    def concluir(self, botoes=wx.OK | wx.CANCEL):
        self.f.s.Add(self.CreateButtonSizer(botoes), 0, BORDA, 8)
        self.SetSizerAndFit(self.f.s)
        self.CentreOnParent()


class ListaMarcavel(wx.ListCtrl):
    """Lista com caixas de seleção nativas, que o NVDA lê como marcada ou desmarcada."""

    def __init__(self, pai, itens, desligados, rotulo):
        super().__init__(pai, style=wx.LC_REPORT | wx.LC_NO_HEADER | wx.LC_SINGLE_SEL, size=(440, 220))
        self.SetName(rotulo)
        self.EnableCheckBoxes(True)
        self.InsertColumn(0, rotulo, width=410)
        self.ids = [i for i, _ in itens]
        for n, (i, nome) in enumerate(itens):
            self.InsertItem(n, nome)
            self.CheckItem(n, i not in desligados)
        if itens:
            self.Select(0)
            self.Focus(0)

    def atual(self):
        n = self.GetFirstSelected()
        return self.ids[n] if n >= 0 else None

    def desligados(self):
        return [i for n, i in enumerate(self.ids) if not self.IsItemChecked(n)]

    def marcar_todos(self, valor):
        for n in range(len(self.ids)):
            self.CheckItem(n, valor)


# ---------------------------------------------------------------- servidores
class DialogoServidor(Dialogo):
    def __init__(self, pai, s):
        super().__init__(pai, "Servidor")
        self.s = {**SERVIDOR_PADRAO, **s}
        f, s = self.f, self.s
        self.nome = f.texto("&Nome na lista:", s["nome"])
        self.endereco = f.texto("&Endereço do servidor:", s["endereco"])
        self.tcp = f.numero("Porta &TCP:", s["tcp"], 1, 65535)
        self.udp = f.numero("Porta &UDP:", s["udp"], 1, 65535)
        self.cripto = f.caixa("Servidor &criptografado", s["criptografado"])
        self.usuario = f.texto("Nome de u&suário:", s["usuario"])
        self.senha = f.texto("Sen&ha:", s["senha"], senha=True)
        self.apelido = f.texto("&Apelido neste servidor (opcional):", s["apelido"])
        self.status = f.texto("&Mensagem de status neste servidor (opcional):", s["status_msg"])
        self.canal = f.texto("Entrar neste cana&l após conectar (opcional):", s["canal"])
        self.senha_canal = f.texto("Senha &do canal:", s["senha_canal"], senha=True)
        self.ultimo = f.caixa("&Voltar ao último canal em que estive", s["ultimo_canal"])
        self.concluir()
        self.Bind(wx.EVT_BUTTON, self.ao_ok, id=wx.ID_OK)

    def ao_ok(self, evento):
        if not self.endereco.Value.strip():
            avisar(self, "Digite o endereço do servidor.")
            self.endereco.SetFocus()
            return
        self.s.update(
            nome=self.nome.Value.strip() or self.endereco.Value.strip(),
            endereco=self.endereco.Value.strip(), tcp=self.tcp.Value, udp=self.udp.Value,
            criptografado=self.cripto.Value, usuario=self.usuario.Value.strip(), senha=self.senha.Value,
            apelido=self.apelido.Value.strip(), status_msg=self.status.Value,
            canal=self.canal.Value.strip(), senha_canal=self.senha_canal.Value,
            ultimo_canal=self.ultimo.Value)
        evento.Skip()


class DialogoConectar(Dialogo):
    def __init__(self, pai, cfg):
        super().__init__(pai, "Conectar ao servidor")
        self.cfg, self.escolhido = cfg, None
        self.lista = self.f.lista("&Servidores salvos:")
        for rotulo, acao in (("&Novo servidor...", self.novo), ("&Editar...", self.editar),
                             ("E&xcluir", self.excluir), ("&Importar arquivo .tt...", self.importar),
                             ("Importar de &outro TeamTalk instalado...", self.importar_instalado),
                             ("Ex&portar arquivo .tt...", self.exportar),
                             ("Exportar &todos para uma pasta...", self.exportar_todos)):
            self.f.botao(rotulo, acao)
        self.concluir()
        self.FindWindow(wx.ID_OK).SetLabel("&Conectar")
        self.lista.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.conectar())
        self.Bind(wx.EVT_BUTTON, lambda e: self.conectar(), id=wx.ID_OK)
        self.lista.Bind(wx.EVT_KEY_DOWN, self.ao_teclar)
        ultimo = cfg["ultimo_servidor"]
        self.atualizar(next((n for n, s in enumerate(cfg["servidores"]) if ultimo and
                             all(s[c] == ultimo[c] for c in ("endereco", "tcp", "usuario"))), 0))
        self.lista.SetFocus()

    def ao_teclar(self, e):
        if e.GetKeyCode() == wx.WXK_DELETE:
            self.excluir()
        else:
            e.Skip()

    def atualizar(self, indice=0):
        self.lista.Set([s["nome"] for s in self.cfg["servidores"]])
        if self.lista.Count:
            self.lista.SetSelection(max(0, min(indice, self.lista.Count - 1)))

    def _indice(self):
        n = self.lista.GetSelection()
        if n == wx.NOT_FOUND:
            avisar(self, "Não há servidor selecionado. Use o botão Novo servidor ou Importar arquivo .tt.")
            return None
        return n

    def novo(self):
        with DialogoServidor(self, {}) as d:
            if d.ShowModal() == wx.ID_OK:
                self.cfg["servidores"].append(d.s)
                self._gravou(len(self.cfg["servidores"]) - 1)

    def _gravou(self, indice):
        self.cfg.salvar()
        self.atualizar(indice)
        self.lista.SetFocus()

    def editar(self):
        n = self._indice()
        if n is None:
            return
        with DialogoServidor(self, self.cfg["servidores"][n]) as d:
            if d.ShowModal() == wx.ID_OK:
                self.cfg["servidores"][n] = d.s
                self._gravou(n)

    def excluir(self):
        n = self._indice()
        if n is not None and confirmar(self, "Excluir %s da lista?" % self.cfg["servidores"][n]["nome"]):
            del self.cfg["servidores"][n]
            self._gravou(n)

    def importar(self):
        with wx.FileDialog(self, "Importar arquivo .tt", wildcard="Arquivos do TeamTalk (*.tt)|*.tt",
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            caminhos = d.GetPaths()
        for caminho in caminhos:
            try:
                self.cfg["servidores"] += ttfile.ler_arquivo(caminho)
            except (OSError, ValueError) as erro:
                avisar(self, "Não consegui importar %s: %s" % (os.path.basename(caminho), erro))
        self._gravou(len(self.cfg["servidores"]) - 1)

    def importar_instalado(self):
        with wx.BusyCursor():
            achadas = ttfile.instalacoes()
        itens = [(s, "%s, %d servidor%s" % (p, len(s), "" if len(s) == 1 else "es")) for p, s in achadas]
        itens.append((None, "Escolher outra pasta..."))
        with DialogoEscolha(self, "Importar de outro TeamTalk", "&Onde estão os servidores:", itens) as d:
            if d.ShowModal() != wx.ID_OK or d.lista.Selection == wx.NOT_FOUND:
                return
            servidores = d.valores[d.lista.Selection]
        if servidores is None:
            with wx.DirDialog(self, "Pasta do outro TeamTalk") as d:
                if d.ShowModal() != wx.ID_OK:
                    return
                servidores = ttfile.ler_pasta(d.GetPath())
        novos = ttfile.sem_repetir(servidores, self.cfg["servidores"])
        if novos:
            self.cfg["servidores"] += novos
            self._gravou(len(self.cfg["servidores"]) - len(novos))
        avisar(self, "%d servidores importados. %d já estavam na lista." % (len(novos), len(servidores) - len(novos))
               if servidores else "Não encontrei servidores salvos nesta pasta.")

    def exportar_todos(self):
        lista = self.cfg["servidores"]
        if not lista or any(s["senha"] for s in lista) and not confirmar(
                self, "Os arquivos vão guardar as senhas sem proteção. Continuar?"):
            return
        with wx.DirDialog(self, "Pasta para os arquivos .tt") as d:
            if d.ShowModal() != wx.ID_OK:
                return
            pasta = d.GetPath()
        feitos, erros = 0, []
        for s in lista:
            nome = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", s["nome"]).strip(" .") or "servidor"
            caminho, n = os.path.join(pasta, nome + ".tt"), 2
            while os.path.exists(caminho):       # nunca escreve por cima de outro arquivo
                caminho, n = os.path.join(pasta, "%s %d.tt" % (nome, n)), n + 1
            try:
                ttfile.escrever_arquivo(caminho, s)
                feitos += 1
            except OSError as erro:
                erros.append("%s: %s" % (s["nome"], erro))
        avisar(self, "\n".join(["%d arquivos exportados." % feitos] + erros))

    def exportar(self):
        n = self._indice()
        if n is None:
            return
        s = self.cfg["servidores"][n]
        if s["senha"] and not confirmar(self, "O arquivo vai guardar a senha deste servidor sem proteção. Continuar?"):
            return
        with wx.FileDialog(self, "Exportar arquivo .tt", defaultFile=s["nome"] + ".tt",
                           wildcard="Arquivos do TeamTalk (*.tt)|*.tt",
                           style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as d:
            if d.ShowModal() == wx.ID_OK:
                try:
                    ttfile.escrever_arquivo(d.GetPath(), s)
                except OSError as erro:
                    avisar(self, "Não consegui salvar: %s" % erro)

    def conectar(self):
        n = self._indice()
        if n is not None:
            self.escolhido = dict(self.cfg["servidores"][n])
            self.EndModal(wx.ID_OK)


# ------------------------------------------------------------------- canais
class DialogoCanal(Dialogo):
    TIPOS = [(0x1, "Canal &permanente (fica salvo no servidor)"),
             (0x2, "&Sem interrupções (uma pessoa fala por vez)"),
             (0x4, "Sala de a&ula (o operador controla quem transmite)"),
             (0x8, "Só o &operador recebe (só ele vê e ouve os usuários)"),
             (0x10, "Sem ativação por &voz (só pressionar para falar)"),
             (0x20, "Proibir &gravação do áudio"),
             (0x40, "Canal &oculto (só entra quem sabe o nome)")]
    TAXAS = [8000, 12000, 16000, 24000, 48000]

    def __init__(self, pai, canal, novo):
        super().__init__(pai, "Criar canal" if novo else "Atualizar canal")
        self.canal, self.novo, f = canal, novo, self.f
        if novo:
            canal.audiocodec = codec_padrao()
        self.nome = f.texto("&Nome do canal:", canal.szName)
        self.topico = f.texto("&Tópico:", canal.szTopic)
        self.senha = f.texto("Sen&ha:", canal.szPassword)
        self.senha_op = f.texto("Senha de operado&r:", canal.szOpPassword)
        self.maximo = f.numero("Número &máximo de usuários:", canal.nMaxUsers, 1, 4095)
        self.cota = f.numero("&Espaço para arquivos, em KB:", canal.nDiskQuota // 1024, 0, 2_000_000_000)
        self.tipos = [(bit, f.caixa(nome, canal.uChannelType & bit)) for bit, nome in self.TIPOS]
        self.opus = canal.audiocodec.nCodec == T.Codec.OPUS_CODEC
        if self.opus:
            o = canal.audiocodec.opus
            self.uso = f.escolha("&Otimizar o áudio para:", ["Voz", "Música"],
                                 1 if o.nApplication == T.OPUS_APPLICATION_AUDIO else 0)
            self.estereo = f.escolha("Canais de á&udio:", ["Mono", "Estéreo"], o.nChannels - 1)
            self.taxa = f.escolha("Ta&xa de amostragem:", ["%d Hz" % t for t in self.TAXAS],
                                  self.TAXAS.index(o.nSampleRate) if o.nSampleRate in self.TAXAS else 4)
            self.bits = f.numero("Taxa de &bits, em kbps:", o.nBitRate // 1000, 6, 510)
            self.intervalo = f.numero("&Intervalo de transmissão, em milissegundos:", o.nTxIntervalMSec, 20, 500)
        self.fixo = f.caixa("Mesmo vo&lume de áudio para todos os usuários", canal.audiocfg.bEnableAGC)
        self.entrar = f.caixa("Entrar no &canal ao concluir", True) if novo else None
        self.concluir()
        self.Bind(wx.EVT_BUTTON, self.ao_ok, id=wx.ID_OK)

    def ao_ok(self, evento):
        nome = self.nome.Value.strip()
        if (self.novo or self.canal.nParentID) and (not nome or "/" in nome):
            avisar(self, "O canal precisa de um nome, e o nome não pode ter barra.")
            self.nome.SetFocus()
            return
        c = self.canal
        c.szName, c.szTopic, c.szPassword = nome[:511], self.topico.Value[:511], self.senha.Value[:511]
        c.szOpPassword, c.nMaxUsers, c.nDiskQuota = self.senha_op.Value[:511], self.maximo.Value, self.cota.Value * 1024
        antes = c.uChannelType
        for bit, caixa in self.tipos:
            c.uChannelType = c.uChannelType | bit if caixa.Value else c.uChannelType & ~bit
        if c.uChannelType & 0x4 and not antes & 0x4:
            # começa com todos podendo transmitir, como no cliente oficial
            c.transmitUsers[0][0], c.transmitUsers[0][1] = 0xFFF, T.StreamType.STREAMTYPE_CLASSROOM_ALL
        if self.opus:
            o = c.audiocodec.opus
            o.nApplication = T.OPUS_APPLICATION_AUDIO if self.uso.Selection else T.OPUS_APPLICATION_VOIP
            o.nChannels, o.nSampleRate = self.estereo.Selection + 1, self.TAXAS[self.taxa.Selection]
            o.nBitRate, o.nTxIntervalMSec = self.bits.Value * 1000, self.intervalo.Value
        if self.fixo.Value and not c.audiocfg.nGainLevel:
            c.audiocfg.nGainLevel = 9600
        c.audiocfg.bEnableAGC = self.fixo.Value
        evento.Skip()


class DialogoEscolha(Dialogo):
    def __init__(self, pai, titulo, rotulo, itens):
        super().__init__(pai, titulo)
        self.valores = [v for v, _ in itens]
        self.lista = self.f.lista(rotulo, [n for _, n in itens])
        if itens:
            self.lista.SetSelection(0)
        self.lista.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.EndModal(wx.ID_OK))
        self.concluir()

    def escolher(self):
        if self.ShowModal() == wx.ID_OK and self.lista.Selection != wx.NOT_FOUND:
            return self.valores[self.lista.Selection]
        return None


class DialogoOnline(Dialogo):
    """Usuários do servidor. Enter manda mensagem; a tecla Aplicações abre as opções da pessoa.
    Depois de mostrar, .uid e .comando dizem o que foi escolhido."""

    def __init__(self, pai, itens, opcoes, uid=0):
        super().__init__(pai, "Usuários online")
        self.itens, self.opcoes, self.uid, self.comando, self.ids = itens, opcoes, uid, "", []
        self.lista = self.f.lista("&Usuários. Enter manda mensagem, a tecla Aplicações abre as opções:")
        self.lista.SetMinSize((560, 260))
        self.f.botao("&Opções do usuário...", self.menu)
        self.concluir()
        self.FindWindow(wx.ID_OK).SetLabel("&Mensagem")
        self.FindWindow(wx.ID_CANCEL).SetLabel("Fechar")
        self.lista.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.escolher("mensagens"))
        self.lista.Bind(wx.EVT_CONTEXT_MENU, lambda e: self.menu())
        self.Bind(wx.EVT_BUTTON, lambda e: self.escolher("mensagens"), id=wx.ID_OK)
        self.relogio = Relogio(self, self.atualizar)
        self.atualizar()
        self.relogio.Start(1000)
        self.lista.SetFocus()

    def _atual(self):
        n = self.lista.Selection
        return self.ids[n] if n != wx.NOT_FOUND else 0

    def atualizar(self):
        """Refaz só o que mudou, para o leitor de tela não repetir a lista."""
        itens = self.itens()
        ids, textos = [i for i, _ in itens], [t for _, t in itens]
        if ids == self.ids:
            for n, texto in enumerate(textos):
                if texto != self.lista.GetString(n):
                    escolhida = self.lista.Selection
                    self.lista.SetString(n, texto)
                    self.lista.SetSelection(escolhida)
            return
        antes, posicao = self._atual() or self.uid, max(0, self.lista.Selection)
        self.ids = ids
        self.lista.Set(textos)
        if ids:
            self.lista.SetSelection(ids.index(antes) if antes in ids else min(posicao, len(ids) - 1))

    def menu(self):
        uid = self._atual()
        if not uid:
            return
        menu, ids = wx.Menu(), {}
        for comando, texto in self.opcoes(uid):
            num = wx.NewIdRef()
            ids[int(num)] = comando
            menu.Append(num, texto)
        escolha = self.lista.GetPopupMenuSelectionFromUser(menu)
        menu.Destroy()
        self.lista.SetFocus()
        if escolha in ids:
            self.escolher(ids[escolha], uid)

    def escolher(self, comando, uid=0):
        self.uid, self.comando = uid or self._atual(), comando
        if self.uid:
            self.relogio.Stop()
            self.EndModal(wx.ID_OK)


class DialogoMover(Dialogo):
    """Marca várias pessoas e escolhe um canal só para onde elas vão."""

    def __init__(self, pai, usuarios, canais, sala, nome_sala, foco, destino, dizer):
        """usuarios: [(id, texto, canal)]; canais: [(id, caminho)]; sala: o canal do botão da sala."""
        super().__init__(pai, "Mover usuários")
        self.canal_de, self.canais, self.dizer = {i: c for i, _, c in usuarios}, canais, dizer
        itens = [(i, t) for i, t, _ in usuarios]
        self.f.s.Add(wx.StaticText(self, label="&Usuários, marque com Espaço:"), 0, wx.LEFT | wx.TOP, 6)
        self.lista = ListaMarcavel(self, itens, list(self.canal_de), "Usuários, marque com Espaço")
        self.f.s.Add(self.lista, 1, BORDA, 4)
        if foco in self.lista.ids:
            n = self.lista.ids.index(foco)
            self.lista.Select(n)
            self.lista.Focus(n)
        ids = [i for i, _ in canais]
        self.destino = self.f.escolha("&Canal de destino:", [t for _, t in canais],
                                      ids.index(destino) if destino in ids else 0)
        if sala:
            self.f.botao("Selecionar todos da &sala %s" % nome_sala.replace("&", "&&"),
                         lambda: self.marcar([i for i, c in self.canal_de.items() if c == sala]))
        self.f.botao("Selecionar &todos do servidor", lambda: self.marcar(list(self.canal_de)))
        self.f.botao("&Desmarcar todos", lambda: self.marcar([]))
        self.concluir()
        self.FindWindow(wx.ID_OK).SetLabel("&Mover")
        self.Bind(wx.EVT_BUTTON, self.ao_ok, id=wx.ID_OK)
        self.lista.SetFocus()

    def marcados(self):
        return [i for n, i in enumerate(self.lista.ids) if self.lista.IsItemChecked(n)]

    def marcar(self, ids):
        for n, i in enumerate(self.lista.ids):
            self.lista.CheckItem(n, i in ids)
        self.dizer("%d marcado%s" % (len(ids), "" if len(ids) == 1 else "s"))

    def canal(self):
        return self.canais[self.destino.Selection][0]

    def ao_ok(self, e):
        if self.marcados():
            e.Skip()
        else:
            avisar(self, "Marque pelo menos um usuário com a barra de espaço.")
            self.lista.SetFocus()


class DialogoTexto(Dialogo):
    """Mostra informações em um campo de leitura, para ler linha por linha."""

    def __init__(self, pai, titulo, texto):
        super().__init__(pai, titulo)
        self.campo = self.f.texto("&Informações:", texto, leitura=True, linhas=True)
        self.campo.SetMinSize((520, 280))
        self.concluir(wx.CLOSE)
        self.SetEscapeId(wx.ID_CLOSE)
        self.campo.SetInsertionPoint(0)


# ----------------------------------------------------------------- usuários
class DialogoStatus(Dialogo):
    def __init__(self, pai, modo, mensagem):
        super().__init__(pai, "Modificar status")
        self.modo = self.f.escolha("&Modo:", ["Disponível", "Ausente", "Pergunta"], modo)
        self.mensagem = self.f.texto("M&ensagem de status:", mensagem)
        self.concluir()


class DialogoVolume(Dialogo):
    def __init__(self, pai, nucleo, usuario, nome):
        super().__init__(pai, "Volume de " + nome)
        self.n, self.uid, f = nucleo, usuario.nUserID, self.f
        self.voz = f.nivel("Volume da &voz (50 é o normal):", para_percentual(usuario.nVolumeVoice))
        self.midia = f.nivel("Volume da &mídia (50 é o normal):", para_percentual(usuario.nVolumeMediaFile))
        esq, dir_ = usuario.stereoPlaybackVoice[0], usuario.stereoPlaybackVoice[1]
        self.esq = f.caixa("Ouvir no lado &esquerdo", esq)
        self.dir = f.caixa("Ouvir no lado &direito", dir_)
        f.botao("Voltar ao &normal", self.normal)
        self.concluir(wx.CLOSE)
        self.SetEscapeId(wx.ID_CLOSE)
        self.voz.Bind(wx.EVT_SLIDER, lambda e: self.aplicar())
        self.midia.Bind(wx.EVT_SLIDER, lambda e: self.aplicar())
        self.esq.Bind(wx.EVT_CHECKBOX, lambda e: self.aplicar())
        self.dir.Bind(wx.EVT_CHECKBOX, lambda e: self.aplicar())

    def normal(self):
        self.voz.Value, self.midia.Value = 50, self.n.cfg["volume_midia_inicial"]
        self.esq.Value = self.dir.Value = True
        self.aplicar()

    def aplicar(self):
        self.n.volume_usuario(self.uid, self.voz.Value, self.midia.Value)
        self.n.estereo_usuario(self.uid, self.esq.Value, self.dir.Value)

    def valores(self):
        return [self.voz.Value, self.midia.Value, self.esq.Value, self.dir.Value]


INSCRICOES = [(0x1, "Mensagens privadas"), (0x2, "Mensagens de canal"), (0x4, "Mensagens globais"),
              (0x10, "Voz"), (0x20, "Vídeo"), (0x40, "Área de trabalho"), (0x100, "Arquivos de mídia"),
              (0x10000, "Interceptar mensagens privadas"), (0x20000, "Interceptar mensagens de canal"),
              (0x100000, "Interceptar voz"), (0x1000000, "Interceptar arquivos de mídia")]


class DialogoInscricoes(Dialogo):
    def __init__(self, pai, nome, atuais, admin):
        super().__init__(pai, "Inscrições de " + nome)
        itens = [(b, t) for b, t in INSCRICOES if admin or b < 0x10000]
        self.f.s.Add(wx.StaticText(self, label="O que eu &recebo deste usuário:"), 0, wx.ALL, 6)
        self.lista = ListaMarcavel(self, itens, [b for b, _ in itens if not atuais & b], "Inscrições")
        self.f.s.Add(self.lista, 1, BORDA, 6)
        self.concluir()

    def mudancas(self, atuais):
        desligados = self.lista.desligados()
        ligar = sum(b for b in self.lista.ids if b not in desligados and not atuais & b)
        desligar = sum(b for b in desligados if atuais & b)
        return ligar, desligar


class DialogoPerdidas(Dialogo):
    """O que chegou durante o não perturbe. Depois de fechar, .abrir diz com quem conversar."""

    def __init__(self, pai, resumo, mensagens):
        """mensagens: [(pessoa, texto)], da mais velha para a mais nova."""
        super().__init__(pai, "Enquanto você estava no não perturbe")
        self.pessoas, self.abrir = [p for p, _ in mensagens], None
        self.lista = self.f.lista(resumo + ". Enter abre a conversa:")
        self.lista.SetMinSize((560, 260))
        for _, texto in mensagens:
            acrescentar(self.lista, texto)
        self.lista.SetSelection(0)
        self.f.botao("&Abrir a conversa", self.escolher)
        self.f.botao("&Ler a mensagem inteira", self.ler)
        self.concluir(wx.CLOSE)
        self.SetEscapeId(wx.ID_CLOSE)
        self.lista.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.escolher())
        self.Bind(wx.EVT_CHAR_HOOK, self.ao_teclar)
        self.lista.SetFocus()

    def ao_teclar(self, e):
        k, na_lista = e.GetKeyCode(), self.FindFocus() is self.lista
        if na_lista and k in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            self.escolher()
        elif na_lista and k == ord("C") and e.ControlDown():
            copiar(inteiro(self.lista))
        else:
            e.Skip()

    def escolher(self):
        self.abrir = self.pessoas[max(0, self.lista.Selection)]
        self.EndModal(wx.ID_OK)

    def ler(self):
        with DialogoTexto(self, "Mensagem", inteiro(self.lista)) as d:
            d.ShowModal()


class CampoMensagem(wx.TextCtrl):
    """Enter envia. Shift Enter começa uma linha nova."""

    def __init__(self, pai, enviar):
        super().__init__(pai, style=wx.TE_MULTILINE | wx.TE_PROCESS_ENTER)
        self.SetMinSize((-1, 3 * self.GetCharHeight() + 8))
        self.enviar = enviar
        self.Bind(wx.EVT_KEY_DOWN, self.ao_teclar)

    def ao_teclar(self, e):
        k = e.GetKeyCode()
        if k in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and not e.AltDown():
            if e.ShiftDown():
                self.WriteText("\n")
            else:
                self.enviar()
        elif k == wx.WXK_TAB and not e.ControlDown():
            self.Navigate(wx.NavigationKeyEvent.IsBackward if e.ShiftDown() else wx.NavigationKeyEvent.IsForward)
        else:
            e.Skip()


def em_uma_linha(texto):
    return " ".join(texto.split("\n")).replace("\r", "") if "\n" in texto else texto


def acrescentar(lista, texto):
    """Na lista cada mensagem fica em uma linha; o texto inteiro vai junto, para copiar e para ler."""
    lista.Append(em_uma_linha(texto), texto)


def inteiro(lista):
    n = lista.GetSelection()
    return lista.GetClientData(n) if n != wx.NOT_FOUND else ""


class JanelaTransferencias(wx.Frame):
    """O andamento dos arquivos que vão e vêm. Fechar deixa tudo continuar; só o outro botão para."""

    def __init__(self, pai, texto, parar, ao_fechar, atualizar):
        super().__init__(pai, title="Transferência de arquivos", size=(560, 300))
        self.parar, self.ao_fechar, self.atualizar = parar, ao_fechar, atualizar
        p = wx.Panel(self)
        f = Formulario(p)
        self.lista = f.rotulado("&Arquivos:", lambda: ListaTransmissao(p, texto, lambda *a: None, self.falar))
        self.barra = f.rotulado("Progresso:", lambda: wx.Gauge(p, range=100))
        f.botao("&Fechar e continuar transferindo", self.Close)
        f.botao("&Parar e fechar", lambda: self.parar(None))
        p.SetSizer(f.s)
        self.Bind(wx.EVT_CHAR_HOOK, self.ao_teclar)
        self.Bind(wx.EVT_CLOSE, self.ao_sair)
        self.lista.SetFocus()

    def mostrar(self, numeros, percentual):
        if numeros != self.lista.linhas:
            self.lista.montar(numeros)
        self.lista.atualizar()
        if self.barra.Value != percentual:
            self.barra.SetValue(percentual)
            self.SetTitle("%d por cento, transferência de arquivos" % percentual)

    def falar(self, numero):
        self.atualizar()
        self.lista.atualizar(tudo=True)
        self.Parent.fala.dizer(self.lista.texto(numero), True)

    def ao_teclar(self, e):
        if e.GetKeyCode() == wx.WXK_ESCAPE or e.GetKeyCode() == ord("W") and e.ControlDown():
            self.Close()
        elif e.GetKeyCode() == wx.WXK_DELETE and self.FindFocus() is self.lista and self.lista.atual() is not None:
            self.parar(self.lista.atual())
        else:
            if e.GetKeyCode() in (wx.WXK_UP, wx.WXK_DOWN, wx.WXK_HOME, wx.WXK_END):
                self.lista.atualizar(tudo=True)          # a linha em foco não muda sozinha
            e.Skip()

    def liberar(self):
        if not self.IsEnabled():
            self.Enable()

    def ao_sair(self, e):
        self.ao_fechar()
        self.Destroy()


class DialogoBaixar(Dialogo):
    """O progresso do download da redução forte. Fechar deixa baixando."""

    def __init__(self, pai, baixador, cancelar):
        super().__init__(pai, "Baixando a redução forte")
        self.baixador, self.cancelar = baixador, cancelar
        self.barra = self.f.rotulado("Progresso:", lambda: wx.Gauge(self, range=100))
        fechar = self.f.botao("&Fechar e continuar baixando", lambda: self.EndModal(wx.ID_CANCEL))
        fechar.SetId(wx.ID_CANCEL)               # Escape faz o mesmo
        self.f.botao("&Parar de baixar", self.parar)
        self.SetSizerAndFit(self.f.s)
        self.CentreOnParent()
        self.relogio = Relogio(self, self.passo)
        self.relogio.Start(200)
        fechar.SetFocus()

    def passo(self):
        p = self.baixador.percentual
        if self.barra.Value != p:
            self.barra.SetValue(p)
            self.SetTitle("%d por cento, baixando a redução forte" % p)

    def parar(self):
        self.cancelar()
        self.EndModal(wx.ID_CANCEL)


class DialogoMicrofone(Dialogo):
    """Redução de ruído e predefinições. Cada escolha vale na hora, para a pessoa ir ouvindo."""
    SEGUNDOS = 6

    def __init__(self, pai, dono, predefinicoes):
        super().__init__(pai, "Qualidade do microfone")
        self.dono, self.cfg, self.predefinicoes = dono, dono.cfg, predefinicoes
        self.gravacao, self.gravando, self.preparando = None, False, False
        self.arquivo = os.path.join(pastas.DADOS, "teste-do-microfone.wav")
        self.reducao = self.f.escolha("&Redução de ruído:", reducao.NOMES, self.cfg["reducao"])
        nomes = [n for n, _, _ in predefinicoes]
        escolhida = self.cfg["predefinicao"]
        self.pred = self.f.escolha("&Predefinição do microfone:", ["%s: %s" % (n, c) for n, c, _ in predefinicoes],
                                   nomes.index(escolhida) if escolhida in nomes else 0)
        self.botao_gravar = self.f.botao("", self.gravar)
        self.botao_ouvir = self.f.botao("&Ouvir de novo com as escolhas de agora", lambda: self.tocar(False))
        self.botao_ouvir.Disable()
        self.botao_remover = self.f.botao("Re&mover a redução forte deste computador", self.remover)
        self.concluir(wx.CLOSE)
        self.SetEscapeId(wx.ID_CLOSE)
        self.relogio = Relogio(self, self.passo)
        self.reducao.Bind(wx.EVT_CHOICE, self.mudou_reducao)
        self.pred.Bind(wx.EVT_CHOICE, self.mudou_pred)
        self._rotulos()
        self.reducao.SetFocus()

    def _rotulos(self):
        self.botao_gravar.SetLabel("Parar a &gravação" if self.gravando else
                                   "&Gravar %d segundos e comparar" % self.SEGUNDOS)
        self.botao_remover.Show(reducao.tem_forte())
        self.Layout()

    def atualizar(self):
        """A redução mudou por fora: acabou de baixar, ou o computador não deu conta."""
        self.reducao.SetSelection(self.cfg["reducao"])
        self._rotulos()

    def mudou_reducao(self, _e):
        modo = self.reducao.Selection
        if modo == self.cfg["reducao"]:
            return
        if modo == reducao.FORTE and not reducao.tem_forte():
            # a lista avisa a mudança antes de terminar de tratar a tecla
            wx.CallAfter(self.pedir_forte)
            return
        self.dono.mudar_reducao(modo)

    def pedir_forte(self):
        if not self.dono.grupo.baixador and not confirmar(
                self, "A redução forte precisa baixar um arquivo de %s, uma vez só. Baixar agora?" % reducao.MB, self.Title):
            self.atualizar()
            return
        self.dono.baixar_forte()
        self.atualizar()
        with DialogoBaixar(self, self.dono.grupo.baixador, self.dono.parar_de_baixar) as d:
            self.dono.grupo.dialogo_baixar = d
            d.ShowModal()
            d.relogio.Stop()
            self.dono.grupo.dialogo_baixar = None
        self.reducao.SetFocus()

    def remover(self):
        if confirmar(self, "Remover a redução forte? Você pode baixar de novo quando quiser.", self.Title):
            self.reducao.SetFocus()
            self.dono.remover_forte()
            self.atualizar()

    def mudou_pred(self, _e):
        n = self.pred.Selection
        self.dono.mudar_predefinicao(self.predefinicoes[n][0] if n else "")

    # ---- gravar e ouvir
    def gravar(self):
        if self.preparando:
            return
        if self.gravando:
            self._parar_gravacao()
            self.dono.fala.dizer("Parei", True)
            return
        self.dono.tocador_teste.parar()
        nova = self.dono.gravar_teste(self.SEGUNDOS)
        if nova:
            if self.gravacao:
                self.gravacao.fechar()
            self.gravacao, self.gravando = nova, True
            self.botao_ouvir.Disable()
            self._rotulos()
            self.relogio.Start(100)
            self.dono.fala.dizer("Fale agora, por %d segundos" % self.SEGUNDOS, True)

    def _parar_gravacao(self):
        self.relogio.Stop()
        if self.gravacao:
            self.gravacao.fechar()
        self.gravacao, self.gravando = None, False
        self.dono.fim_do_teste()
        self._rotulos()

    def passo(self):
        try:
            if not self.gravacao.pronta():
                return
        except ErroVoz as erro:
            self._parar_gravacao()
            self.dono.problema("A gravação parou: %s" % erro)
            return
        self.relogio.Stop()
        self.gravacao.guardar()
        self.gravando = False
        self.dono.fim_do_teste()
        self._rotulos()
        self.botao_ouvir.Enable()
        self.tocar(True)

    def tocar(self, antes):
        if self.preparando or not self.gravacao:
            return
        self.preparando = True
        self.dono.tocador_teste.parar()
        dll, pred, ganho = reducao.caminho(self.cfg["reducao"]), max(0, self.pred.Selection), self.dono.n.ganho_do_microfone()

        def pronto(certo, erro):
            if not self:
                return
            self.preparando = False
            if erro or not self.dono.tocador_teste.tocar(self.arquivo, 100):
                self.dono.problema("Não consegui tocar a gravação" + (": " + erro if erro else ""))
                return
            avisos = ["Primeiro o som original, e depois do bipe, com as tuas escolhas" if antes else ""]
            if self.cfg["reducao"] == reducao.SIMPLES:
                avisos.append("A redução simples só funciona na sala, então aqui ela não aparece")
            elif not certo:
                avisos.append("A redução de ruído não abriu")
            if any(avisos):
                self.dono.fala.dizer(". ".join(a for a in avisos if a), True)
        self.dono._em_fundo(lambda: self.gravacao.wav(self.arquivo, dll, pred, ganho, antes), pronto)

    def encerrar(self):
        if self.gravando:
            self._parar_gravacao()
        self.relogio.Stop()
        self.dono.tocador_teste.parar()
        try:
            os.remove(self.arquivo)
        except OSError:
            pass


class JanelaPrivada(wx.Frame):
    """Conversa privada com um usuário."""

    def __init__(self, pai, uid, nome, enviar, ao_fechar, antigas=()):
        super().__init__(pai, title="Mensagens com " + nome, size=(560, 420))
        self.uid, self.enviar, self.ao_fechar, self.lendo = uid, enviar, ao_fechar, False
        p = wx.Panel(self)
        f = Formulario(p)
        self.lista = f.lista("&Conversa:")
        for linha in antigas:
            acrescentar(self.lista, linha)
        if antigas:
            self.lista.SetSelection(len(antigas) - 1)
        self.campo = f.rotulado("&Mensagem:", lambda: CampoMensagem(p, self.mandar))
        f.botao("&Enviar", self.mandar)
        p.SetSizer(f.s)
        self.Bind(wx.EVT_CHAR_HOOK, self.ao_teclar)
        self.Bind(wx.EVT_CLOSE, self.ao_sair)
        self.campo.SetFocus()

    def ao_teclar(self, e):
        if e.GetKeyCode() == wx.WXK_ESCAPE or e.GetKeyCode() == ord("W") and e.ControlDown():
            self.Close()
        elif e.GetKeyCode() == ord("C") and e.ControlDown() and self.FindFocus() is self.lista:
            copiar(inteiro(self.lista))
        elif e.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and self.FindFocus() is self.lista:
            if inteiro(self.lista):
                self.lendo = True
                try:
                    with DialogoTexto(self, "Mensagem", inteiro(self.lista)) as d:
                        d.ShowModal()
                finally:
                    self.lendo = False
        else:
            e.Skip()

    def liberar(self):
        """Uma janelinha aberta no programa trava todas as outras. A conversa não precisa esperar por ela."""
        if not self.lendo and not self.IsEnabled():
            self.Enable()

    def ao_sair(self, e):
        self.ao_fechar(self)
        self.Destroy()

    def acabou(self, aviso):
        """A pessoa ou eu desconectamos: as mensagens somem. Não fecho a janela na cara de quem está nela."""
        if self.IsActive() or self.campo.Value.strip():
            self.lista.Set([])
            self.juntar(aviso)
        else:
            self.Close()

    def juntar(self, linha):
        acrescentar(self.lista, linha)
        if self.FindFocus() is not self.lista:
            self.lista.SetSelection(self.lista.Count - 1)

    def mandar(self):
        texto = self.campo.Value.strip()
        if texto and self.enviar(self.uid, texto):
            self.campo.Clear()
        self.campo.SetFocus()


def copiar(texto):
    if texto and wx.TheClipboard.Open():
        try:
            wx.TheClipboard.SetData(wx.TextDataObject(texto))
            wx.TheClipboard.Flush()
        finally:
            wx.TheClipboard.Close()
        return True
    return False


# ---------------------------------------------------------------- histórico
class DialogoHistorico(Dialogo):
    def __init__(self, pai):
        super().__init__(pai, "Procurar no histórico")
        self.busca = self.f.rotulado("&Procurar por (vazio mostra tudo):",
                                     lambda: wx.TextCtrl(self, style=wx.TE_PROCESS_ENTER))
        self.f.botao("P&rocurar", self.procurar)
        self.lista = self.f.lista("&Resultados, do mais novo para o mais antigo:")
        self.f.botao("&Copiar mensagem", lambda: copiar(self.lista.GetStringSelection()))
        self.f.botao("&Apagar tudo que está guardado", self.apagar)
        self.concluir(wx.CLOSE)
        self.SetEscapeId(wx.ID_CLOSE)
        self.busca.Bind(wx.EVT_TEXT_ENTER, lambda e: self.procurar())
        self.busca.SetFocus()

    def apagar(self):
        if confirmar(self, "Apagar todas as mensagens guardadas neste computador? Não dá para desfazer."):
            historico.apagar()
            self.procurar()

    def procurar(self):
        nomes = {"canal": "canal %(canal)s", "privada": "privada", "global": "global"}
        linhas = ["%s: %s. %s, %s, %s" % (
            i["de"], i["texto"], nomes.get(i["tipo"], "") % i, i["servidor"], i["quando"].replace("T", " "))
            for i in historico.buscar(self.busca.Value.strip())]
        self.lista.Set(linhas or ["Nenhuma mensagem encontrada"])
        self.lista.SetSelection(0)
        self.lista.SetFocus()


# ------------------------------------------------------------------ teclas
NOMES_VK = {16: "Shift", 17: "Control", 18: "Alt", 8: "Backspace", 9: "Tab", 13: "Enter", 19: "Pause", 20: "Caps Lock", 27: "Esc", 32: "Espaço",
            33: "Page Up", 34: "Page Down", 35: "End", 36: "Home", 37: "Seta esquerda", 38: "Seta acima",
            39: "Seta direita", 40: "Seta abaixo", 44: "Print Screen", 45: "Insert", 46: "Delete",
            91: "Windows esquerdo", 92: "Windows direito", 93: "Aplicações", 144: "Num Lock",
            145: "Scroll Lock", 160: "Shift esquerdo", 161: "Shift direito", 162: "Ctrl esquerdo",
            163: "Ctrl direito", 164: "Alt esquerdo", 165: "Alt direito", 4: "Botão do meio do mouse",
            5: "Botão 4 do mouse", 6: "Botão 5 do mouse"}


def nome_teclas(codigos):
    nomes = []
    for vk in codigos:
        if vk in NOMES_VK:
            nomes.append(NOMES_VK[vk])
        elif 112 <= vk <= 135:
            nomes.append("F%d" % (vk - 111))
        elif 96 <= vk <= 105:
            nomes.append("Teclado numérico %d" % (vk - 96))
        elif 48 <= vk <= 90:
            nomes.append(chr(vk))
        else:
            nomes.append("tecla %d" % vk)
    return " + ".join(nomes) or "nenhuma"


def tecla_apertada(vk):
    return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)


# 16, 17 e 18 são os modificadores genéricos; usamos os códigos de cada lado
VKS = [4, 5, 6] + [v for v in range(8, 255) if v not in (16, 17, 18)]


class DialogoFiltrosLive(Dialogo):
    def __init__(self, pai, autores, expressoes):
        super().__init__(pai, "Filtros do Javes Live")
        self.autores = self.f.texto("&Pessoas que não quero ouvir, uma por linha:", "\n".join(autores), linhas=True)
        self.expressoes = self.f.texto("Não ler comentários &com estas palavras, uma por linha:", "\n".join(expressoes),
                                       linhas=True)
        self.concluir()
        self.autores.SetFocus()

    def resultado(self):
        def linhas(campo, tirar=""):
            return list(dict.fromkeys(filter(None, (li.strip().lstrip(tirar).casefold() for li in campo.Value.splitlines()))))
        return linhas(self.autores, "@"), linhas(self.expressoes)


class DialogoTeclas(Dialogo):
    """Grava qualquer combinação, inclusive só Ctrl direito, lendo o teclado direto do Windows."""

    def __init__(self, pai):
        super().__init__(pai, "Tecla para falar")
        self.teclas, self.comecou, self.passos, self.presas = [], False, 0, set()
        self.f.s.Add(wx.StaticText(self, label="Aperte a tecla ou a combinação para falar e depois solte. Esc cancela."),
                     0, wx.ALL, 12)
        # um painel com foco evita que Enter ou Espaço acionem um botão
        self.painel = wx.Panel(self, style=wx.WANTS_CHARS)
        self.painel.SetName("Aperte a tecla ou a combinação para falar e depois solte. Esc cancela")
        self.f.s.Add(self.painel, 0, BORDA, 4)
        self.SetSizerAndFit(self.f.s)
        self.painel.SetFocus()
        self.Bind(wx.EVT_CHAR_HOOK, lambda e: None)
        self.relogio = Relogio(self, self.verificar)
        self.relogio.Start(20)

    def verificar(self):
        self.passos += 1
        agora = [v for v in VKS if tecla_apertada(v) and v not in self.presas]
        if not self.comecou:
            # Espera soltar o atalho que abriu a janela. Alguns teclados informam uma
            # tecla presa para sempre; depois de 2 segundos ela passa a ser ignorada.
            if agora and self.passos > 100:
                self.presas = set(agora)
                agora = []
            self.comecou = not agora
        elif agora == [27] and not self.teclas:
            self.relogio.Stop()
            self.EndModal(wx.ID_CANCEL)
        elif agora:
            self.teclas += [v for v in agora if v not in self.teclas]
        elif self.teclas:
            self.teclas = juntar_lados(self.teclas)
            self.relogio.Stop()
            self.EndModal(wx.ID_OK)


class DialogoAtalho(Dialogo):
    def __init__(self, pai, comando):
        super().__init__(pai, "Atalho")
        self.tecla = None
        texto = "Aperte o novo atalho para %s. Esc cancela." % comando
        self.f.s.Add(wx.StaticText(self, label=texto), 0, wx.ALL, 12)
        painel = wx.Panel(self, style=wx.WANTS_CHARS)
        painel.SetName(texto)
        self.f.s.Add(painel, 0, BORDA, 4)
        self.SetSizerAndFit(self.f.s)
        painel.SetFocus()
        self.Bind(wx.EVT_CHAR_HOOK, self.ao_teclar)

    def ao_teclar(self, e):
        k = e.GetKeyCode()
        if k == wx.WXK_ESCAPE and not e.HasAnyModifiers():
            self.EndModal(wx.ID_CANCEL)
            return
        if k in (wx.WXK_CONTROL, wx.WXK_ALT, wx.WXK_SHIFT, wx.WXK_NONE):
            return
        texto = wx.AcceleratorEntry(e.GetModifiers(), k).ToRawString()
        funcao = wx.WXK_F1 <= k <= wx.WXK_F24
        if not funcao and not (e.ControlDown() or e.AltDown()):
            wx.Bell()       # letra sozinha atrapalharia a digitação
            return
        if texto:
            self.tecla = texto
            self.EndModal(wx.ID_OK)


# ------------------------------------------------------------- preferências
class Preferencias(wx.Dialog):
    """Guias na mesma ordem das preferências do TeamTalk."""

    SISTEMAS = [(0, "Automático"), (5, "Windows Audio Session (WASAPI)"), (2, "DirectSound"), (1, "Windows padrão (WinMM)")]

    def __init__(self, pai, cfg, nucleo, comandos):
        super().__init__(pai, title="Preferências", style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.cfg, self.n, self.comandos = cfg, nucleo, comandos
        self.caixas, self.teste = [], None
        self.atalhos = dict(cfg["atalhos"])
        self.teclas = list(cfg["ptt_teclas"])
        self.guias = wx.Notebook(self)
        for nome, montar in (("Geral", self.geral), ("Exibição", self.exibicao), ("Conexão", self.conexao),
                             ("Sistema de som", self.som), ("Eventos sonoros", self.sons),
                             ("Fala", self.fala), ("Não perturbe", self.nao_perturbe),
                             ("Atalhos", self.teclado),
                             ("Licença do SDK", self.licenca)):
            p = wx.ScrolledWindow(self.guias, style=wx.TAB_TRAVERSAL | wx.VSCROLL)
            p.SetScrollRate(0, 16)
            f = Formulario(p)
            montar(p, f)
            p.SetSizer(f.s)
            self.guias.AddPage(p, nome)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(self.guias, 1, BORDA, 6)
        s.Add(self.CreateButtonSizer(wx.OK | wx.CANCEL), 0, BORDA, 8)
        self.SetSizer(s)
        self.SetSize((620, 640))
        self.CentreOnParent()
        self.Bind(wx.EVT_BUTTON, self.ao_ok, id=wx.ID_OK)
        self.Bind(wx.EVT_BUTTON, self.ao_cancelar, id=wx.ID_CANCEL)
        self.guias.SetFocus()

    def _caixa(self, f, chave, rotulo):
        c = f.caixa(rotulo, self.cfg[chave])
        self.caixas.append((chave, c))
        return c

    def geral(self, p, f):
        c = self.cfg
        self.apelido = f.texto("&Apelido:", c["apelido"])
        self.genero = f.escolha("&Gênero:", ["Masculino", "Feminino", "Neutro"], c["genero"])
        self.status = f.texto("&Mensagem de status:", c["status_msg"])
        self.ausente = f.numero("Ficar ausente após quantos &segundos sem uso (0 desativa):",
                                c["ausente_segundos"], 0, 86400)
        self.ausente_msg = f.texto("Mensagem de status quando a&usente:", c["ausente_msg"])
        self.ptt_ativo = self._caixa(f, "ptt_ativo", "&Falar enquanto a tecla estiver apertada")
        self.botao_ptt = f.botao("", self.mudar_ptt)
        self._rotulo_ptt()
        self._caixa(f, "ptt_trava", "Apertar uma vez para falar e outra para &parar")

    def _rotulo_ptt(self):
        self.botao_ptt.SetLabel("&Tecla para falar: %s. Alterar..." % nome_teclas(self.teclas))

    def mudar_ptt(self):
        with DialogoTeclas(self) as d:
            if d.ShowModal() == wx.ID_OK:
                self.teclas = d.teclas
                self.ptt_ativo.Value = True      # quem escolhe a tecla quer usar a tecla
                self._rotulo_ptt()
        self.botao_ptt.SetFocus()

    def exibicao(self, p, f):
        for chave, rotulo in (
                ("mostrar_contagem", "Mostrar o número de &usuários nos canais"),
                ("mostrar_login", "Mostrar o nome de usuário no lugar do &apelido"),
                ("mostrar_status", "Mostrar o &status das pessoas na árvore"),
                ("mostrar_topico", "Mostrar o &tópico dos canais na árvore"),
                ("mostrar_falando", "Mostrar na árvore quem está &falando"),
                ("expandir_canais", "&Expandir os canais ao conectar"),
                ("mostrar_hora", "Mostrar a &hora nas mensagens"),
                ("abrir_privada", "A&brir uma janela ao receber mensagem privada"),
                ("mostrar_motd", "Abrir uma janela com a mensagem do &dia do servidor"),
                ("lista_ao_iniciar", "Abrir a &lista de servidores ao iniciar"),
                ("confirmar_saida", "&Perguntar antes de sair do programa"),
                ("salvar_historico", "Guardar as mensagens de canal e globais neste &computador")):
            self._caixa(f, chave, rotulo)
        self.mostrar_genero = f.escolha("&Gênero das pessoas na sala:", ["Não mostrar", "Em texto", "Em emoji"],
                                        self.cfg["mostrar_genero"])

    def conexao(self, p, f):
        self._caixa(f, "atualizar_sozinho", "Atualização automática: &baixar sozinho as versões novas do programa")
        self._caixa(f, "conectar_ultimo", "Conectar ao ú&ltimo servidor ao iniciar")
        self._caixa(f, "reconectar", "&Reconectar se a conexão cair")
        self._caixa(f, "entrar_raiz", "Entrar no canal &principal ao conectar")
        f.s.Add(wx.StaticText(p, label="O que &receber dos usuários ao conectar:"), 0, wx.ALL, 6)
        itens = [(b, t) for b, t in INSCRICOES if b < 0x10000]
        self.inscricoes = ListaMarcavel(p, itens, [b for b, _ in itens if not self.cfg["inscricoes"] & b],
                                        "O que receber dos usuários ao conectar")
        f.s.Add(self.inscricoes, 0, BORDA, 6)
        self.tcp = f.numero("Porta &TCP local (0 é automática):", self.cfg["porta_tcp_local"], 0, 65535)
        self.udp = f.numero("Porta &UDP local (0 é automática):", self.cfg["porta_udp_local"], 0, 65535)

    def som(self, p, f):
        ids = [i for i, _ in self.SISTEMAS]
        atual = self.cfg["sistema_som"]
        self.sistema = f.escolha("&Sistema de som:", [n for _, n in self.SISTEMAS],
                                 ids.index(atual) if atual in ids else 0)
        self.entrada = f.escolha("Dispositivo de &entrada (microfone):", [])
        self.saida = f.escolha("Dispositivo de saí&da:", [])
        self.listar_dispositivos(self.cfg["entrada_uid"], self.cfg["saida_uid"])
        self.sistema.Bind(wx.EVT_CHOICE, lambda e: self.listar_dispositivos())
        f.botao("&Atualizar os dispositivos de som agora", self.atualizar_dispositivos)
        self.botao_teste = f.botao("&Testar: ouvir o meu microfone", self.testar)
        self._caixa(f, "cancelar_eco", "Cancelamento de &eco")
        self._caixa(f, "ganho_automatico", "Ganho automático do &microfone")
        f.botao("Redução de &ruído e predefinições do microfone...", self.qualidade)
        self.midia = f.nivel("&Volume da mídia que eu ouço, dos outros e a minha (50 é o normal):",
                             self.cfg["volume_midia_inicial"])

    def qualidade(self):
        """O que muda ali vale na hora, e não depende do OK daqui."""
        self.parar_teste()
        self.Parent.cmd_qualidade_mic(self)

    def listar_dispositivos(self, entrada_uid="", saida_uid=""):
        sistema = self.SISTEMAS[self.sistema.Selection][0]
        for escolha, canais, uid, attr in ((self.entrada, "nMaxInputChannels", entrada_uid, "uids_e"),
                                           (self.saida, "nMaxOutputChannels", saida_uid, "uids_s")):
            nomes, uids = ["Dispositivo padrão do Windows"], [""]
            for d in self.n.dispositivos():
                if getattr(d, canais) > 0 and d.nSoundSystem == (sistema or 5):
                    nomes.append(d.szDeviceName)
                    uids.append(d.szDeviceID or d.szDeviceName)
            escolha.Set(nomes)
            if uid and uid not in uids:
                escolha.Append("Dispositivo salvo, agora desconectado")
                uids.append(uid)
            escolha.SetSelection(uids.index(uid) if uid in uids else 0)
            setattr(self, attr, uids)

    def atualizar_dispositivos(self):
        self.parar_teste()
        # reabre os aparelhos, porque reiniciar o sistema de som fecha os que estavam abertos
        antes = set(self.uids_e + self.uids_s)
        self.n.iniciar_som()
        self.relistar()
        novos = [e.GetString(n) for e, uids in ((self.entrada, self.uids_e), (self.saida, self.uids_s))
                 for n, uid in enumerate(uids) if uid not in antes]
        quantos = [sum(not s.startswith("Dispositivo salvo") for s in e.GetStrings()) - 1 for e in (self.entrada, self.saida)]
        self.Parent.fala.dizer("Atualizado. Microfones: %d. Saídas: %d%s" % (
            *quantos, ". Novos: " + ", ".join(novos) if novos else ""), True)

    def relistar(self):
        """A lista mudou, e o que estava escolhido continua."""
        self.listar_dispositivos(self.uids_e[self.entrada.Selection], self.uids_s[self.saida.Selection])

    def _aparelho(self, uids, escolha, entrada):
        uid = uids[escolha.Selection]
        for d in self.n.dispositivos():
            if uid and (d.szDeviceID or d.szDeviceName) == uid and \
                    (d.nMaxInputChannels if entrada else d.nMaxOutputChannels) > 0:
                return d
        return self.n.entrada if entrada else self.n.saida

    def testar(self):
        if self.teste:
            self.parar_teste()
            return
        ent = self._aparelho(self.uids_e, self.entrada, True)
        sai = self._aparelho(self.uids_s, self.saida, False)
        if ent and sai:
            self.teste = T._StartSoundLoopbackTest(ent.nDeviceID, sai.nDeviceID,
                                                   sai.nDefaultSampleRate or 48000, 1, False, None)
        if self.teste:
            self.botao_teste.SetLabel("Parar o &teste")
        else:
            avisar(self, "Não consegui testar estes dispositivos.")

    def parar_teste(self):
        if self.teste:
            T._CloseSoundLoopbackTest(self.teste)
            self.teste = None
            self.botao_teste.SetLabel("&Testar: ouvir o meu microfone")

    def sons(self, p, f):
        self._caixa(f, "sons_ativos", "&Tocar eventos sonoros")
        self.sons_volume = f.nivel("&Volume dos eventos sonoros:", self.cfg["sons_volume"])
        self.pacotes = [""] + pacotes_de_som()
        self.pacote = f.escolha("&Pacote de sons:", ["Padrão do TeamTalk"] + self.pacotes[1:],
                                self.pacotes.index(self.cfg["sons_pacote"])
                                if self.cfg["sons_pacote"] in self.pacotes else 0)
        f.s.Add(wx.StaticText(p, label="&Eventos com som:"), 0, wx.ALL, 6)
        self.lista_sons = ListaMarcavel(p, [(i, n) for i, _, n in SONS], self.cfg["sons_desligados"],
                                        "Eventos com som")
        f.s.Add(self.lista_sons, 0, BORDA, 6)
        f.botao("&Ouvir o som selecionado", self.ouvir)
        f.botao("&Ligar todos", lambda: self.lista_sons.marcar_todos(True))
        f.botao("&Desligar todos", lambda: self.lista_sons.marcar_todos(False))

    def ouvir(self):
        antes = self.cfg["sons_volume"], self.cfg["sons_pacote"]
        self.cfg["sons_volume"], self.cfg["sons_pacote"] = self.sons_volume.Value, self.pacotes[self.pacote.Selection]
        if self.lista_sons.atual():
            self.n.tocar(self.lista_sons.atual(), sempre=True)
        self.cfg["sons_volume"], self.cfg["sons_pacote"] = antes

    def fala(self, p, f):
        self._caixa(f, "fala_ativa", "&Falar os eventos pelo NVDA")
        self._caixa(f, "fala_interrompe", "Um novo evento &interrompe a fala anterior")
        f.s.Add(wx.StaticText(p, label="&Eventos falados:"), 0, wx.ALL, 6)
        self.lista_falas = ListaMarcavel(p, EVENTOS, self.cfg["falas_desligadas"], "Eventos falados")
        f.s.Add(self.lista_falas, 0, BORDA, 6)
        f.botao("&Ligar todos", lambda: self.lista_falas.marcar_todos(True))
        f.botao("&Desligar todos", lambda: self.lista_falas.marcar_todos(False))

    def nao_perturbe(self, p, f):
        c = self.cfg
        self.np_status = f.texto("Mensagem de &status com o não perturbe ativado:", c["np_status"])
        self._caixa(f, "np_responder", "&Responder sozinho a quem me mandar mensagem privada")
        self.np_resposta = f.texto("Mensagem &automática:", c["np_resposta"])
        self.np_repetir = f.numero("Se a mesma pessoa escrever de novo, repetir a mensagem automática depois de "
                                   "quantos &segundos (0 responde uma vez só):", c["np_repetir"], 0, 86400)
        self._caixa(f, "np_resumo", "&Ao desativar, mostrar as mensagens privadas que chegaram")
        self.np_listas = {}
        for chave, rotulo in (("np_receber", "Com o não perturbe ativado, quero receber:"),
                              ("normal_receber", "Com o não perturbe desativado, quero receber:")):
            f.s.Add(wx.StaticText(p, label=rotulo), 0, wx.ALL, 6)
            lista = self.np_listas[chave] = ListaMarcavel(
                p, CATEGORIAS, [i for i, _ in CATEGORIAS if i not in c[chave]], rotulo.rstrip(":"))
            f.s.Add(lista, 0, BORDA, 6)
            quando = "ativado" if chave == "np_receber" else "desativado"
            f.botao("Selecionar tudo, " + quando, lambda li=lista: li.marcar_todos(True))
            f.botao("Desmarcar tudo, " + quando, lambda li=lista: li.marcar_todos(False))

    def teclado(self, p, f):
        self.lista_atalhos = f.lista("&Comandos e atalhos:")
        self.lista_atalhos.SetMinSize((440, 320))
        self.listar_atalhos()
        self.lista_atalhos.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.mudar_atalho())
        f.botao("&Alterar atalho...", self.mudar_atalho)
        f.botao("&Remover atalho", lambda: self.definir_atalho(""))
        f.botao("&Voltar este ao padrão", lambda: self.definir_atalho(None))

    def listar_atalhos(self, indice=0):
        self.lista_atalhos.Set(["%s: %s" % (nome, self.atalhos.get(i, padrao) or "sem atalho")
                                for i, nome, padrao in self.comandos])
        self.lista_atalhos.SetSelection(indice)

    def definir_atalho(self, tecla):
        n = self.lista_atalhos.Selection
        if n == wx.NOT_FOUND:
            return
        ident, _, padrao = self.comandos[n]
        if tecla:
            for outro, nome, pad in self.comandos:
                if outro != ident and self.atalhos.get(outro, pad).lower() == tecla.lower():
                    avisar(self, "Este atalho já é usado em %s." % nome)
                    return
        if tecla is None or tecla == padrao:
            self.atalhos.pop(ident, None)
        else:
            self.atalhos[ident] = tecla
        self.listar_atalhos(n)
        self.lista_atalhos.SetFocus()

    def mudar_atalho(self):
        n = self.lista_atalhos.Selection
        if n == wx.NOT_FOUND:
            return
        with DialogoAtalho(self, self.comandos[n][1]) as d:
            if d.ShowModal() == wx.ID_OK:
                self.definir_atalho(d.tecla)

    def licenca(self, p, f):
        f.texto("Sobre a &licença:", "O programa usa o SDK do TeamTalk, da BearWare.dk. Sem licença, o SDK "
                "funciona em modo de teste por 30 dias. Para continuar depois disso, ou para distribuir o "
                "programa, compre uma licença com contact@bearware.dk e digite os dados abaixo. "
                "A mudança vale quando você abrir o programa de novo.", leitura=True, linhas=True)
        self.lic_nome = f.texto("&Nome de registro:", self.cfg["licenca_nome"])
        self.lic_chave = f.texto("&Chave:", self.cfg["licenca_chave"], senha=True)

    def ao_cancelar(self, e):
        self.parar_teste()
        e.Skip()

    def ao_ok(self, e):
        self.parar_teste()
        c = self.cfg
        for chave, caixa in self.caixas:
            c[chave] = caixa.Value
        for chave, lista in self.np_listas.items():
            c[chave] = [i for i in lista.ids if i not in lista.desligados()]
        c.update(
            apelido=self.apelido.Value.strip() or "Sem nome", genero=self.genero.Selection,
            mostrar_genero=self.mostrar_genero.Selection,
            status_msg=self.status.Value, ausente_segundos=self.ausente.Value,
            ausente_msg=self.ausente_msg.Value, np_status=self.np_status.Value,
            np_resposta=self.np_resposta.Value, np_repetir=self.np_repetir.Value, ptt_teclas=self.teclas,
            inscricoes=sum(b for b in self.inscricoes.ids if b not in self.inscricoes.desligados()),
            porta_tcp_local=self.tcp.Value, porta_udp_local=self.udp.Value,
            sistema_som=self.SISTEMAS[self.sistema.Selection][0],
            entrada_uid=self.uids_e[self.entrada.Selection], saida_uid=self.uids_s[self.saida.Selection],
            volume_midia_inicial=self.midia.Value, sons_volume=self.sons_volume.Value,
            sons_pacote=self.pacotes[self.pacote.Selection], sons_desligados=self.lista_sons.desligados(),
            falas_desligadas=self.lista_falas.desligados(), atalhos=self.atalhos,
            licenca_nome=self.lic_nome.Value.strip(), licenca_chave=self.lic_chave.Value.strip())
        e.Skip()


class DialogoGravar(Dialogo):
    FORMATOS = [(2, "WAV"), (6, "MP3 128 kbps"), (7, "MP3 256 kbps"), (8, "MP3 320 kbps")]

    def __init__(self, pai, cfg):
        super().__init__(pai, "Gravar conversas em disco")
        self.pasta = self.f.texto("&Pasta:", cfg["gravar_pasta"])
        self.f.botao("Pr&ocurar pasta...", self.procurar)
        ids = [i for i, _ in self.FORMATOS]
        self.formato = self.f.escolha("&Formato:", [n for _, n in self.FORMATOS],
                                      ids.index(cfg["gravar_formato"]) if cfg["gravar_formato"] in ids else 0)
        self.modo = self.f.escolha("&Modo:", ["Tudo em um arquivo só", "Um arquivo para cada fala de cada usuário"],
                                   1 if cfg["gravar_separado"] else 0)
        self.concluir()
        self.FindWindow(wx.ID_OK).SetLabel("&Começar a gravar")
        self.Bind(wx.EVT_BUTTON, self.ao_ok, id=wx.ID_OK)

    def procurar(self):
        with wx.DirDialog(self, "Pasta das gravações", self.pasta.Value) as d:
            if d.ShowModal() == wx.ID_OK:
                self.pasta.Value = d.GetPath()

    def ao_ok(self, e):
        if not os.path.isdir(self.pasta.Value):
            avisar(self, "Escolha uma pasta que exista.")
            self.pasta.SetFocus()
        else:
            e.Skip()


class DialogoPropriedades(wx.Dialog):
    LIMITES = [("nMaxVoiceTxPerSecond", "&Voz, em KB por segundo (0 é sem limite):"),
               ("nMaxMediaFileTxPerSecond", "&Música e mídia, em KB por segundo (0 é sem limite):"),
               ("nMaxVideoCaptureTxPerSecond", "&Câmera, em KB por segundo (0 é sem limite):"),
               ("nMaxDesktopTxPerSecond", "&Tela compartilhada, em KB por segundo (0 é sem limite):"),
               ("nMaxTotalTxPerSecond", "T&udo somado, em KB por segundo (0 é sem limite):")]
    REGISTRO = [(1 << n, nome) for n, nome in enumerate((
        "Usuário conectou", "Usuário desconectou", "Usuário entrou com a conta", "Usuário saiu da conta",
        "Login errado", "Conexão de usuário perdida", "Usuário chutado", "Usuário banido", "Usuário desbanido",
        "Usuário mudou apelido ou status", "Usuário entrou em canal", "Usuário saiu de canal", "Usuário movido",
        "Mensagens privadas", "Mensagens de programas", "Mensagens de canal", "Mensagens globais",
        "Canal criado", "Canal alterado", "Canal excluído", "Arquivo enviado", "Arquivo baixado",
        "Arquivo excluído", "Propriedades do servidor alteradas", "Configuração do servidor salva"))]

    def __init__(self, pai, p, editar):
        super().__init__(pai, title="Propriedades do servidor", style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.p, self.editar, self.numeros = p, editar, []
        self.guias = wx.Notebook(self)
        for nome, montar in (("Geral", self.geral), ("Limites", self.limites), ("Registro", self.registro)):
            painel = wx.Panel(self.guias)
            f = Formulario(painel)
            montar(painel, f)
            painel.SetSizer(f.s)
            self.guias.AddPage(painel, nome)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(self.guias, 1, BORDA, 6)
        s.Add(self.CreateButtonSizer(wx.OK | wx.CANCEL if editar else wx.CLOSE), 0, BORDA, 8)
        self.SetSizerAndFit(s)
        self.CentreOnParent()
        if not editar:
            self.SetEscapeId(wx.ID_CLOSE)
        self.nome.SetFocus()

    def _numero(self, f, campo, rotulo, maximo, divisor=1):
        c = f.numero(rotulo, getattr(self.p, campo) // divisor, 0, maximo)
        c.Enable(self.editar)
        self.numeros.append((campo, c, divisor, c.Value))

    def geral(self, painel, f):
        p, editar = self.p, self.editar
        self.nome = f.texto("&Nome do servidor:", p.szServerName, leitura=not editar)
        self.motd = f.texto("Mensagem do &dia:", p.szMOTDRaw if editar else p.szMOTD, leitura=not editar, linhas=True)
        self.auto = f.caixa("&Salvar as mudanças automaticamente", p.bAutoSave)
        self.auto.Enable(editar)
        f.texto("&Versão do servidor:", "%s, protocolo %s" % (p.szServerVersion, p.szServerProtocolVersion), leitura=True)
        f.texto("&Portas:", "TCP %d, UDP %d" % (p.nTcpPort, p.nUdpPort), leitura=True)

    def limites(self, painel, f):
        self._numero(f, "nMaxUsers", "Número má&ximo de usuários:", 4095)
        self._numero(f, "nMaxLoginAttempts", "Logins errados antes de &banir o IP (0 desativa):", 10000)
        self._numero(f, "nMaxLoginsPerIPAddress", "Logins por &endereço IP (0 é sem limite):", 10000)
        self._numero(f, "nLoginDelayMSec", "Espera entre logins do mesmo &IP, em milissegundos (0 desativa):", 600000)
        self._numero(f, "nUserTimeout", "&Segundos sem resposta até derrubar um usuário:", 86400)
        for campo, rotulo in self.LIMITES:
            self._numero(f, campo, rotulo, 2_000_000, 1024)

    def registro(self, painel, f):
        rotulo = "O que o servidor anota no arquivo de registro"
        f.s.Add(wx.StaticText(painel, label=rotulo + ":"), 0, wx.ALL, 6)
        self.eventos = ListaMarcavel(painel, self.REGISTRO,
                                     [b for b, _ in self.REGISTRO if not self.p.uServerLogEvents & b], rotulo)
        self.eventos.Enable(self.editar)
        f.s.Add(self.eventos, 1, BORDA, 6)

    def aplicar(self):
        p = self.p
        p.szServerName, p.szMOTDRaw, p.bAutoSave = self.nome.Value[:511], self.motd.Value[:511], self.auto.Value
        for campo, c, divisor, antes in self.numeros:
            if c.Value != antes:             # o que não foi mexido mantém o valor exato
                setattr(p, campo, c.Value * divisor)
        conhecidos = sum(b for b, _ in self.REGISTRO)
        p.uServerLogEvents = p.uServerLogEvents & ~conhecidos | (conhecidos - sum(self.eventos.desligados()))


def texto_canal(canal, caminho, usuarios):
    linhas = ["Nome: " + (canal.szName or "canal principal"), "Caminho: " + caminho,
              "Tópico: " + (canal.szTopic or "nenhum"), "Usuários: %d de %d" % (usuarios, canal.nMaxUsers),
              "Com senha: " + ("sim" if canal.bPassword else "não"),
              "Espaço para arquivos: " + tamanho_legivel(canal.nDiskQuota)]
    c = canal.audiocodec
    if c.nCodec == T.Codec.OPUS_CODEC:
        o = c.opus
        linhas.append("Áudio: Opus, %d Hz, %s, %d kbps, para %s" % (
            o.nSampleRate, "estéreo" if o.nChannels == 2 else "mono", o.nBitRate // 1000,
            "música" if o.nApplication == T.OPUS_APPLICATION_AUDIO else "voz"))
    else:
        linhas.append("Áudio: " + {0: "nenhum", 1: "Speex", 2: "Speex VBR"}.get(c.nCodec, "desconhecido"))
    for bit, nome in DialogoCanal.TIPOS:
        if canal.uChannelType & bit:
            linhas.append(nome.replace("&", ""))
    return "\n".join(linhas)


# -------------------------------------------------------------- transmissão
class DialogoPrograma(Dialogo):
    """Escolhe um programa aberto para transmitir."""

    def __init__(self, pai):
        super().__init__(pai, "Transmitir o áudio de um programa")
        self.lista = self.f.lista("&Programas abertos:")
        self.microfone = self.f.caixa("Transmitir também o meu &microfone", True)
        self.f.botao("&Atualizar a lista", self.atualizar)
        self.concluir()
        self.lista.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.EndModal(wx.ID_OK))
        self.Bind(wx.EVT_BUTTON, self.ao_ok, id=wx.ID_OK)
        self.atualizar()

    def atualizar(self):
        self.programas = programas_abertos()
        self.lista.Set([n for _, n in self.programas])
        if self.programas:
            self.lista.SetSelection(0)
        self.lista.SetFocus()

    def ao_ok(self, e):
        if self.lista.Selection == wx.NOT_FOUND:
            avisar(self, "Nenhum programa selecionado.")
        else:
            e.Skip()

    def escolhido(self):
        return self.programas[self.lista.Selection]


# ------------------------------------------------------------------- fórum
class DialogoEnvio(Dialogo):
    """Janela que só fecha quando o servidor confirma. Se falhar, o que foi escrito continua nela."""

    def __init__(self, pai, titulo, dizer, em_fundo):
        super().__init__(pai, titulo)
        self.dizer, self.em_fundo, self.resultado, self.ocupada = dizer, em_fundo, None, False

    def pronta(self, rotulo, foco):
        self.concluir()
        self.FindWindow(wx.ID_OK).SetLabel(rotulo)
        self.Bind(wx.EVT_BUTTON, lambda e: self.confirmar(), id=wx.ID_OK)
        self.Bind(wx.EVT_BUTTON, self.ao_cancelar, id=wx.ID_CANCEL)
        self.Bind(wx.EVT_CLOSE, self.ao_cancelar)
        foco.SetFocus()

    def ao_cancelar(self, _e):
        """O que já saiu não volta: fechar no meio faria a pessoa mandar duas vezes."""
        if self.ocupada:
            self.dizer("Ainda estou esperando a resposta do Clube AGB")
        else:
            self.EndModal(wx.ID_CANCEL)

    def confirmar(self):
        raise NotImplementedError

    def faltou(self, campo, texto):
        self.dizer(texto)
        campo.SetFocus()

    def mandar(self, funcao, aviso, foco):
        if self.ocupada:
            return
        self.ocupada = True
        self.dizer(aviso)

        def chegou(resultado, erro):
            if not self:                 # a pessoa fechou a janela
                return
            self.ocupada = False
            if erro:
                avisar(self, erro + ".", self.Title)
                foco.SetFocus()
                return
            self.resultado = resultado
            self.EndModal(wx.ID_OK)
        self.em_fundo(funcao, chegou)


class DialogoEntrarClube(DialogoEnvio):
    def __init__(self, pai, dizer, em_fundo, conta, permissoes, email):
        super().__init__(pai, "Entrar com o Clube AGB", dizer, em_fundo)
        self.conta = conta
        self.f.texto("&O que você autoriza:", "Este programa vai poder: %s.\nA tua senha vai direto para o Clube "
                     "AGB. Se você continuar conectado, ela fica guardada neste computador, protegida pela tua "
                     "conta do Windows, até você sair da conta." % "; ".join(permissoes), leitura=True, linhas=True)
        self.email = self.f.texto("&E-mail da conta do Clube AGB:", email)
        self.senha = self.f.texto("&Senha:", senha=True)
        self.continuar = self.f.caixa("&Continuar conectado neste computador", True)
        self.pronta("&Autorizar e entrar", self.senha if email else self.email)

    def confirmar(self):
        email, senha = self.email.Value.strip(), self.senha.Value
        if not email:
            self.faltou(self.email, "Falta o e-mail")
        elif not senha:
            self.faltou(self.senha, "Falta a senha")
        elif not self.ocupada:
            self.senha.Clear()
            guardar = (email, senha) if self.continuar.Value else None

            def entrar():
                self.conta.entrar(email, senha)
                self.conta.guardada = guardar
            self.mandar(entrar, "Entrando", self.senha)


class DialogoRegras(DialogoEnvio):
    def __init__(self, pai, dizer, em_fundo, conta, versao, sha, texto):
        super().__init__(pai, "Regras do fórum", dizer, em_fundo)
        self.conta, self.sha = conta, sha
        self.regras = self.f.texto("&Leia antes de participar, versão %s:" % versao, texto, leitura=True, linhas=True)
        self.regras.SetMinSize((560, 320))
        self.pronta("Li e &aceito as regras", self.regras)
        self.regras.SetInsertionPoint(0)

    def confirmar(self):
        self.mandar(lambda: self.conta.aceitar(self.sha), "Registrando", self.regras)


class DialogoEscreverForum(DialogoEnvio):
    """Resposta ou tópico novo. Enter faz uma linha nova; Control Enter envia."""

    def __init__(self, pai, titulo, dizer, em_fundo, enviar, limites, com_titulo, rascunho):
        super().__init__(pai, titulo, dizer, em_fundo)
        self.enviar, self.limites = enviar, limites
        self.titulo = self.f.texto("&Título:", rascunho[0]) if com_titulo else None
        self.texto = self.f.texto("&Mensagem. Control Enter envia:", rascunho[1], linhas=True)
        self.texto.SetMinSize((560, 240))
        self.pronta("&Enviar", self.titulo or self.texto)
        self.Bind(wx.EVT_CHAR_HOOK, self.ao_teclar)

    def ao_teclar(self, e):
        if e.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and e.ControlDown():
            self.confirmar()
        else:
            e.Skip()

    def rascunho(self):
        return self.titulo.Value if self.titulo else "", self.texto.Value

    def confirmar(self):
        titulo, texto = (t.strip() for t in self.rascunho())
        if self.titulo and not titulo:
            self.faltou(self.titulo, "Falta o título")
        elif len(titulo) > self.limites[0]:
            self.faltou(self.titulo, "O título passou de %d letras" % self.limites[0])
        elif not texto:
            self.faltou(self.texto, "Falta a mensagem")
        elif len(texto) > self.limites[1]:
            self.faltou(self.texto, "A mensagem passou de %d letras" % self.limites[1])
        else:
            self.mandar(lambda: self.enviar(titulo, texto), "Enviando", self.texto)


class ListaTransmissao(wx.ListBox):
    """A lista da transmissão, a do modificador de voz e a do Javes Live. Setas para cima e para baixo andam nos itens;
    para a esquerda e a direita mudam o valor; Enter aciona. Control com seta para cima
    ou para baixo muda o volume na sala de qualquer linha, e com Shift junto, o volume para mim."""

    def __init__(self, pai, texto, ajustar, acionar):
        super().__init__(pai, style=wx.LB_SINGLE | wx.WANTS_CHARS)
        self.texto, self.ajustar, self.acionar, self.linhas = texto, ajustar, acionar, []
        self.Bind(wx.EVT_KEY_DOWN, self.ao_teclar)
        self.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.acionar(self.atual()))

    def atual(self):
        n = self.GetSelection()
        return self.linhas[n] if 0 <= n < len(self.linhas) else None

    def montar(self, linhas):
        antes = self.atual()
        self.linhas = linhas
        self.Set([self.texto(li) for li in linhas])
        if linhas:
            self.SetSelection(linhas.index(antes) if antes in linhas else 0)

    def atualizar(self, tudo=False):
        """Troca os textos que mudaram. A linha em foco só muda por ação da pessoa,
        senão o leitor de tela repetiria o tempo a cada segundo."""
        com_foco = self.HasFocus()
        for n, li in enumerate(self.linhas):
            if com_foco and not tudo and n == self.GetSelection():
                continue
            texto = self.texto(li)
            if texto != self.GetString(n):
                escolhida = self.GetSelection()
                self.SetString(n, texto)
                if self.GetSelection() != escolhida:
                    self.SetSelection(escolhida)

    def ao_teclar(self, e):
        k = e.GetKeyCode()
        if k in (wx.WXK_LEFT, wx.WXK_RIGHT) and not e.AltDown():
            self.ajustar(self.atual(), 1 if k == wx.WXK_RIGHT else -1, e.ControlDown())
        elif k in (wx.WXK_UP, wx.WXK_DOWN) and e.ControlDown():
            self.ajustar("volume_eu" if e.ShiftDown() else "volume", 1 if k == wx.WXK_UP else -1, False)
        elif k in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER, wx.WXK_SPACE):
            self.acionar(self.atual())
        elif k == wx.WXK_TAB:
            self.Navigate(wx.NavigationKeyEvent.IsBackward if e.ShiftDown() else wx.NavigationKeyEvent.IsForward)
        else:
            e.Skip()
