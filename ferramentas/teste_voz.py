"""Fala com voz mudada em uma sala de verdade, no Windows, e procura travas do SDK.

    teste_voz.py PASTA_COM_TT5SRV     sem argumento, baixa o servidor junto com o SDK
"""
import faulthandler
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("JAVES_DADOS", tempfile.mkdtemp())
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(AQUI), "app"))
from javes import pastas, sdk  # noqa: E402

pasta = tempfile.mkdtemp()
if len(sys.argv) > 1:
    servidor = os.path.join(sys.argv[1], "tt5srv.exe")
else:
    pastas.preparar()
    if not pastas.achar_sdk():
        sdk.instalar(lambda por: None)
    sdk._baixar(sdk.ENDERECOS[0], os.path.join(pasta, "sdk.7z"), lambda por: None)
    subprocess.run([sdk.SETE, "e", "-y", "-bd", "-o" + pasta, os.path.join(pasta, "sdk.7z"), "tt5srv.exe", "-r"], check=True,
                   stdout=subprocess.DEVNULL)
    servidor = os.path.join(pasta, "tt5srv.exe")
shutil.copyfile(os.path.join(AQUI, "teste_voz.xml"), os.path.join(pasta, "tt5srv.xml"))
srv = subprocess.Popen([servidor, "-nd", "-wd", pasta], cwd=pasta, stdin=subprocess.DEVNULL,
                       stdout=open(os.path.join(pasta, "srv.txt"), "w"), stderr=subprocess.STDOUT)
time.sleep(4)

from javes.config import Config  # noqa: E402
from javes.nucleo import VIRTUAL, Nucleo, T  # noqa: E402

# o SDK de teste mostra um aviso ao abrir e espera um clique, que aqui ninguém dá
subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(AQUI, "fechar_avisos.py"), "40"])
faulthandler.dump_traceback_later(60, exit=True)
falhas, VOZ, SEGUNDOS = [], T.StreamType.STREAMTYPE_VOICE, float(os.environ.get("SEGUNDOS", "60"))
random.seed(5)


def ok(nome, certo):
    print("OK   " if certo else "FALHA", nome, flush=True)
    if not certo:
        falhas.append(nome)


def entrar(n, nome):
    n.initSoundInputDevice(VIRTUAL)
    n.initSoundOutputDevice(VIRTUAL)
    n.connect("127.0.0.1", 10433, 10433)
    time.sleep(1.5)
    n.doLogin(nome, "admin", "admin", "teste")
    time.sleep(1)
    n.doJoinChannelByID(1, "")
    time.sleep(1)
    return n.getMyChannelID() == 1


eu, outro = Nucleo(Config()), T.TeamTalk()
eu._mic_windows = lambda: "prova"
ok("entrou na sala", entrar(eu, "eu") and entrar(outro, "outro"))
meu = eu.getMyUserID()
outro.enableAudioBlockEvent(meu, VOZ, True)
chegou, demoras = [0], []


def andar(segundos):
    fim = time.perf_counter() + segundos
    while time.perf_counter() < fim:
        a = time.perf_counter()
        for _ in range(50):
            if not eu.getMessage(0).nClientEvent:
                break
        eu.falando()
        eu.getMyUserID()
        demoras.append(time.perf_counter() - a)
        if eu.voz_pendente:
            eu.aplicar_voz(*pedido)
        while outro.getMessage(0).nClientEvent:
            pass
        while b := outro.acquireUserAudioBlock(VOZ, meu):
            chegou[0] += b.contents.nSamples
            outro.releaseUserAudioBlock(b)
        time.sleep(0.02)


def aplicar(*novo):
    global pedido
    pedido = novo
    a = time.perf_counter()
    eu.aplicar_voz(*novo)
    demoras.append(time.perf_counter() - a)


def resumo(nome):
    pior, lentas = max(demoras), sum(d > 0.25 for d in demoras)
    print("%s: %d voltas, pior %.0f ms, acima de 250 ms: %d" % (nome, len(demoras), pior * 1000, lentas))
    demoras.clear()
    return pior < 1.5 and lentas <= 2


def escuta(nome):
    andar(0.5)
    chegou[0] = 0
    andar(1)
    print(nome, "chegaram", chegou[0], "amostras")
    ok(nome, chegou[0] > 4000)


def conversar(voz):
    fim = time.perf_counter() + SEGUNDOS
    vezes = 0
    while time.perf_counter() < fim:
        v = random.randrange(1, 25) if voz else None
        aplicar(True, False, v, canal)
        andar(random.random() * 0.3)
        aplicar(False, False, v, canal)
        andar(random.random() * 0.25)
        vezes += 1
    return vezes


canal = 1
faulthandler.dump_traceback_later(SEGUNDOS * 4 + 120, exit=True)
print(conversar(False), "falas com a voz normal")
ok("a voz normal não trava", resumo("normal"))
print(conversar(True), "falas com a voz mudada")
ok("a voz mudada não trava", resumo("mudada"))
aplicar(True, False, 1, 1)
escuta("a voz mudada chega na sala")
aplicar(True, False, None, 1)
andar(1)
ok("a voz normal volta", not eu.modificador and eu.falando())
for n, (taxa, canais) in enumerate(((24000, 2), (48000, 2), (16000, 1), (8000, 1), (48000, 1))):
    aplicar(False, False, 2, 0)
    eu.saiu_do_canal()
    c = T.Channel()
    c.nParentID, c.szName, c.nMaxUsers, c.audiocodec.nCodec = 1, "c%d" % n, 9, T.Codec.OPUS_CODEC
    o = c.audiocodec.opus
    o.nSampleRate, o.nChannels, o.nApplication, o.nComplexity, o.nBitRate, o.nTxIntervalMSec = taxa, canais, 2048, 5, 32000, 40
    eu.doJoinChannel(c)
    andar(1)
    canal = eu.getMyChannelID()
    outro.doJoinChannelByID(canal, "")
    andar(0.7)
    aplicar(True, False, 2, canal)
    escuta("canal de %d Hz com %d" % (taxa, canais))
ok("trocar de canal não trava", resumo("canais"))
eu.disconnect()
eu.saiu_do_canal()
a = time.perf_counter()
eu.closeTeamTalk()
ok("fecha rápido", time.perf_counter() - a < 3)
srv.kill()
sys.stdout.flush()
os._exit(1 if falhas else 0)
