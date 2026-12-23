"""O fórum da Audio Games Brasil, pela API do Clube AGB para aplicativos nativos.

Ler é público. Para participar, a pessoa entra com a conta do Clube em uma janela do
programa: a senha vai por HTTPS para o servidor do Clube. O acesso que ele devolve vale no
máximo oito horas, não tem renovação e fica só na memória. Quem escolhe continuar conectado
tem a senha guardada, protegida pelo Windows, e o programa entra de novo quando precisa.

O identificador do aplicativo é público. Aplicativo nativo não tem segredo.
"""
import http.client
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from . import VERSAO

API = "https://www.audiogames.com.br/api/"
APLICATIVO = "agb_native_5d848f4bcd3ad966bf408fef1dd20e42"
PERMISSOES = {"forum:read", "forum:write"}
POR_PAGINA = 20                          # o máximo que a API aceita
PAGINAS = 10
LIMITE_TITULO, LIMITE_TEXTO = 180, 100000
DUVIDA = ("A conexão caiu na hora de enviar, e não dá para saber se chegou. "
          "Confira no fórum antes de enviar de novo")


class ErroForum(Exception):
    """codigo é o que a API informou, quando informou."""

    def __init__(self, texto, codigo=""):
        super().__init__(texto)
        self.codigo = codigo


class _SemDesvio(urllib.request.HTTPRedirectHandler):
    """O acesso da pessoa nunca segue para outro endereço."""

    def redirect_request(self, *a):
        return None


_abrir = urllib.request.build_opener(_SemDesvio).open


class Conta:
    """Quem está usando o fórum. Vale para todas as janelas do cliente."""

    def __init__(self):
        self.guardada = None             # (e-mail, senha), para entrar sozinha
        self._tranca = threading.Lock()
        self.limpar()

    def limpar(self):
        self._acesso = self._prova = self.nome = ""
        self.aceitou = self.suspensa = False
        self._vence = 0

    def aberta(self):
        if self._acesso and time.monotonic() >= self._vence:
            self.limpar()
        return bool(self._acesso)

    def lembrada(self):
        return self.aberta() or bool(self.guardada)

    def renovar(self):
        """Entra de novo com a senha guardada. Se o Clube não aceitar mais, ela é esquecida:
        insistir em uma senha trocada poderia bloquear a conta."""
        with self._tranca:
            if self.aberta():
                return
            if not self.guardada:
                raise ErroForum("A tua entrada no Clube AGB venceu. Entre de novo")
            try:
                self.entrar(*self.guardada)
            except ErroForum as e:
                if e.codigo == "invalid_credentials":
                    self.guardada = None
                raise

    def _perfil(self, dados):
        p = dados["profile"]
        self.nome = str(p["name"])
        self.aceitou, self.suspensa = bool(p["terms_accepted"]), bool(p["participation_suspended"])

    def permissoes(self):
        """O que o Clube diz que este programa pode fazer, para a pessoa autorizar."""
        d = _pedir("native.php", {"action": "application", "client_id": APLICATIVO, "scope": _escopo()})
        if d["application"]["id"] != APLICATIVO or set(d["scope"].split()) != PERMISSOES:
            raise ErroForum("O cadastro do programa no Clube AGB mudou, e por segurança não vou continuar")
        return [str(p["label"]) for p in d["permissions"]]

    def entrar(self, email, senha):
        d = _pedir("native.php", {"action": "login", "client_id": APLICATIVO, "scope": _escopo(),
                                  "permissions_confirmed": True, "email": email, "password": senha})
        self.limpar()
        if set(d["scope"].split()) != PERMISSOES:
            raise ErroForum("O Clube AGB respondeu com permissões diferentes das pedidas")
        self._perfil(d)
        self._acesso, self._prova = str(d["access_token"]), str(d["csrf_token"])
        self._vence = time.monotonic() + min(28800, int(d["expires_in"]))

    def sair(self):
        """Encerra no servidor também. Devolve False se ele não confirmou."""
        self.guardada = None
        return self.encerrar()

    def encerrar(self):
        """Encerra só o acesso de agora. A senha guardada continua para a próxima vez."""
        acesso = self._acesso if self.aberta() else ""
        self.limpar()
        if acesso:
            try:
                _pedir("native.php", {"action": "logout"}, acesso)
            except ErroForum:
                return False
        return True

    def aceitar(self, sha):
        self._perfil(self._com_conta("native.php", {"action": "accept_terms", "accepted": True,
                                                    "rules_sha256": sha}, envio=True))

    def responder(self, topico, texto):
        return self._participar({"action": "post_create", "topic_id": topico, "body": texto})

    def criar(self, categoria, titulo, texto):
        return self._participar({"action": "topic_create", "category_id": categoria, "title": titulo, "body": texto})

    def _participar(self, dados):
        return str(self._com_conta("forum_participate.php", dados, envio=True).get("message") or "Enviado")

    def _com_conta(self, pagina, dados, envio=False):
        def pedir():
            self.renovar()
            prova = {"csrf_token": self._prova} if pagina == "forum_participate.php" else {}
            return _pedir(pagina, {**dados, **prova}, self._acesso, envio)
        try:
            return pedir()
        except ErroForum as e:
            if self.aberta() or not self.guardada or e.codigo != "acesso_vencido":
                raise
        return pedir()       # o servidor recusou o acesso, então nada foi publicado e dá para repetir


conta = Conta()


def _escopo():
    return " ".join(sorted(PERMISSOES))


def _pedir(pagina, dados=None, acesso="", envio=False):
    """Fala com a API e devolve a resposta. O envio nunca é repetido sozinho, para não duplicar."""
    cabecalhos = {"Accept": "application/json", "User-Agent": "Javes_Omega/" + VERSAO}
    corpo = None
    if dados is not None:
        corpo = json.dumps(dados).encode("utf-8")
        cabecalhos["Content-Type"] = "application/json"
    if acesso:
        cabecalhos["Authorization"] = "Bearer " + acesso
    pedido = urllib.request.Request(API + pagina, data=corpo, headers=cabecalhos)
    codigo = 200
    try:
        try:
            with _abrir(pedido, timeout=20) as r:
                texto = r.read(4 << 20)
        except urllib.error.HTTPError as e:
            codigo, texto = e.code, e.read(1 << 20)
    except urllib.error.URLError as e:       # nem chegou a conectar
        logging.error("Fórum, %s: %s", pagina.split("?")[0], e)
        raise ErroForum(DUVIDA if envio and isinstance(e.reason, TimeoutError) else
                        "Não consegui falar com o Clube AGB. Confira a internet") from e
    except (OSError, http.client.HTTPException) as e:
        logging.error("Fórum, %s: %s", pagina.split("?")[0], e)
        raise ErroForum(DUVIDA if envio else "O Clube AGB não respondeu. Tente de novo") from e
    try:
        d = json.loads(texto)
        if d["api_version"] != 1:
            raise ValueError(d["api_version"])
        certo = codigo == 200 and d["ok"] is True
    except (ValueError, KeyError, TypeError) as e:
        logging.error("Fórum, %s, código %d, resposta que não entendi: %r", pagina.split("?")[0], codigo, texto[:300])
        if codigo in (429, 503):
            raise ErroForum("O fórum está ocupado ou em manutenção. Tente daqui a pouco") from e
        raise ErroForum(DUVIDA if envio and codigo == 200 else
                        "O Clube AGB respondeu de um jeito que não entendi, com o código %d" % codigo) from e
    if certo:
        return d
    logging.error("Fórum, %s, código %d: %s", pagina.split("?")[0], codigo, d.get("code"))
    motivo = str(d.get("code") or "")
    if acesso and (codigo == 401 or motivo in ("application_denied", "insufficient_scope")):
        conta.limpar()
    raise ErroForum(str(d.get("error") or "O Clube AGB recusou, com o código %d" % codigo).rstrip("."),
                    "acesso_vencido" if acesso and codigo == 401 else motivo)


def _ler(recurso, numero=0, do_fim=False):
    """Junta as páginas. Em um tópico muito longo, ficam as últimas."""
    def pagina(n):
        campos = {"resource": recurso, "page": n, "limit": POR_PAGINA}
        if numero:
            campos["id"] = numero
        return _pedir("forum_public.php?" + urllib.parse.urlencode(campos))
    primeira = pagina(1)
    total = int(primeira["pagination"]["pages"])
    comeco = max(1, total - PAGINAS + 1) if do_fim else 1
    itens = list(primeira["items"]) if comeco == 1 else []
    for n in range(max(2, comeco), min(total, comeco + PAGINAS - 1) + 1):
        itens += pagina(n)["items"]
    return itens, primeira.get("context") or {}


def _quando(texto):
    try:
        return datetime.fromisoformat(texto).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return ""


def _linha(*partes):
    return ". ".join(p.rstrip(".") for p in partes if p)


def categorias(_numero=0):
    return [{"titulo": c["title"], "id": int(c["id"]), "texto": _linha(c["title"], c.get("description") or "")}
            for c in _ler("categories")[0]], False


def topicos(categoria):
    saida = []
    for t in _ler("topics", categoria)[0]:
        n = int(t.get("posts") or 0)
        saida.append({"titulo": t["title"], "id": int(t["id"]), "texto": _linha(
            t["title"], "Por " + t["author"] if t.get("author") else "",
            "%d mensagem" % n if n == 1 else "%d mensagens" % n, _quando(t.get("created_at")))})
    return saida, False


def mensagens(topico):
    """As mensagens e se o tópico está fechado para respostas."""
    itens, contexto = _ler("posts", topico, do_fim=True)
    saida = []
    for m in itens:
        autor, corpo = m.get("author") or "Sem nome", re.sub(r"\r\n?", "\n", m.get("text") or "").strip()
        quando = _quando(m.get("created_at"))
        saida.append({"titulo": "Mensagem de " + autor + (", " + quando if quando else ""), "autor": autor,
                      "corpo": corpo, "id": int(m["id"]),
                      "texto": "%s: %s" % (autor, " ".join(corpo.split())) + (", " + quando if quando else "")})
    return saida, bool(contexto.get("frozen"))


def regras():
    """(versão, código que confirma o texto aceito, texto inteiro)."""
    d = _pedir("native.php", {"action": "rules"})
    return (str(d["version"]), str(d["sha256"]),
            "\n\n".join("%s\n%s" % (c["title"], c["text"]) for c in d["clauses"]))
