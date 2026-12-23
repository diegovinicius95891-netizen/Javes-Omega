"""Histórico das mensagens de canal e globais, um arquivo por mês. As privadas não são guardadas."""
import json
import os
import re
import shutil
from datetime import datetime

from .config import PASTA

RAIZ = os.path.join(PASTA, "historico")


def _pasta(servidor):
    nome = re.sub(r"[^\w.-]+", "_", "%s_%s" % (servidor["endereco"], servidor["tcp"]))
    return os.path.join(RAIZ, nome)


def gravar(servidor, tipo, canal, de, texto):
    agora = datetime.now()
    pasta = _pasta(servidor)
    os.makedirs(pasta, exist_ok=True)
    linha = {"quando": agora.isoformat(timespec="seconds"), "tipo": tipo, "canal": canal,
             "de": de, "texto": texto}
    with open(os.path.join(pasta, agora.strftime("%Y-%m") + ".jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")


def apagar():
    shutil.rmtree(RAIZ, ignore_errors=True)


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
