"""Lê o fórum da Audio Games Brasil pelas páginas públicas dele, sem precisar de conta.

A API do Clube AGB só faz o login e informa nome e e-mail; ela não tem fórum. Por isso
responder e criar tópico abrem a página do próprio fórum em uma janela do programa. A
senha é digitada nessa página, e o programa não a vê nem guarda.
"""
import html.parser
import re
import urllib.error
import urllib.parse
import urllib.request

import wx

from . import VERSAO

SITE = "https://www.audiogames.com.br"
CATEGORIAS = SITE + "/forum/categorias/"
_BLOCOS = {"p", "div", "li", "blockquote", "pre", "h3", "h4", "h5", "h6", "tr"}


class ErroForum(Exception):
    pass


class _Leitor(html.parser.HTMLParser):
    """Separa os <article> dentro de <main>: título, endereço do título e parágrafos."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.artigos, self.proxima, self.dentro = [], "", False
        self.atual = self.titulo = self.link = None
        self.ignorar = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "main":
            self.dentro = True
        elif not self.dentro:
            return
        elif tag in ("script", "style"):
            self.ignorar += 1
        elif tag == "article":
            self.atual = {"titulo": "", "endereco": "", "partes": [""]}
        elif tag == "a":
            self.link = [a.get("href") or "", ""]
            if "next" in (a.get("rel") or "").split():
                self.proxima = a.get("href") or ""
        if self.atual is None:
            return
        if tag == "h2":
            self.titulo = True
        elif tag == "br":
            self.atual["partes"][-1] += "\n"
        elif tag == "img" and a.get("alt"):
            self.atual["partes"][-1] += " imagem: %s " % a["alt"]
        elif tag in _BLOCOS and self.atual["partes"][-1].strip():
            self.atual["partes"].append("")

    def handle_endtag(self, tag):
        if tag == "main":
            self.dentro = False
        elif tag in ("script", "style") and self.ignorar:
            self.ignorar -= 1
        elif tag == "article" and self.atual is not None:
            self.atual["partes"] = [p for p in map(_limpar, self.atual["partes"]) if p]
            self.artigos.append(self.atual)
            self.atual = None
        elif tag == "h2":
            self.titulo = None
        elif tag == "a" and self.link:
            endereco, texto = self.link
            self.link = None
            if self.atual is not None and self.titulo:
                self.atual["endereco"] = endereco
            elif self.atual is not None and endereco.startswith("http") and endereco != texto.strip():
                self.atual["partes"][-1] += " (%s)" % endereco
            elif self.atual is None and texto.strip().lower().startswith(("próxima", "proxima")):
                self.proxima = endereco

    def handle_data(self, dados):
        if not self.dentro or self.ignorar:
            return
        if self.link:
            self.link[1] += dados
        if self.atual is None:
            return
        if self.titulo:
            self.atual["titulo"] += dados
        else:
            self.atual["partes"][-1] += re.sub(r"\s+", " ", dados)


def _limpar(texto):
    return "\n".join(li for li in (" ".join(p.split()) for p in texto.split("\n")) if li)


def _endereco(href):
    """Só segue endereços do próprio fórum."""
    completo = urllib.parse.urljoin(SITE, href)
    p = urllib.parse.urlsplit(completo)
    if p.scheme != "https" or p.hostname != "www.audiogames.com.br" or not p.path.startswith("/forum/"):
        raise ErroForum("Este endereço não é do fórum")
    return completo


def _ler(endereco, paginas=10):
    artigos, vistos = [], set()
    while endereco and endereco not in vistos and len(vistos) < paginas:
        vistos.add(endereco)
        pedido = urllib.request.Request(_endereco(endereco), headers={"User-Agent": "Javes_Omega/" + VERSAO})
        try:
            with urllib.request.urlopen(pedido, timeout=20) as r:
                texto = r.read(4 << 20).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raise ErroForum("Esta página do fórum não existe mais" if e.code == 404 else
                            "O fórum respondeu com o erro %d" % e.code) from e
        except OSError as e:
            raise ErroForum("Não consegui abrir o fórum. Confira a internet") from e
        leitor = _Leitor()
        leitor.feed(texto)
        leitor.close()
        if "<main" not in texto:
            raise ErroForum("O fórum mudou de formato, e o programa precisa ser atualizado")
        artigos += leitor.artigos
        endereco = leitor.proxima and urllib.parse.urljoin(endereco, leitor.proxima)
    return artigos


def _numero(endereco):
    m = re.search(r"/(?:categorias|topicos)/(\d+)", endereco)
    return int(m.group(1)) if m else 0


def categorias():
    return [{"titulo": _limpar(a["titulo"]), "endereco": a["endereco"], "id": _numero(a["endereco"]),
             "texto": ". ".join([_limpar(a["titulo"])] + a["partes"])}
            for a in _ler(CATEGORIAS) if a["endereco"]]


def topicos(endereco):
    saida = []
    for a in _ler(endereco):
        if a["endereco"]:
            titulo = _limpar(a["titulo"])
            detalhes = [re.sub(r"^1 mensagens públicas", "1 mensagem", p).replace("mensagens públicas", "mensagens")
                        .rstrip(".") for p in a["partes"]]
            saida.append({"titulo": titulo, "endereco": a["endereco"], "id": _numero(a["endereco"]),
                          "texto": ". ".join([titulo] + detalhes)})
    return saida


def mensagens(endereco):
    saida = []
    for a in _ler(endereco):
        partes = [p for p in a["partes"] if not p.startswith("Mencionar ")]
        autor = ""
        if partes and partes[0].startswith("Por "):
            autor = partes.pop(0)[4:].rstrip(".")
        corpo = "\n".join(partes)
        saida.append({"titulo": _limpar(a["titulo"]), "autor": autor, "corpo": corpo, "endereco": "", "id": 0,
                      "texto": "%s: %s" % (autor or _limpar(a["titulo"]), " ".join(corpo.split()))})
    return saida


class JanelaForum(wx.Frame):
    """A página do fórum dentro do programa, para entrar na conta, responder e criar tópico."""

    def __init__(self, pai, endereco, ao_fechar):
        import wx.html2 as web
        super().__init__(pai, title="Fórum Audio Games Brasil", size=(900, 680))
        self.web = web.WebView.New(self, url=endereco, backend=web.WebViewBackendEdge)
        self.web.Bind(web.EVT_WEBVIEW_NEWWINDOW, lambda e: wx.LaunchDefaultBrowser(e.GetURL()))
        self.Bind(wx.EVT_CLOSE, lambda e: (ao_fechar(), self.Destroy()))
        self.CentreOnParent()
        self.Show()
        self.web.SetFocus()


def para_participar(nivel, numero):
    """A página do fórum para criar tópico em uma categoria ou responder a um tópico."""
    if nivel == "mensagens":
        return "%s/forum/reply.php?topic=%d" % (SITE, numero)
    if nivel == "topicos":
        return "%s/forum/new-topic.php?category_id=%d" % (SITE, numero)
    return SITE + "/forum/"
