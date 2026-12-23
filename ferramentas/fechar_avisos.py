"""Só para os testes: aperta OK no aviso de período de teste que o SDK do TeamTalk mostra ao abrir."""
import ctypes
import sys
import time
from ctypes import wintypes

u = ctypes.windll.user32
fim = time.time() + float(sys.argv[1])
vistos = set()


@ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
def ver(janela, _):
    classe, titulo = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(200)
    u.GetClassNameW(wintypes.HWND(janela), classe, 64)
    u.GetWindowTextW(wintypes.HWND(janela), titulo, 200)
    if classe.value == "#32770" and u.IsWindowVisible(wintypes.HWND(janela)) and janela not in vistos:
        vistos.add(janela)
        print("aviso:", ascii(titulo.value), flush=True)
        if not titulo.value.startswith("Novidades"):
            u.PostMessageW(wintypes.HWND(janela), 0x0010, 0, 0)      # WM_CLOSE
    return True


while time.time() < fim:
    u.EnumWindows(ver, 0)
    time.sleep(0.3)
