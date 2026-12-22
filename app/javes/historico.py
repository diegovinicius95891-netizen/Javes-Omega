"""Histórico de mensagens guardado no computador do usuário, um arquivo por mês."""
import json
import os
import re
from datetime import datetime

from .config import PASTA

RAIZ = os.path.join(PASTA, "historico")


def _pasta(servidor):
    nome = re.sub(r"[^\w.-]+", "_", "%s_%s" % (servidor["endereco"], servidor["tcp"]))
    return os.path.join(RAIZ, nome)


def gravar(servidor, tipo, canal, de, texto, para="", pessoa=None):
    """pessoa é (apelido, conta, fui eu que mandei), para remontar uma conversa privada."""
    agora = datetime.now()
    pasta = _pasta(servidor)
    os.makedirs(pasta, exist_ok=True)
    linha = {"quando": agora.isoformat(timespec="seconds"), "tipo": tipo, "canal": canal,
             "de": de, "para": para, "texto": texto}
    if pessoa:
        linha.update(apelido=pessoa[0], conta=pessoa[1], minha=pessoa[2])
    with open(os.path.join(pasta, agora.strftime("%Y-%m") + ".jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")


def _da_conversa(item, apelido, conta):
    """Diz se a mensagem é da conversa com esta pessoa e devolve (é dela, fui eu que mandei).

    Várias pessoas podem usar a mesma conta, então o apelido precisa bater também. As
    mensagens das primeiras versões só têm os nomes de quem mandou e de quem recebeu.
    """
    if item.get("tipo") != "privada":
        return False, False
    if "minha" in item:
        return (item["apelido"], item["conta"]) == (apelido, conta), item["minha"]
    nomes = {apelido, conta} - {""}
    if item.get("para"):
        return item["para"] in nomes, True
    return item.get("de") in nomes, False


def conversa(servidor, apelido, conta, limite=200):
    """As últimas mensagens privadas com a pessoa, da mais velha para a mais nova:
    [(quando, texto, fui eu que mandei)]."""
    pasta, achadas = _pasta(servidor), []
    if not os.path.isdir(pasta):
        return achadas
    for nome in sorted((n for n in os.listdir(pasta) if n.endswith(".jsonl")), reverse=True):
        deste = []
        with open(os.path.join(pasta, nome), encoding="utf-8", errors="replace") as f:
            for linha in f:
                try:
                    item = json.loads(linha)
                    dela, minha = _da_conversa(item, apelido, conta)
                    if dela:
                        deste.append((datetime.fromisoformat(item["quando"]), item["texto"], bool(minha)))
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
        achadas = deste + achadas
        if len(achadas) >= limite:
            break
    return achadas[-limite:]


def buscar(texto="", limite=1000):
    """Procura em todos os servidores. Devolve do mais novo para o mais velho."""
    alvo = texto.casefold()
    achados = []
    if not os.path.isdir(RAIZ):
        return achados
    for servidor in os.listdir(RAIZ):
        pasta = os.path.join(RAIZ, servidor)
        if not os.path.isdir(pasta):
            continue
        for nome in os.listdir(pasta):
            if not nome.endswith(".jsonl"):
                continue
            with open(os.path.join(pasta, nome), encoding="utf-8", errors="replace") as f:
                for linha in f:
                    try:
                        item = json.loads(linha)
                        tudo = " ".join((item["texto"], item["de"], item["canal"]))
                    except (ValueError, KeyError, TypeError):
                        continue
                    if alvo in tudo.casefold():
                        item["servidor"] = servidor
                        achados.append(item)
    achados.sort(key=lambda i: i["quando"], reverse=True)
    return achados[:limite]
