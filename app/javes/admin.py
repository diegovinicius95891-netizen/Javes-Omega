"""Janelas de quem administra o servidor: contas de usuário e banidos.

Cada janela pede as coisas ao servidor pela janela principal e continua aberta. A lista é
refeita quando ele confirma, então o que aparece é sempre o que está valendo lá.
"""
from datetime import datetime

import wx

from . import dialogos as D
from .nucleo import T

R, B = T.UserRight, T.BanType
DIREITOS = [
    (R.USERRIGHT_MULTI_LOGIN, "Entrar várias vezes ao mesmo tempo com a mesma conta"),
    (R.USERRIGHT_VIEW_ALL_USERS, "Ver os usuários de todos os canais"),
    (R.USERRIGHT_VIEW_HIDDEN_CHANNELS, "Ver os canais ocultos"),
    (R.USERRIGHT_CREATE_TEMPORARY_CHANNEL, "Criar canais temporários"),
    (R.USERRIGHT_MODIFY_CHANNELS, "Criar, mudar e excluir qualquer canal"),
    (R.USERRIGHT_TEXTMESSAGE_USER, "Enviar mensagens privadas"),
    (R.USERRIGHT_TEXTMESSAGE_CHANNEL, "Enviar mensagens de canal"),
    (R.USERRIGHT_TEXTMESSAGE_BROADCAST, "Enviar mensagens globais"),
    (R.USERRIGHT_TRANSMIT_VOICE, "Transmitir voz"),
    (R.USERRIGHT_RECORD_VOICE, "Gravar conversas"),
    (R.USERRIGHT_TRANSMIT_MEDIAFILE_AUDIO, "Transmitir música e outros áudios"),
    (R.USERRIGHT_TRANSMIT_MEDIAFILE_VIDEO, "Transmitir arquivos de vídeo"),
    (R.USERRIGHT_TRANSMIT_VIDEOCAPTURE, "Transmitir a câmera"),
    (R.USERRIGHT_TRANSMIT_DESKTOP, "Compartilhar a tela"),
    (R.USERRIGHT_TRANSMIT_DESKTOPINPUT, "Controlar a tela que outra pessoa compartilha"),
    (R.USERRIGHT_UPLOAD_FILES, "Enviar arquivos para o canal"),
    (R.USERRIGHT_DOWNLOAD_FILES, "Baixar arquivos do canal"),
    (R.USERRIGHT_KICK_USERS, "Chutar usuários do servidor"),
    (R.USERRIGHT_BAN_USERS, "Banir e desbanir usuários do servidor"),
    (R.USERRIGHT_MOVE_USERS, "Mover usuários entre canais"),
    (R.USERRIGHT_OPERATOR_ENABLE, "Dar e tirar operador"),
    (R.USERRIGHT_UPDATE_SERVERPROPERTIES, "Mudar as propriedades do servidor"),
    (R.USERRIGHT_LOCKED_NICKNAME, "Restrição: não pode mudar o apelido"),
    (R.USERRIGHT_LOCKED_STATUS, "Restrição: não pode mudar o status"),
]
COMUM = (R.USERRIGHT_MULTI_LOGIN | R.USERRIGHT_VIEW_ALL_USERS | R.USERRIGHT_CREATE_TEMPORARY_CHANNEL |
         R.USERRIGHT_TEXTMESSAGE_USER | R.USERRIGHT_TEXTMESSAGE_CHANNEL | R.USERRIGHT_TRANSMIT_VOICE |
         R.USERRIGHT_RECORD_VOICE | R.USERRIGHT_TRANSMIT_MEDIAFILE | R.USERRIGHT_TRANSMIT_VIDEOCAPTURE |
         R.USERRIGHT_TRANSMIT_DESKTOP | R.USERRIGHT_TRANSMIT_DESKTOPINPUT | R.USERRIGHT_UPLOAD_FILES |
         R.USERRIGHT_DOWNLOAD_FILES)
ADMIN = T.UserType.USERTYPE_ADMIN
SEM_NOME = "conta sem nome"


def _data(texto):
    try:
        quando = datetime.strptime(texto, "%Y/%m/%d %H:%M")
    except ValueError:
        return ""
    return quando.strftime("%d/%m/%Y %H:%M") if quando.year > 1970 else ""


def _duplicar(estrutura):
    return type(estrutura).from_buffer_copy(estrutura)


class _Lista(D.Dialogo):
    """Uma lista que vem do servidor, com os botões do que dá para fazer nela."""

    def __init__(self, pai, titulo, rotulo):
        super().__init__(pai, titulo)
        self.pai, self.itens, self.pedido = pai, [], 0
        self.antes_da_lista()
        self.lista = self.f.lista(rotulo)
        self.lista.SetMinSize((600, 280))
        self.botoes()
        self.f.botao("&Atualizar a lista", self.carregar)
        self.concluir(wx.CLOSE)
        self.SetEscapeId(wx.ID_CLOSE)
        self.Bind(wx.EVT_CHAR_HOOK, self.ao_teclar)
        self.lista.SetFocus()
        self.carregar()

    def antes_da_lista(self):
        pass

    def ao_teclar(self, e):
        k = e.GetKeyCode()
        if self.FindFocus() is self.lista and k in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            self.principal()
        elif self.FindFocus() is self.lista and k == wx.WXK_DELETE:
            self.excluir()
        elif self.FindFocus() is self.lista and k == ord("C") and e.ControlDown():
            D.copiar(self.lista.GetStringSelection())
        elif k == wx.WXK_F5:
            self.carregar()
        else:
            e.Skip()

    def atual(self):
        n = self.lista.Selection
        if 0 <= n < len(self.itens):
            return self.itens[n]
        self.pai.fala.dizer("Nada escolhido na lista")
        return None

    def carregar(self, escolher=None, contar=True):
        self.pedido += 1
        pedido = self.pedido

        def chegou(itens, erro):
            if not self or pedido != self.pedido:
                return
            if erro:
                self.mostrar([], erro)
                self.pai.fala.dizer(erro)
            else:
                self.mostrar(self.ordenar(itens), self.VAZIA, escolher)
                if contar:
                    n = len(itens)
                    self.pai.fala.dizer("%d %s" % (n, self.NOMES[n != 1]) if n else self.VAZIA)
        self.pai.listar(self.buscar(), chegou)

    def mostrar(self, itens, vazia, escolher=None):
        posicao, self.itens = max(0, self.lista.Selection), itens
        self.lista.Set([self.texto(i) for i in itens] or [vazia])
        achado = next((n for n, i in enumerate(itens) if escolher and escolher(i)), None)
        self.lista.SetSelection(min(posicao, max(0, len(itens) - 1)) if achado is None else achado)

    def fazer(self, num, aviso, escolher=None, depois=None):
        """Manda um comando. Quando o servidor confirma, avisa e refaz a lista."""
        def respondeu(erro):
            if erro:
                self.pai.problema(erro)
                if self:
                    D.avisar(self, erro + ".", self.Title)
                    self.carregar(contar=False)
                return
            if depois and self:
                depois()
                return
            salvo = self.pai.n.getServerProperties().bAutoSave
            self.pai.opcao(aviso + ("" if salvo else ". Este servidor não salva sozinho: use Salvar configuração, "
                                                     "no menu Servidor"))
            if self:
                self.carregar(escolher, False)
        self.pai.comando(num, "retorno", respondeu)


# ------------------------------------------------------------------- contas
class DialogoContas(_Lista):
    VAZIA, NOMES = "Nenhuma conta neste servidor", ("conta", "contas")

    def __init__(self, pai, minha):
        self.minha = minha
        super().__init__(pai, "Contas de usuário", "&Contas. Enter edita, Delete exclui:")

    def botoes(self):
        self.f.botao("&Nova conta...", self.nova)
        self.f.botao("&Editar...", self.principal)
        self.f.botao("E&xcluir", self.excluir)

    def buscar(self):
        return self.pai.n.doListUserAccounts(0, 100000)

    def ordenar(self, itens):
        return sorted(itens, key=lambda c: c.szUsername.casefold())

    def texto(self, c):
        ultimo = _data(c.szLastLoginTime)
        return ". ".join(filter(None, (
            c.szUsername or SEM_NOME, "Administrador" if c.uUserType & ADMIN else "Usuário comum",
            "Nota: " + c.szNote if c.szNote else "",
            "Último acesso em " + ultimo if ultimo else "Nunca entrou")))

    def nova(self):
        c = T.UserAccount()
        c.uUserType, c.uUserRights = T.UserType.USERTYPE_DEFAULT, COMUM
        self._editar(c, True)

    def principal(self):
        c = self.atual()
        if c:
            self._editar(_duplicar(c), False)

    def _editar(self, c, nova):
        antigo = c.szUsername
        nomes = {i.szUsername for i in self.itens} - (set() if nova else {antigo})
        with DialogoConta(self, c, nova, nomes, self.pai.canais_para_conta(), not nova and antigo == self.minha) as d:
            if d.ShowModal() != wx.ID_OK:
                return
        nome = c.szUsername
        aviso = "Conta %s %s" % (nome or "sem nome", "criada" if nova else "alterada")
        if not nova and antigo == self.minha:
            self.minha = nome
            aviso += ". Se você mudou o nome ou a senha, mude também no servidor salvo, no F2"

        def esta(i):
            return i.szUsername == nome

        def excluir_antiga():
            self.fazer(self.pai.n.doDeleteUserAccount(antigo), aviso, esta)
        # em troca de nome a conta nova vem antes, para um erro no meio não deixar a pessoa sem conta
        trocou = not nova and nome != antigo
        self.fazer(self.pai.n.doNewUserAccount(c), aviso, esta, excluir_antiga if trocou else None)

    def excluir(self):
        c = self.atual()
        if not c:
            return
        nome = c.szUsername or SEM_NOME
        aviso = " Esta é a conta que você está usando agora." if c.szUsername == self.minha else ""
        if D.confirmar(self, "Excluir a conta %s?%s" % (nome, aviso)):
            self.fazer(self.pai.n.doDeleteUserAccount(c.szUsername), "Conta %s excluída" % nome)


class DialogoConta(wx.Dialog):
    """Todos os dados de uma conta. Ao confirmar, muda a própria estrutura recebida."""

    def __init__(self, pai, c, nova, nomes, canais, propria):
        super().__init__(pai, title="Nova conta" if nova else "Editar a conta " + (c.szUsername or "sem nome"),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.c, self.nova, self.nomes, self.canais, self.propria = c, nova, nomes, canais, propria
        self.guias = wx.Notebook(self)
        for nome, montar in (("Conta", self.conta), ("Direitos", self.direitos), ("Canais", self.dos_canais),
                             ("Limites", self.limites)):
            p = wx.Panel(self.guias)
            f = D.Formulario(p)
            montar(p, f)
            p.SetSizer(f.s)
            self.guias.AddPage(p, nome)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(self.guias, 1, D.BORDA, 6)
        s.Add(self.CreateButtonSizer(wx.OK | wx.CANCEL), 0, D.BORDA, 8)
        self.SetSizerAndFit(s)
        self.CentreOnParent()
        self.Bind(wx.EVT_BUTTON, self.ao_ok, id=wx.ID_OK)
        self.nome.SetFocus()

    def conta(self, p, f):
        c = self.c
        self.nome = f.texto("Nome de &usuário:", c.szUsername)
        self.senha = f.texto("&Senha, que aparece como você digitar:", c.szPassword)
        self.tipo = f.escolha("&Tipo da conta:", ["Usuário comum", "Administrador, com todos os direitos"],
                              1 if c.uUserType & ADMIN else 0)
        self.nota = f.texto("N&ota, para você lembrar de quem é:", c.szNote, linhas=True)
        for campo in (self.nome, self.senha, self.nota):
            campo.SetMaxLength(T.TT_STRLEN - 1)

    def direitos(self, p, f):
        f.s.Add(wx.StaticText(p, label="Direitos do usuário comum. O administrador tem todos:"), 0, wx.ALL, 6)
        self.lista = D.ListaMarcavel(p, DIREITOS, [b for b, _ in DIREITOS if not self.c.uUserRights & b],
                                     "Direitos do usuário comum. O administrador tem todos")
        self.lista.SetMinSize((520, 300))
        self.lista.SetColumnWidth(0, 490)
        f.s.Add(self.lista, 1, D.BORDA, 6)
        f.botao("&Marcar todos", lambda: self.lista.marcar_todos(True))
        f.botao("&Desmarcar todos", lambda: self.lista.marcar_todos(False))
        f.botao("&Voltar aos direitos normais", self.normais)

    def normais(self):
        for n, bit in enumerate(self.lista.ids):
            self.lista.CheckItem(n, bool(COMUM & bit))

    def dos_canais(self, p, f):
        self.caminhos = [""] + [caminho for _, caminho, _ in self.canais]
        nomes = ["Nenhum"] + [nome for _, _, nome in self.canais]
        inicial = self.c.szInitChannel
        achado = next((n for n, i in enumerate(self.caminhos) if i.strip("/") == inicial.strip("/") and
                       bool(i) == bool(inicial)), None)
        if achado is None:                   # o canal não existe mais, ou eu não posso ver
            achado = len(self.caminhos)
            self.caminhos.append(inicial)
            nomes.append(inicial)
        self.inicial = f.escolha("&Canal em que a pessoa entra ao conectar:", nomes, achado)
        self.opera = [i for i in self.c.autoOperatorChannels if i]
        ids = [i for i, _, _ in self.canais]
        f.s.Add(wx.StaticText(p, label="Canais em que ela já entra como operador:"), 0, wx.ALL, 6)
        self.operador = D.ListaMarcavel(p, [(i, nome) for i, _, nome in self.canais],
                                        [i for i in ids if i not in self.opera],
                                        "Canais em que ela já entra como operador")
        f.s.Add(self.operador, 1, D.BORDA, 6)

    def limites(self, p, f):
        a = self.c.abusePrevent
        self.taxa = f.numero("&Taxa máxima de áudio dos canais que ela criar, em kbps (0 é sem limite):",
                             self.c.nAudioCodecBpsLimit // 1000, 0, 1000)
        self.comandos = f.numero("Quantos &comandos ela pode mandar em seguida (0 é sem limite):",
                                 a.nCommandsLimit, 0, 10000)
        self.segundos = f.numero("Em quantos &segundos:", a.nCommandsIntervalMSec // 1000, 0, 3600)

    def _recusar(self, texto, guia, campo):
        self.guias.SetSelection(guia)
        D.avisar(self, texto, self.Title)
        campo.SetFocus()

    def ao_ok(self, e):
        nome, admin = self.nome.Value.strip(), self.tipo.Selection == 1
        marcados = [i for i in self.operador.ids if i not in self.operador.desligados()]
        marcados += [i for i in self.opera if i not in self.operador.ids]
        if nome in self.nomes:
            self._recusar("Já existe uma conta com o nome %s." % (nome or "vazio"), 0, self.nome)
        elif admin and not nome:
            self._recusar("Um administrador precisa de nome de usuário.", 0, self.nome)
        elif admin and not self.senha.Value:
            self._recusar("Um administrador precisa de senha.", 0, self.senha)
        elif len(marcados) > T.TT_CHANNELS_OPERATOR_MAX:
            self._recusar("O máximo é operador automático em %d canais." % T.TT_CHANNELS_OPERATOR_MAX, 2, self.operador)
        elif bool(self.comandos.Value) != bool(self.segundos.Value):
            self._recusar("Para limitar os comandos, preencha a quantidade e os segundos. Para não limitar, "
                          "deixe os dois em zero.", 3, self.comandos)
        elif not nome and not D.confirmar(self, "Sem nome de usuário, qualquer pessoa entra no servidor sem "
                                          "precisar de conta. É isso mesmo?"):
            self.nome.SetFocus()
        elif nome and not self.senha.Value and not D.confirmar(
                self, "Sem senha, quem souber o nome %s entra com esta conta. É isso mesmo?" % nome):
            self.senha.SetFocus()
        elif self.propria and not admin and self.c.uUserType & ADMIN and not D.confirmar(
                self, "Esta é a conta que você está usando. Se ela deixar de ser administrador, você perde o acesso "
                "a esta janela. É isso mesmo?"):
            self.tipo.SetFocus()
        else:
            c = self.c
            c.szUsername, c.szPassword, c.szNote = nome, self.senha.Value, self.nota.Value
            c.uUserType = ADMIN if admin else T.UserType.USERTYPE_DEFAULT
            conhecidos = sum(b for b, _ in DIREITOS)
            c.uUserRights = c.uUserRights & ~conhecidos | (conhecidos - sum(self.lista.desligados()))
            c.szInitChannel = self.caminhos[self.inicial.Selection]
            for n in range(T.TT_CHANNELS_OPERATOR_MAX):
                c.autoOperatorChannels[n] = marcados[n] if n < len(marcados) else 0
            c.nAudioCodecBpsLimit = self.taxa.Value * 1000
            c.abusePrevent.nCommandsLimit = self.comandos.Value
            c.abusePrevent.nCommandsIntervalMSec = self.segundos.Value * 1000
            e.Skip()


# ------------------------------------------------------------------ banidos
class DialogoBanidos(_Lista):
    VAZIA, NOMES = "Ninguém está banido aqui", ("banimento", "banimentos")

    def __init__(self, pai, canal=0):
        self.onde, self.comeco = pai.canais_para_conta(), canal
        super().__init__(pai, "Usuários banidos", "&Banidos. Delete ou Enter desbane:")

    def antes_da_lista(self):
        ids = [0] + [i for i, _, _ in self.onde]
        self.escopo = self.f.escolha("&Onde:", ["Servidor inteiro"] + ["Canal " + nome for _, _, nome in self.onde],
                                     ids.index(self.comeco) if self.comeco in ids else 0)
        self.escopo.Bind(wx.EVT_CHOICE, lambda e: self.carregar())

    def botoes(self):
        self.f.botao("&Desbanir", self.excluir)
        self.f.botao("Banir &IP ou conta...", self.banir)

    def canal(self):
        """(número, caminho) do canal escolhido; zero e vazio são o servidor inteiro."""
        n = self.escopo.Selection
        return self.onde[n - 1][:2] if n else (0, "")

    def buscar(self):
        return self.pai.n.doListBans(self.canal()[0], 0, 100000)

    def ordenar(self, itens):
        return sorted(itens, key=lambda b: b.szBanTime, reverse=True)

    def _nome(self, b):
        return b.szNickname or b.szUsername or b.szIPAddress

    def texto(self, b):
        pela_conta = b.uBanTypes & B.BANTYPE_USERNAME
        quando = _data(b.szBanTime)
        return ". ".join(filter(None, (
            self._nome(b), "Pela conta %s" % (b.szUsername or "sem nome") if pela_conta else "Pelo IP " + b.szIPAddress,
            "Conta " + b.szUsername if b.szUsername and not pela_conta else "",
            " ".join(filter(None, ("Banido", "por " + b.szOwner if b.szOwner else "",
                                   "em " + quando if quando else ""))))))

    def principal(self):
        self.excluir()

    def excluir(self):
        b = self.atual()
        if b and D.confirmar(self, "Desbanir %s?" % self._nome(b)):
            self.fazer(self.pai.n.doUnbanUserEx(b), "%s foi desbanido" % self._nome(b))

    def banir(self):
        numero, caminho = self.canal()
        with DialogoBanir(self, "canal " + self.onde[self.escopo.Selection - 1][2] if numero else "servidor") as d:
            if d.ShowModal() != wx.ID_OK:
                return
            por_ip, valor = d.tipo.Selection == 0, d.valor.Value.strip()
        b = T.BannedUser()
        b.uBanTypes = (B.BANTYPE_IPADDR if por_ip else B.BANTYPE_USERNAME) | (B.BANTYPE_CHANNEL if numero else 0)
        b.szChannelPath = caminho
        if por_ip:
            b.szIPAddress = valor
        else:
            b.szUsername = valor
        self.fazer(self.pai.n.doBan(b), "%s foi banido" % valor, lambda i: valor in (i.szIPAddress, i.szUsername))


class DialogoBanir(D.Dialogo):
    def __init__(self, pai, onde):
        super().__init__(pai, "Banir do " + onde)
        self.tipo = self.f.escolha("&Banir por:", ["Endereço IP", "Nome da conta"])
        self.valor = self.f.texto("&IP ou nome da conta. Para uma faixa de IPs, use por exemplo 10.1.0.0/16:")
        self.concluir()
        self.Bind(wx.EVT_BUTTON, self.ao_ok, id=wx.ID_OK)

    def ao_ok(self, e):
        valor = self.valor.Value.strip()
        if not valor:
            texto = "Falta o IP ou o nome da conta."
        elif self.tipo.Selection == 0 and not _ip(valor):
            texto = "Este endereço IP não é válido."
        else:
            e.Skip()
            return
        D.avisar(self, texto, self.Title)
        self.valor.SetFocus()


def _ip(texto):
    import ipaddress
    try:
        rede = ipaddress.ip_network(texto, strict=False)
    except ValueError:
        return False
    return rede.prefixlen > 0            # /0 baniria todo mundo, inclusive quem está banindo
