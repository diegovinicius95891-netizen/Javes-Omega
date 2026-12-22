"""Procura versões novas no GitHub, baixa e prepara a troca.

Cada versão fica na própria pasta, então a troca é só mudar o atual.txt. Se a versão
nova não conseguir abrir, o Javes_Omega.exe volta sozinho para a anterior.
"""
import hashlib
import json
import os
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from . import NOME, REPOSITORIO, VERSAO, pastas

ENDERECO = os.environ.get("JAVES_ATUALIZACAO") or \
    "https://github.com/%s/releases/latest/download/atualizacao.json" % REPOSITORIO
_VERSAO = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")
LIMITE = 600 * 1024 * 1024


class ErroAtualizacao(Exception):
    pass


def numeros(versao):
    return tuple(int(n) for n in versao.split("."))


def _abrir(endereco):
    pedido = urllib.request.Request(endereco, headers={"User-Agent": "Javes_Omega/" + VERSAO})
    return urllib.request.urlopen(pedido, timeout=20)


def _confiavel(endereco):
    """Só baixa do nosso repositório. O endereço de teste vale apenas no próprio computador."""
    p, base = urllib.parse.urlsplit(endereco), urllib.parse.urlsplit(ENDERECO)
    if base.hostname == "127.0.0.1":
        return p.hostname == "127.0.0.1"
    return p.scheme == "https" and p.hostname == "github.com" and \
        p.path.lower().startswith("/%s/releases/download/" % REPOSITORIO.lower())


def _pacote(dados):
    if not _confiavel(dados["url"]) or not re.fullmatch(r"[0-9a-f]{64}", dados["sha256"]) or \
            not 0 < int(dados["tamanho"]) < LIMITE:
        raise ValueError("pacote inválido")
    return {"url": dados["url"], "sha256": dados["sha256"], "tamanho": int(dados["tamanho"])}


def procurar():
    """Devolve os dados da versão nova, ou None se esta já é a mais nova."""
    try:
        with _abrir(ENDERECO) as r:
            d = json.loads(r.read(1 << 20).decode("utf-8"))
        if not _VERSAO.fullmatch(d["versao"]):
            raise ValueError("versão inválida")
        novo = {"versao": d["versao"], "programa": _pacote(d["programa"]),
                "apoio": {**_pacote(d["apoio"]), "numero": int(d["apoio"]["numero"])}}
    except urllib.error.HTTPError as e:
        if e.code == 404:                 # ainda não há nenhum lançamento
            return None
        raise ErroAtualizacao("O GitHub respondeu com o erro %d" % e.code) from e
    except OSError as e:
        raise ErroAtualizacao("Não consegui falar com o GitHub. Confira a internet") from e
    except (ValueError, KeyError, TypeError) as e:
        raise ErroAtualizacao("Os dados da atualização vieram com defeito") from e
    if numeros(novo["versao"]) <= numeros(VERSAO) or novo["versao"] == _recusada():
        return None
    return novo


def _recusada():
    """A versão que já foi baixada e não conseguiu abrir neste computador."""
    try:
        with open(os.path.join(pastas.BASE or "", "recusada.txt"), encoding="ascii") as f:
            return f.read().split()[0]
    except (OSError, IndexError, ValueError):
        return ""


def _baixar(pacote, destino, andar):
    conta, feito = hashlib.sha256(), 0
    with _abrir(pacote["url"]) as r, open(destino, "wb") as f:
        while bloco := r.read(1 << 18):
            feito += len(bloco)
            if feito > pacote["tamanho"]:
                break
            conta.update(bloco)
            f.write(bloco)
            andar(len(bloco))
    if feito != pacote["tamanho"] or conta.hexdigest() != pacote["sha256"]:
        raise ErroAtualizacao("O arquivo chegou incompleto ou alterado, então não vou usar")


def _extrair(arquivo, destino, prova):
    """Abre em uma pasta provisória e só então dá o nome certo, para nunca ficar pela metade."""
    provisoria = destino + ".tmp"
    shutil.rmtree(provisoria, ignore_errors=True)
    raiz = os.path.abspath(provisoria) + os.sep
    with zipfile.ZipFile(arquivo) as z:
        for nome in z.namelist():
            if not os.path.abspath(os.path.join(provisoria, nome)).startswith(raiz):
                raise ErroAtualizacao("O pacote tem um caminho proibido")
        z.extractall(provisoria)
    if not os.path.isfile(os.path.join(provisoria, prova)):
        raise ErroAtualizacao("O pacote veio incompleto")
    shutil.rmtree(destino, ignore_errors=True)
    os.replace(provisoria, destino)


def ler_atual():
    with open(os.path.join(pastas.BASE, "atual.txt"), encoding="ascii") as f:
        linhas = f.read().split()
    return linhas[0], int(linhas[1])


def _gravar(nome, texto):
    caminho = os.path.join(pastas.BASE, nome)
    with open(caminho + ".tmp", "w", encoding="ascii", newline="\n") as f:
        f.write(texto)
    os.replace(caminho + ".tmp", caminho)


def instalar(novo, ao_andar=lambda por: None):
    """Baixa e deixa pronta para a próxima abertura. Chamar fora da linha da janela."""
    base = pastas.BASE
    if not base:
        raise ErroAtualizacao("Esta cópia roda direto do código, então não se atualiza sozinha")
    versao, apoio = ler_atual()
    pasta_apoio = os.path.join(base, "apoio", str(novo["apoio"]["numero"]))
    pedidos = [(novo["programa"], os.path.join(base, "versoes", novo["versao"]), "Javes_Omega.pyw")]
    if not os.path.isfile(os.path.join(pasta_apoio, "pythonw.exe")):
        pedidos.insert(0, (novo["apoio"], pasta_apoio, "pythonw.exe"))
    total, feito, falado = sum(p["tamanho"] for p, _, _ in pedidos), 0, -1

    def andar(n):
        nonlocal feito, falado
        feito += n
        por = min(100, 100 * feito // total)
        if por != falado:
            falado = por
            ao_andar(por)
    pacote_baixado = os.path.join(base, "baixando.zip")
    try:
        for pacote, destino, prova in pedidos:
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            _baixar(pacote, pacote_baixado, andar)
            _extrair(pacote_baixado, destino, prova)
        _gravar("experiencia.txt", "%s %d 0\n" % (versao, apoio))
        _gravar("atual.txt", "%s %d\n" % (novo["versao"], novo["apoio"]["numero"]))
    except urllib.error.URLError as e:
        raise ErroAtualizacao("O download da atualização falhou") from e
    except (OSError, zipfile.BadZipFile) as e:
        raise ErroAtualizacao("Não consegui gravar a atualização: %s" % e) from e
    finally:
        try:
            os.remove(pacote_baixado)
        except OSError:
            pass


def abriu_bem():
    """A versão nova abriu: acaba a experiência e saem as versões que não servem mais."""
    if not pastas.BASE:
        return
    experiencia = os.path.join(pastas.BASE, "experiencia.txt")
    try:
        versao, apoio = ler_atual()
        if versao != VERSAO:              # outra já está esperando a próxima abertura
            return
        guardar = {("versoes", versao), ("apoio", str(apoio))}
        if os.path.isfile(experiencia):
            with open(experiencia, encoding="ascii") as f:
                antes = f.read().split()
            guardar |= {("versoes", antes[0]), ("apoio", antes[1])}
            os.remove(experiencia)
            for tipo in ("versoes", "apoio"):
                for nome in os.listdir(os.path.join(pastas.BASE, tipo)):
                    if (tipo, nome) not in guardar:
                        shutil.rmtree(os.path.join(pastas.BASE, tipo, nome), ignore_errors=True)
    except (OSError, ValueError, IndexError):
        pass                              # limpeza fica para a próxima


def novidades():
    try:
        with open(os.path.join(pastas.APP, "NOVIDADES.txt"), encoding="utf-8-sig") as f:
            return f.read()
    except OSError:
        return "%s %s" % (NOME, VERSAO)
