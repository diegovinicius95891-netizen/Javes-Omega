"""Mede quanto do tempo cada redução gasta, e quanto de barulho ela tira. medir.py ARQUIVO.dll"""
import ctypes
import math
import random
import sys
import time

d = ctypes.CDLL(sys.argv[1])
P = ctypes.c_void_p
d.red_criar.restype, d.red_passo.argtypes, d.red_soltar.argtypes = P, [P, P, P], [P]
t = time.perf_counter()
r = d.red_criar()
print("abrir: %.0f ms" % (1000 * (time.perf_counter() - t)))
assert r
random.seed(1)
Q = ctypes.c_float * 480
sai, tempos, antes, depois = Q(), [], 0.0, 0.0
for i in range(1500):
    e = Q(*[random.gauss(0, .02) for _ in range(480)])
    t = time.perf_counter()
    assert d.red_passo(r, e, sai) == 1
    tempos.append(1000 * (time.perf_counter() - t))
    if i > 500:
        antes += sum(x * x for x in e)
        depois += sum(x * x for x in sai)
tempos.sort()
print("por bloco de 10 ms: meio %.2f ms, 99%% até %.2f ms, pior %.2f ms" % (tempos[750], tempos[1485], tempos[-1]))
print("chiado: %.1f dB" % (10 * math.log10((depois + 1e-12) / antes)))
d.red_soltar(r)
