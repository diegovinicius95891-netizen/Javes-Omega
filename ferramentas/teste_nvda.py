"""O NVDA de verdade lê o nome inteiro de um item da árvore, antes da posição, e some da transmissão."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request

os.environ.setdefault("JAVES_DADOS", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import wx  # noqa: E402

from javes import captura  # noqa: E402
from javes.acessivel import NomesInteiros  # noqa: E402

falhas, pasta = [], tempfile.mkdtemp()
registro = os.path.join(pasta, "nvda.log")


def ok(nome, certo):
    print("OK   " if certo else "FALHA", nome, flush=True)
    if not certo:
        falhas.append(nome)


pedido = urllib.request.Request("https://api.github.com/repos/nvaccess/nvda/releases/latest",
                                headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"]} if os.environ.get("GH_TOKEN") else {})
achado = next(a for a in json.load(urllib.request.urlopen(pedido))["assets"] if a["name"].endswith(".exe") and "controller" not in a["name"])
print(achado["name"])
instalador = os.path.join(pasta, "nvda_inst.exe")
urllib.request.urlretrieve(achado["browser_download_url"], instalador)
portatil = os.path.join(pasta, "nvda")
subprocess.run([instalador, "--create-portable-silent", "--portable-path=" + portatil, "--minimal"], timeout=240)
os.makedirs(os.path.join(portatil, "userConfig"), exist_ok=True)
with open(os.path.join(portatil, "userConfig", "nvda.ini"), "w", encoding="utf-8") as f:
    f.write("[general]\n\tshowWelcomeDialogAtStartup = False\n\tplayStartAndExitSounds = False\n[update]\n\tautoCheck = False\n"
            "\taskedAllowUsageStats = True\n[speech]\n\tsynth = espeak\n[presentation]\n\treportObjectPositionInformation = True\n")
subprocess.Popen('start "" /b "%s" -m --log-file="%s" --log-level=12' % (os.path.join(portatil, "nvda.exe"), registro), shell=True)
app = wx.App()
janela = wx.Frame(None, title="Teste", size=(700, 500))
arvore = wx.TreeCtrl(janela, style=wx.TR_HAS_BUTTONS | wx.TR_LINES_AT_ROOT | wx.TR_SINGLE)
raiz = arvore.AddRoot("servidor")
topico = " ".join("palavra%03d" % n for n in range(40))
curto, longo = arvore.AppendItem(raiz, "sala curta"), arvore.AppendItem(raiz, ("Sala, tópico: " + topico)[:239])
arvore.Expand(raiz)
nomes = NomesInteiros(arvore)
ok("a anotação funcionou", nomes.por(longo, "Sala, tópico: " + topico))


def andar(segundos):
    fim = time.time() + segundos
    while time.time() < fim:
        wx.YieldIfNeeded()
        time.sleep(0.01)


def falado(acao, segundos=4):
    antes = os.path.getsize(registro) if os.path.exists(registro) else 0
    acao()
    andar(segundos)
    with open(registro, encoding="utf-8", errors="replace") as f:
        f.seek(antes)
        novo = f.read()
    falas = re.findall(r"Speaking \[(.*)\]", novo)
    print(*falas, sep="\n", flush=True)
    return " ".join(falas)


janela.Show()
janela.Raise()
andar(25)
arvore.SetFocus()
arvore.SelectItem(curto)
print("NVDA aberto:", any(n == "nvda.exe" for _, n in captura._processos().values()))
andar(3)
f = falado(lambda: arvore.SelectItem(longo))
ok("o NVDA lê o tópico inteiro", "palavra039" in f)
ok("a posição vem depois", bool(re.search(r"palavra039.*(2 of 2|2 de 2)", f)))
nomes.por(longo, "Sala, tópico: outro " + topico + " fim")
arvore.SelectItem(curto)
andar(2)
ok("o nome novo vale", "palavra039 fim" in falado(lambda: arvore.SelectItem(longo)))
nomes.tirar(longo)
arvore.SelectItem(curto)
andar(2)
ok("sem a anotação ele corta", "palavra039" not in falado(lambda: arvore.SelectItem(longo)))

# a voz do NVDA na transmissão
import array  # noqa: E402


def forca(criar):
    fonte = criar()
    andar(1)
    fonte.tirar()
    arvore.SelectItem(curto)
    andar(0.3)
    arvore.SelectItem(longo)
    x = array.array("f")
    for _ in range(15):
        andar(0.2)
        x.frombytes(fonte.tirar())
    fonte.fechar()
    return max(map(abs, x), default=0)


com, sem = forca(captura.FonteTudo), forca(captura.FonteSemLeitor)
print("pico com %.3f, sem %.3f" % (com, sem))
ok("a voz do NVDA vai na transmissão de tudo", com > 0.02)
ok("e some com a opção ligada", sem < 0.002)
subprocess.run(["taskkill", "/f", "/im", "nvda.exe"], stdout=subprocess.DEVNULL)
sys.stdout.flush()
os._exit(1 if falhas else 0)
