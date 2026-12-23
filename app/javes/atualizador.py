"""Procura versões novas no GitHub, baixa e prepara a troca.

A versão nova é baixada em atualizacao/, e quem põe no lugar é o Javes_Omega.exe, na próxima
abertura, com o programa fechado. A anterior fica guardada ali só até a nova abrir direito: se
não abrir, o Javes_Omega.exe desfaz a troca; se abrir, a pasta inteira é apagada.
"""
import hashlib
import json
import logging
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
        with open(os.path.join(pastas.DADOS, "recusada.txt"), encoding="ascii") as f:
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


def _gravar(caminho, texto):
    with open(caminho + ".tmp", "w", encoding="ascii", newline="\n") as f:
        f.write(texto)
    os.replace(caminho + ".tmp", caminho)


def _numeros(caminho):
    try:
        with open(caminho, encoding="ascii") as f:
            return f.read().split()
    except (OSError, ValueError):
        return []


def _numero_da_lib():
    if pastas.ORGANIZACAO_ANTIGA:
        lido = _numeros(os.path.join(pastas.BASE, "atual.txt"))
    else:
        lido = _numeros(os.path.join(pastas.BASE, "lib", "numero.txt"))
    try:
        return int(lido[1])
    except (IndexError, ValueError):
        return 0


def instalar(novo, ao_andar=lambda por: None):
    """Baixa e deixa pronta para a próxima abertura. Chamar fora da linha da janela."""
    if not pastas.BASE:
        raise ErroAtualizacao("Esta cópia roda direto do código, então não se atualiza sozinha")
    pasta = os.path.join(pastas.BASE, "atualizacao")
    pedidos = [(novo["programa"], os.path.join(pasta, "programa"), "Javes_Omega.pyw")]
    numero = novo["apoio"]["numero"]
    if numero != _numero_da_lib():
        pedidos.insert(0, (novo["apoio"], os.path.join(pasta, "lib"), "pythonw.exe"))
    total, feito, falado = sum(p["tamanho"] for p, _, _ in pedidos), 0, -1

    def andar(n):
        nonlocal feito, falado
        feito += n
        por = min(100, 100 * feito // total)
        if por != falado:
            falado = por
            ao_andar(por)
    pacote_baixado = os.path.join(pasta, "baixando.zip")
    try:
        if os.path.isdir(pasta):
            shutil.rmtree(pasta)
        os.makedirs(pasta)
        for pacote, destino, prova in pedidos:
            _baixar(pacote, pacote_baixado, andar)
            _extrair(pacote_baixado, destino, prova)
            os.remove(pacote_baixado)
        if len(pedidos) > 1:
            _gravar(os.path.join(pasta, "lib", "numero.txt"), "0 %d\n" % numero)
        _gravar(os.path.join(pasta, "pronta.txt"), "%s 0\n" % novo["versao"])      # por último: vale como "está inteira"
    except urllib.error.URLError as e:
        raise ErroAtualizacao("O download da atualização falhou") from e
    except (OSError, zipfile.BadZipFile) as e:
        raise ErroAtualizacao("Não consegui gravar a atualização: %s" % e) from e
    finally:
        try:
            os.remove(pacote_baixado)
        except OSError:
            pass


def pronta():
    """A versão que já foi baixada e espera a próxima abertura."""
    lido = _numeros(os.path.join(pastas.BASE or "", "atualizacao", "pronta.txt")) if pastas.BASE else []
    return lido[0] if lido else ""


def abriu_bem():
    """O programa abriu: a troca está confirmada, e sai tudo o que não serve mais."""
    if not pastas.BASE:
        return
    base, pasta = pastas.BASE, os.path.join(pastas.BASE, "atualizacao")
    try:
        _trocar_iniciador()
        recusada = _numeros(os.path.join(pasta, "recusada.txt"))
        if recusada:
            _gravar(os.path.join(pastas.DADOS, "recusada.txt"), recusada[0] + "\n")
        experiencia = os.path.join(pasta, "experiencia.txt")
        if os.path.isfile(experiencia):
            os.remove(experiencia)           # primeiro, para a próxima abertura não desfazer a troca
        if pastas.ORGANIZACAO_ANTIGA:
            if os.path.isfile(os.path.join(base, "experiencia.txt")):
                os.remove(os.path.join(base, "experiencia.txt"))
        else:
            for sobra in ("versoes", "apoio"):
                shutil.rmtree(os.path.join(base, sobra), ignore_errors=True)
            for sobra in ("atual.txt", "recusada.txt", "baixando.zip", "gravando.tmp"):
                if os.path.isfile(os.path.join(base, sobra)):
                    os.remove(os.path.join(base, sobra))
        if not pronta():                     # senão é uma atualização que ainda vai entrar
            shutil.rmtree(pasta, ignore_errors=True)
    except OSError:
        logging.exception("A limpeza da atualização fica para a próxima abertura")


def _trocar_iniciador():
    """O pacote traz o Javes_Omega.exe novo dentro do programa. Ele já saiu depois de nos abrir."""
    novo, destino = os.path.join(pastas.APP, "Javes_Omega.exe"), os.path.join(pastas.BASE, "Javes_Omega.exe")
    if os.path.isfile(novo):
        os.replace(novo, destino)


def novidades():
    try:
        with open(os.path.join(pastas.APP, "NOVIDADES.txt"), encoding="utf-8-sig") as f:
            return f.read()
    except OSError:
        return "%s %s" % (NOME, VERSAO)
