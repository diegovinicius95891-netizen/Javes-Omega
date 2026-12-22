"""Leitura e escrita de arquivos .tt e endereços tt://, no formato do TeamTalk."""
import glob
import os
import re
import xml.etree.ElementTree as ET
from urllib.parse import parse_qs, quote, urlsplit

from .config import SERVIDOR_PADRAO


def _verdadeiro(texto):
    return (texto or "").strip().lower() in ("true", "1")


def _porta(texto):
    try:
        n = int(texto)
    except (TypeError, ValueError):
        return 10333
    return n if 0 < n < 65536 else 10333


def _do_host(host):
    def t(caminho):
        return (host.findtext(caminho) or "").strip()

    s = dict(SERVIDOR_PADRAO)
    s.update(
        nome=t("name") or t("address"), endereco=t("address"),
        tcp=_porta(t("tcpport")), udp=_porta(t("udpport")),
        criptografado=_verdadeiro(t("encrypted")),
        usuario=t("auth/username"), senha=host.findtext("auth/password") or "",
        apelido=t("auth/nickname") or t("clientsetup/nickname"),
        status_msg=t("auth/statusmsg"),
        canal=t("join/channel"), senha_canal=host.findtext("join/password") or "",
        ultimo_canal=_verdadeiro(t("join/join-last-channel")),
        ca_pem=t("trusted-certificate/certificate-authority-pem"),
        cert_pem=t("trusted-certificate/client-certificate-pem"),
        chave_pem=t("trusted-certificate/client-private-key-pem"),
        verificar_par=_verdadeiro(t("trusted-certificate/verify-peer")),
    )
    return s


def ler_arquivo(caminho):
    """Devolve a lista de servidores de um arquivo .tt."""
    with open(caminho, "rb") as f:
        dados = f.read(5_000_000)
    if b"<!ENTITY" in dados:
        raise ValueError("arquivo .tt inválido")
    try:
        raiz = ET.fromstring(dados)
    except ET.ParseError as erro:
        raise ValueError("arquivo .tt inválido") from erro
    lista = [_do_host(h) for h in raiz.iter("host")]
    lista = [s for s in lista if s["endereco"]]
    if not lista:
        raise ValueError("o arquivo não tem nenhum servidor")
    return lista


def ler_endereco(url):
    partes = urlsplit(url)
    if partes.scheme.lower() != "tt" or not partes.netloc:
        raise ValueError("endereço tt:// inválido")
    q = {k: v[0] for k, v in parse_qs(partes.query, keep_blank_values=True).items()}
    endereco = partes.hostname or ""
    s = dict(SERVIDOR_PADRAO)
    s.update(nome=endereco, endereco=endereco, tcp=_porta(q.get("tcpport")),
             udp=_porta(q.get("udpport")), criptografado=_verdadeiro(q.get("encrypted")),
             usuario=q.get("username", ""), senha=q.get("password", ""),
             canal=q.get("channel", ""), senha_canal=q.get("chanpasswd", ""))
    return s


def gerar_endereco(s, canal="", senha_canal="", com_login=False):
    host = "[%s]" % s["endereco"] if ":" in s["endereco"] else s["endereco"]
    campos = [("tcpport", s["tcp"]), ("udpport", s["udp"]),
              ("encrypted", "true" if s["criptografado"] else "false")]
    if com_login:
        campos += [("username", s["usuario"]), ("password", s["senha"])]
    if canal:
        campos += [("channel", canal), ("chanpasswd", senha_canal)]
    return "tt://%s?%s" % (host, "&".join("%s=%s" % (k, quote(str(v), safe="")) for k, v in campos))


def escrever_arquivo(caminho, s):
    raiz = ET.Element("teamtalk", version="5.0")
    host = ET.SubElement(raiz, "host")

    def sub(pai, nome, valor):
        ET.SubElement(pai, nome).text = str(valor)

    sub(host, "name", s["nome"])
    sub(host, "address", s["endereco"])
    sub(host, "tcpport", s["tcp"])
    sub(host, "udpport", s["udp"])
    sub(host, "encrypted", "true" if s["criptografado"] else "false")
    if s["criptografado"]:
        cert = ET.SubElement(host, "trusted-certificate")
        sub(cert, "certificate-authority-pem", s["ca_pem"])
        sub(cert, "client-certificate-pem", s["cert_pem"])
        sub(cert, "client-private-key-pem", s["chave_pem"])
        sub(cert, "verify-peer", "true" if s["verificar_par"] else "false")
    auth = ET.SubElement(host, "auth")
    sub(auth, "username", s["usuario"])
    sub(auth, "password", s["senha"])
    sub(auth, "nickname", s["apelido"])
    if s["canal"]:
        join = ET.SubElement(host, "join")
        sub(join, "channel", s["canal"])
        sub(join, "password", s["senha_canal"])
    ET.ElementTree(raiz).write(caminho, encoding="utf-8", xml_declaration=True)


# ------------------------------------------------ outro TeamTalk instalado
def _valor_qt(texto):
    """Desfaz as aspas e os escapes de um arquivo .ini do Qt."""
    texto = texto.strip()
    if len(texto) > 1 and texto[0] == texto[-1] == '"':
        texto = texto[1:-1]
    simples = {"n": "\n", "r": "\r", "t": "\t", "0": "\0"}

    def trocar(m):
        c = m.group(1)
        return chr(int(c[1:], 16)) if c[0] == "x" and len(c) > 1 else simples.get(c, c)
    texto = re.sub(r"\\(x[0-9a-fA-F]{1,4}|.)", trocar, texto)
    return texto[1:] if texto.startswith("@@") else "" if texto.startswith("@Invalid") else texto


def ler_ini(caminho):
    """Servidores salvos no TeamTalk5.ini do cliente oficial."""
    with open(caminho, "rb") as f:
        texto = f.read(20_000_000).decode("utf-8-sig", "replace")
    secao, entradas = "", {}
    for linha in texto.splitlines():
        if linha.startswith("["):
            secao = linha.strip("[] ").lower()
        elif secao == "serverentries" and "=" in linha:
            chave, valor = linha.split("=", 1)
            numero, _, campo = chave.strip().partition("_")
            if numero.isdigit():
                entradas.setdefault(int(numero), {})[campo] = _valor_qt(valor)
    lista = []
    for _, e in sorted(entradas.items()):
        if not e.get("hostaddr"):
            continue
        s = dict(SERVIDOR_PADRAO)
        s.update(nome=e.get("name") or e["hostaddr"], endereco=e["hostaddr"], tcp=_porta(e.get("tcpport")),
                 udp=_porta(e.get("udpport")), criptografado=_verdadeiro(e.get("encrypted")),
                 usuario=e.get("username", ""), senha=e.get("password", ""), apelido=e.get("nickname", ""),
                 status_msg=e.get("status-message", ""), canal=e.get("channel", ""),
                 senha_canal=e.get("chanpassword", ""), ultimo_canal=_verdadeiro(e.get("join-last-channel")),
                 ca_pem=e.get("cadata", ""), cert_pem=e.get("certdata", ""), chave_pem=e.get("keydata", ""),
                 verificar_par=_verdadeiro(e.get("verifypeer")))
        lista.append(s)
    return lista


def ler_classic(caminho):
    """Servidores salvos no TeamTalk5Classic.xml."""
    with open(caminho, "rb") as f:
        dados = f.read(20_000_000)
    if b"<!ENTITY" in dados:
        return []
    lista = []
    for h in ET.fromstring(dados).iterfind("hostmanager/host"):
        endereco = (h.findtext("address") or "").strip()
        if endereco:
            s = dict(SERVIDOR_PADRAO)
            s.update(nome=h.get("name") or endereco, endereco=endereco, tcp=_porta(h.findtext("tcpport")),
                     udp=_porta(h.findtext("udpport")), criptografado=_verdadeiro(h.findtext("encrypted")),
                     usuario=h.findtext("username") or "", senha=h.findtext("password") or "",
                     canal=h.findtext("channel") or "", senha_canal=h.findtext("cpassword") or "")
            lista.append(s)
    return lista


def ler_pasta(pasta):
    """Junta os servidores de todos os .ini, .xml e .tt da pasta e das pastas dentro dela."""
    lista, base = [], pasta.rstrip("\\/").count(os.sep)
    for raiz, pastas, arquivos in os.walk(pasta):
        if raiz.count(os.sep) - base >= 3:
            pastas[:] = []
        for nome in sorted(arquivos):
            leitor = {".ini": ler_ini, ".xml": ler_classic, ".tt": ler_arquivo}.get(os.path.splitext(nome)[1].lower())
            if leitor:
                try:
                    lista += leitor(os.path.join(raiz, nome))
                except (OSError, ValueError, ET.ParseError):
                    pass           # outro tipo de arquivo com a mesma extensão
    return sem_repetir(lista)


def sem_repetir(lista, ja_salvos=()):
    def chave(s):
        return s["endereco"].lower(), s["tcp"], s["usuario"]
    vistos, novos = {chave(s) for s in ja_salvos}, []
    for s in lista:
        if chave(s) not in vistos:
            vistos.add(chave(s))
            novos.append(s)
    return novos


def instalacoes():
    """Pastas de outros TeamTalk neste computador que têm servidores: [(pasta, servidores)]."""
    raizes = [os.environ.get(v, "") for v in ("ProgramFiles", "ProgramFiles(x86)", "APPDATA", "LOCALAPPDATA")]
    raizes.append(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs"))
    pastas = [os.path.join(os.environ.get("APPDATA", ""), "BearWare.dk")]
    for r in filter(None, raizes):
        pastas += sorted(glob.glob(os.path.join(glob.escape(r), "*[Tt]eam[Tt]alk*")))
    achadas = []
    for p in dict.fromkeys(pastas):
        if os.path.isdir(p):
            servidores = ler_pasta(p)
            if servidores:
                achadas.append((p, servidores))
    return achadas
