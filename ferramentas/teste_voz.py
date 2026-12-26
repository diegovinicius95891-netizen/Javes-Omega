"""Fala com voz mudada em uma sala de verdade, no Windows, e procura travas do SDK.

    teste_voz.py PASTA_COM_TT5SRV     sem argumento, baixa o servidor junto com o SDK
"""
import ctypes
import faulthandler
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time

os.environ.setdefault("JAVES_DADOS", tempfile.mkdtemp())
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(AQUI), "app"))
from javes import modificador, pastas, reducao, sdk  # noqa: E402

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
chegou, demoras, som = [0], [], []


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
            k = b.contents
            chegou[0] += k.nSamples
            som.append(struct.unpack("<%dh" % (k.nSamples * k.nChannels), ctypes.string_at(k.lpRawAudio, 2 * k.nSamples * k.nChannels))[::k.nChannels])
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
    if not chegou[0]:            # uma vez em 500 trocas de canal o SDK leva até 2 segundos para começar
        print(nome, "demorou para começar")
        andar(3)
    print(nome, "chegaram", chegou[0], "amostras")
    ok(nome, chegou[0] > 4000)


acabou = threading.Event()
acabou.set()


def conversar(voz):
    fim = time.perf_counter() + SEGUNDOS
    vezes = 0
    while time.perf_counter() < fim:
        v = random.randrange(1, 25) if voz else None
        pc = (random.randrange(1001),) if not acabou.is_set() else ()
        aplicar(True, False, v, canal, *pc)
        andar(random.random() * 0.3)
        aplicar(False, False, v, canal, *pc)
        andar(random.random() * 0.25)
        vezes += 1
    return vezes


def forcas(nome):
    """Quanto chegou do microfone, que é um tom de 200 Hz, e do computador, que é um de 700."""
    andar(0.6)
    som.clear()
    andar(1)
    x = [v for parte in som for v in parte][:9600]
    r = []
    for hz in (200, 700):
        w = 2 * math.pi * hz / 48000
        r.append(round(2 * math.hypot(sum(v * math.cos(w * i) for i, v in enumerate(x)),
                                      sum(v * math.sin(w * i) for i, v in enumerate(x))) / max(1, len(x))))
    print(nome, "microfone", r[0], "computador", r[1])
    return r


def computador():
    """Faz o papel da captura do Windows, de outra linha de execução e no passo dela."""
    n, inicio = 0, time.perf_counter()
    while not acabou.is_set():
        while n * 0.01 < time.perf_counter() - inicio:
            eu.por_pc(struct.pack("<960f", *[0.1 * math.sin(2 * math.pi * 700 * (n * 480 + i // 2) / 48000) for i in range(960)]))
            n += 1
        time.sleep(0.004)


canal = 1
faulthandler.dump_traceback_later(SEGUNDOS * 4.5 + 240, exit=True)
print(conversar(False), "falas com a voz normal")
ok("a voz normal não trava", resumo("normal"))
print(conversar(True), "falas com a voz mudada")
ok("a voz mudada não trava", resumo("mudada"))
aplicar(True, False, 1, 1)
escuta("a voz mudada chega na sala")
aplicar(True, False, None, 1)
andar(1)
ok("a voz normal volta", not eu.modificador and eu.falando())
acabou.clear()
threading.Thread(target=computador, daemon=True).start()
aplicar(False, False, None, 1, 1000)
m, c = forcas("microfone fechado:")
ok("o som do computador sai pelo microfone fechado", c > 2000 and m < 60)
aplicar(True, False, None, 1, 1000)
m, c = forcas("microfone aberto:")
ok("abrir junta a voz ao som", c > 2000 and m > 2000)
aplicar(False, False, None, 1, 1000)
m, c = forcas("fechado de novo:")
ok("fechar tira só a voz", c > 2000 and m < 60)
aplicar(True, False, None, 1, 200)
m, c = forcas("computador em 20 por cento:")
ok("o volume mexe só no som do computador", 300 < c < 1200 and m > 2000)
eu.cfg["microfone"] = 0
aplicar(True, False, None, 1, 1000)
m, c = forcas("ganho do microfone em zero:")
ok("o ganho mexe só no microfone", c > 2000 and m < 60)
eu.cfg["microfone"] = 50
aplicar(True, False, None, 1)
andar(1)
m, c = forcas("sem o computador:")
ok("volta a ser só a voz", m > 2000 and c < 60 or not eu.modificador)
print(conversar(True), "falas com a voz mudada e o som junto")
ok("com o som junto não trava", resumo("computador"))
acabou.set()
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

# as reduções de ruído e as predefinições; a forte é baixada de verdade, como no programa
fim, erros = threading.Event(), []
baixador = reducao.Baixador(lambda erro: (erros.append(erro), fim.set()))
ok("baixou a redução forte", fim.wait(120) and erros == [""] and reducao.tem_forte())
for modo, nome in ((0, "Rádio e locução"), (2, ""), (3, ""), (3, "Gospel, louvor"), (3, "Música, teclado e piano")):
    eu.cfg["reducao"], eu.cfg["predefinicao"] = modo, nome
    aplicar(True, False, None, canal)
    andar(1.5)
    escuta("redução %d, predefinição %s" % (modo, nome or "natural"))
    estado = eu.modificador._d.mv_estado_reducao(eu.modificador._m)
    ok("a redução está em uso", estado == (2 if modo else 0) and not eu.modificador.reducao_parou())
    if nome:
        m, c = forcas(nome)
        ok("a predefinição deixa o som passar", modo == 3 and "Música" not in nome or m > 2000)
fim_da_troca = time.perf_counter() + SEGUNDOS / 2
while time.perf_counter() < fim_da_troca:
    eu.cfg["reducao"], eu.cfg["predefinicao"] = random.randrange(4), random.choice(modificador.predefinicoes())[0]
    aplicar(random.random() < .8, False, random.choice((None, None, 1, 5)), canal)
    andar(random.random() * 0.4)
ok("trocar redução e predefinição não trava", resumo("tratamento"))
eu.cfg["reducao"] = 3
aplicar(True, False, None, canal)
andar(1.5)
reducao.remover()
ok("dá para remover a forte em uso", not reducao.tem_forte())
eu.disconnect()
eu.saiu_do_canal()
a = time.perf_counter()
eu.closeTeamTalk()
ok("fecha rápido", time.perf_counter() - a < 3)
srv.kill()
sys.stdout.flush()
os._exit(1 if falhas else 0)
