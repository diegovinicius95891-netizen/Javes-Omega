"""Confere no Windows, com uma placa de som virtual, a captura de tudo com e sem o leitor de telas.

O leitor é uma cópia do Python com o nome nvda.exe, tocando um tom só dele.
"""
import array
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("JAVES_DADOS", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
from javes import captura  # noqa: E402

falhas, pasta = [], tempfile.mkdtemp()
LEITOR, PROGRAMA, OUTRO = 700, 440, 1130


def ok(nome, certo):
    print("OK   " if certo else "FALHA", nome, flush=True)
    if not certo:
        falhas.append(nome)


def tocar(executavel, hz):
    """Abre um programa solto, que não é filho deste, tocando um tom sem parar."""
    wav = os.path.join(pasta, "%d.wav" % hz)
    pcm = struct.pack("<48000h", *[int(4000 * math.sin(2 * math.pi * hz * i / 48000)) for i in range(48000)])
    with open(wav, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " +
                struct.pack("<IHHIIHH", 16, 1, 1, 48000, 96000, 2, 16) + b"data" + struct.pack("<I", len(pcm)) + pcm)
    roteiro = os.path.join(pasta, "%d.py" % hz)
    with open(roteiro, "w", encoding="utf-8") as f:
        f.write("import winsound, time\nwinsound.PlaySound(%r, winsound.SND_FILENAME | winsound.SND_LOOP | winsound.SND_ASYNC)\n"
                "time.sleep(150)\n" % wav)
    subprocess.run(["cmd", "/c", "start", "", "/b", executavel, roteiro], check=True)
    time.sleep(2)


def ouvir(fonte, segundos=1.0):
    """A força de cada tom e quanto som chegou."""
    fonte.tirar()
    som, fim = b"", time.perf_counter() + segundos
    while time.perf_counter() < fim:
        som += fonte.tirar()
        time.sleep(0.02)
    x = array.array("f", som)[::2]
    y = x[:9600]
    forcas = []
    for hz in (PROGRAMA, LEITOR, OUTRO):
        w = 2 * math.pi * hz / 48000
        forcas.append(round(2000 * math.hypot(sum(v * math.cos(w * i) for i, v in enumerate(y)),
                                              sum(v * math.sin(w * i) for i, v in enumerate(y))) / max(1, len(y))))
    print("programa %d, leitor %d, outro %d; %d quadros" % (*forcas, len(x)), flush=True)
    return (*forcas, len(x))


falso = os.path.join(os.path.dirname(sys.executable), "nvda.exe")
shutil.copyfile(sys.executable, falso)
tocar(sys.executable, PROGRAMA)
tocar(falso, LEITOR)
processos = captura._processos()
ok("lista os processos", processos[os.getpid()][1].startswith("python") and any(n == "nvda.exe" for _, n in processos.values()))

tudo = captura.FonteTudo()
time.sleep(0.5)
p, le, _, n = ouvir(tudo)
ok("a captura de tudo leva os dois", p > 50 and le > 50)
tudo.fechar()

sem = captura.FonteSemLeitor()
time.sleep(1)
p, le, o, n = ouvir(sem)
ok("sem o leitor, só o programa chega", p > 50 and le < 3)
ok("o som não falha", 46000 < n < 50000)
tocar(sys.executable, OUTRO)
p, le, o, n = ouvir(sem)
ok("um programa aberto depois entra sozinho", p > 50 and o > 50 and le < 3)

vivo = captura.AoVivo(sem, 1000)
import urllib.request  # noqa: E402

resposta = urllib.request.urlopen(vivo.endereco)
resposta.read(4096)
picos = []
for volume in (1000, 8000):
    vivo.volume.valor = volume
    resposta.read(48000 * 8)
    x = array.array("f")
    x.frombytes(resposta.read(48000 * 8 // 2))
    if sys.byteorder == "little" and max(map(abs, x)) > 10:
        x = array.array("f", b"\0" * 4)
    picos.append(max(map(abs, x)))
print("picos:", [round(v, 2) for v in picos])
ok("o volume maior aumenta sem estourar", picos[0] > 0.15 and picos[1] > 2 * picos[0] and picos[1] <= 0.86)
vivo.fechar()
ok("fecha tudo", not any(linha.is_alive() for linha in sem._linhas))
# a placa virtual é tirada e devolvida, e o SDK precisa contar as duas coisas
from javes import pastas, sdk  # noqa: E402

pastas.preparar()
if not pastas.achar_sdk():
    sdk.instalar(lambda por: None)
from javes.config import Config  # noqa: E402
from javes.nucleo import Nucleo, T  # noqa: E402

import faulthandler  # noqa: E402

faulthandler.dump_traceback_later(150, exit=True)
subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Process python,nvda -ErrorAction SilentlyContinue | "
                "Where-Object Id -ne %d | Where-Object CommandLine -notlike '*fechar_avisos*' | Stop-Process -Force" % os.getpid()], timeout=30)
subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(os.path.dirname(os.path.abspath(__file__)), "fechar_avisos.py"), "40"])
print("abrindo o SDK", flush=True)
nucleo = Nucleo(Config())
print("ao abrir:", nucleo.iniciar_som(), nucleo.entrada and nucleo.entrada.szDeviceName, flush=True)
aparelho = subprocess.run(["powershell", "-NoProfile", "-Command",
                           "(Get-PnpDevice -Class MEDIA | Where-Object FriendlyName -like '*VB*').InstanceId"],
                          capture_output=True, text=True, timeout=60).stdout.split("\n")[0].strip()
print("aparelho:", aparelho, flush=True)
E = T.ClientEvent


def mudar(comando):
    subprocess.Popen(["pnputil", comando, aparelho])             # sem esperar: ele só volta quando o som solta a placa
    vistos, fim = [], time.time() + 12
    while time.time() < fim:
        m = nucleo.getMessage(100)
        if m.nClientEvent in (E.CLIENTEVENT_SOUNDDEVICE_ADDED, E.CLIENTEVENT_SOUNDDEVICE_REMOVED, E.CLIENTEVENT_SOUNDDEVICE_UNPLUGGED):
            vistos.append((m.nClientEvent, m.sounddevice.szDeviceName, m.sounddevice.szDeviceID))
    print(vistos, flush=True)
    return vistos


tirou = mudar("/disable-device")
ok("avisa o que saiu", any(v[2].startswith("{0.0.1") for v in tirou) and any(v[2].startswith("{0.0.0") for v in tirou))
nucleo.iniciar_som()
ok("sem a placa, a lista fica vazia", not nucleo.dispositivos() and not nucleo.entrada)
chegou = [v for v in mudar("/enable-device") if v[0] == E.CLIENTEVENT_SOUNDDEVICE_ADDED]
ok("avisa o que chegou, com o nome", any(v[2].startswith("{0.0.1") and "CABLE" in v[1] for v in chegou))
nucleo.iniciar_som()
ok("o aparelho novo já fica em uso", bool(nucleo.entrada) and nucleo.entrada.szDeviceID in [v[2] for v in chegou])
a = time.perf_counter()
nucleo.closeTeamTalk()
print("fechou em %.1f s" % (time.perf_counter() - a), flush=True)
subprocess.run(["taskkill", "/f", "/im", "nvda.exe"], stdout=subprocess.DEVNULL)
sys.stdout.flush()
os._exit(1 if falhas else 0)
