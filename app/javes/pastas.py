"""Onde fica cada coisa. O programa instalado e o portátil têm a mesma organização:

Javes_Omega.exe        abre a versão indicada em atual.txt
atual.txt              versão do programa e número do conjunto de apoio
versoes/1.0.0/         o programa (esta pasta, chamada aqui de APP)
apoio/1/               Python, wxPython, yt-dlp e Deno
portatil.txt           só no portátil: os dados ficam em "dados", ao lado do programa
"""
import os
import shutil

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_BASE = os.path.dirname(os.path.dirname(APP))
# Fora dessa organização, o programa está rodando direto do código
BASE = _BASE if os.path.isfile(os.path.join(_BASE, "atual.txt")) else None
PORTATIL = bool(BASE) and os.path.isfile(os.path.join(BASE, "portatil.txt"))
EXTERNOS = os.path.join(APP, "externos")
_ROAMING = os.environ.get("APPDATA") or os.path.expanduser("~")
DADOS = os.environ.get("JAVES_DADOS") or (
    os.path.join(BASE, "dados") if PORTATIL else os.path.join(_ROAMING, "Javes_Omega"))
ANTIGA = os.path.join(_ROAMING, "Prosa")       # nome do programa até a versão 0.3
DLL = os.path.join("TeamTalk_DLL", "TeamTalk5.dll")
MODULO = os.path.join("TeamTalkPy", "TeamTalk5.py")


def preparar():
    """Cria a pasta de dados. Na primeira vez, aproveita o que a versão antiga guardou."""
    if not os.path.isdir(DADOS):
        if os.path.isfile(os.path.join(ANTIGA, "config.json")) and not os.environ.get("JAVES_DADOS"):
            shutil.copytree(ANTIGA, DADOS + ".tmp", dirs_exist_ok=True, copy_function=shutil.copyfile,
                            ignore=shutil.ignore_patterns("cache", "erros.log"))
            os.replace(DADOS + ".tmp", DADOS)
    os.makedirs(DADOS, exist_ok=True)
    for nome in os.listdir(DADOS):
        if nome.startswith("baixando-"):       # sobra de um download interrompido
            shutil.rmtree(os.path.join(DADOS, nome), ignore_errors=True)


def sdk_serve(pasta):
    return all(os.path.isfile(os.path.join(pasta, p)) for p in (DLL, MODULO))


def achar_sdk():
    """A pasta com o SDK do TeamTalk, ou None. Ele não vem junto: veja o LEIA-ME."""
    for pasta in (os.path.join(APP, "sdk"), os.path.join(BASE or APP, "sdk"), os.path.join(DADOS, "sdk")):
        if sdk_serve(pasta):
            return pasta
    return None


def procurar_sdk(pasta):
    """Acha o SDK na pasta que a pessoa escolheu, ou até três níveis abaixo dela."""
    base = pasta.rstrip("\\/").count(os.sep)
    for atual, filhas, _ in os.walk(pasta):
        for candidata in (atual, os.path.join(atual, "Library")):
            if sdk_serve(candidata):
                return candidata
        if atual.count(os.sep) - base >= 3:
            filhas.clear()
    return None


def guardar_sdk(origem):
    destino = os.path.join(DADOS, "sdk")
    for parte in (DLL, MODULO):
        os.makedirs(os.path.dirname(os.path.join(destino, parte)), exist_ok=True)
        shutil.copyfile(os.path.join(origem, parte), os.path.join(destino, parte))
    return destino


def achar_sons():
    """Os sons do TeamTalk: uma pasta "sons" do programa ou os do TeamTalk instalado."""
    programas = [os.environ.get(v) for v in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)")]
    for pasta in [os.path.join(APP, "sons"), os.path.join(BASE or APP, "sons"), os.path.join(DADOS, "sons")] + [
            os.path.join(p, "TeamTalk5", "Sounds") for p in programas if p]:
        if os.path.isfile(os.path.join(pasta, "newuser.wav")):
            return pasta
    return ""
