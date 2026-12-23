#!/usr/bin/env python3
"""Monta tudo o que vai para um lançamento no GitHub, no Linux.

    montar.py --python PASTA_DO_PYTHON_WINDOWS --rodas PASTA_DOS_PACOTES [--saida saida]
    montar.py --anterior ARQUIVO_ATUALIZACAO_JSON --apoio-zip APOIO_N_ZIP [--saida saida]

Gera em saida/:
  Javes_Omega-X.Y.Z-instalador.exe   instala ou cria a cópia portátil
  Javes_Omega-X.Y.Z-programa.zip     o que quem já tem o programa baixa
  apoio-N.zip                        Python e bibliotecas; só na primeira forma
  atualizacao.json                   o que o programa lê para saber que há versão nova

A segunda forma aproveita o conjunto de apoio de um lançamento anterior. Quem escolhe
entre as duas é a automação em .github/workflows/lancar.yml.
O SDK e os sons do TeamTalk nunca entram: veja o LEIA-ME.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import zipfile

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
TIRAR = {"include", "libs", "tcl", "BUILD", "test", "idlelib", "turtledemo", "tkinter", "ensurepip",
         "__pycache__", "site-packages", "numpy", "Scripts", "demo", "locale_en", "docs"}


def resumo(caminho):
    with open(caminho, "rb") as f:
        return {"sha256": hashlib.file_digest(f, "sha256").hexdigest(), "tamanho": os.path.getsize(caminho)}


def compactar(pasta, destino):
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for atual, filhas, arquivos in os.walk(pasta):
            filhas.sort()
            for nome in sorted(arquivos):
                caminho = os.path.join(atual, nome)
                z.write(caminho, os.path.relpath(caminho, pasta))


def montar_apoio(python, rodas, destino):
    shutil.copytree(python, destino, ignore=lambda p, nomes: [
        n for n in nomes if n in TIRAR or n in ("EXTERNALLY-MANAGED", "_tkinter.pyd") or n.endswith((".pdb", ".pyc"))
        or re.fullmatch(r"(tcl|tk).*\.dll|_test.*\.pyd|python", n)])
    pacotes = os.path.join(destino, "Lib", "site-packages")
    os.makedirs(pacotes)
    for roda in sorted(os.listdir(rodas)):
        if roda.startswith("numpy-"):        # só o wx.lib.plot usa
            continue
        with zipfile.ZipFile(os.path.join(rodas, roda)) as z:
            for nome in z.namelist():
                dados = re.match(r"[^/]+\.data/(\w+)/(.+)", nome)
                if not dados:
                    z.extract(nome, pacotes)
                elif dados[1] == "scripts" and nome.endswith("deno.exe"):
                    with z.open(nome) as de, open(os.path.join(destino, "deno.exe"), "wb") as para:
                        shutil.copyfileobj(de, para)
                elif dados[1] in ("purelib", "platlib"):
                    para = os.path.join(pacotes, dados[2])
                    os.makedirs(os.path.dirname(para), exist_ok=True)
                    with z.open(nome) as de, open(para, "wb") as f:
                        shutil.copyfileobj(de, f)
    for sobra in ("wx/locale",):
        pasta = os.path.join(pacotes, sobra)
        if sobra == "wx/locale" and os.path.isdir(pasta):
            for lingua in os.listdir(pasta):
                if not lingua.startswith("pt"):
                    shutil.rmtree(os.path.join(pasta, lingua))
    for obrigatorio in ("pythonw.exe", "python.exe", "deno.exe", "Lib/site-packages/wx/WebView2Loader.dll"):
        if not os.path.isfile(os.path.join(destino, obrigatorio)):
            raise SystemExit("Faltou " + obrigatorio)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--python")
    p.add_argument("--rodas")
    p.add_argument("--anterior")
    p.add_argument("--apoio-zip")
    p.add_argument("--saida", default=os.path.join(RAIZ, "saida"))
    a = p.parse_args()
    fonte = {}
    with open(os.path.join(RAIZ, "app", "javes", "__init__.py"), encoding="utf-8") as f:
        exec(f.read(), fonte)
    versao = fonte["VERSAO"]
    url = "https://github.com/%s/releases/download/v%s/" % (fonte["REPOSITORIO"], versao)
    with open(os.path.join(AQUI, "apoio.json"), encoding="utf-8") as f:
        apoio = {"numero": json.load(f)["numero"]}
    shutil.rmtree(a.saida, ignore_errors=True)
    base = os.path.join(a.saida, "base")
    programa = os.path.join(base, "programa")
    shutil.copytree(os.path.join(RAIZ, "app"), programa,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "sdk", "sons"))
    pasta_apoio = os.path.join(base, "lib")
    if a.anterior:
        with open(a.anterior, encoding="utf-8") as f:
            velho = json.load(f)["apoio"]
        if velho["numero"] != apoio["numero"] or resumo(a.apoio_zip)["sha256"] != velho["sha256"]:
            raise SystemExit("O conjunto de apoio anterior não serve")
        with zipfile.ZipFile(a.apoio_zip) as z:
            z.extractall(pasta_apoio)
        apoio = velho
    else:
        montar_apoio(a.python, a.rodas, pasta_apoio)
        nome = "apoio-%d.zip" % apoio["numero"]
        compactar(pasta_apoio, os.path.join(a.saida, nome))
        apoio.update(url=url + nome, **resumo(os.path.join(a.saida, nome)))
    # o iniciador vai também no pacote do programa, para as cópias antigas receberem o novo
    iniciador = os.path.join(base, "Javes_Omega.exe")
    subprocess.run(["x86_64-w64-mingw32-gcc", "-O2", "-s", "-municode", "-mwindows", "-static", "-finput-charset=UTF-8",
                    os.path.join(AQUI, "iniciador.c"), "-o", iniciador], check=True)
    shutil.copyfile(iniciador, os.path.join(programa, "Javes_Omega.exe"))
    nome = "Javes_Omega-%s-programa.zip" % versao
    compactar(programa, os.path.join(a.saida, nome))
    with open(os.path.join(a.saida, "atualizacao.json"), "w", encoding="utf-8") as f:
        json.dump({"versao": versao, "programa": {"url": url + nome, **resumo(os.path.join(a.saida, nome))},
                   "apoio": apoio}, f, indent=1)
    os.remove(os.path.join(programa, "Javes_Omega.exe"))
    with open(os.path.join(pasta_apoio, "numero.txt"), "w", encoding="ascii", newline="\n") as f:
        f.write("0 %d\n" % apoio["numero"])
    subprocess.run(["makensis", "-V2", "-INPUTCHARSET", "UTF8", "-DVERSAO=" + versao, "-DORIGEM=" + base,
                    "-DSAIDA=" + os.path.join(a.saida, "Javes_Omega-%s-instalador.exe" % versao),
                    os.path.join(AQUI, "instalador", "instalador.nsi")], check=True)


if __name__ == "__main__":
    main()
