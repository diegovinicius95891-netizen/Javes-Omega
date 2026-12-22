"""O tocador oficial do YouTube, em uma janela pequena do programa.

Serve para quando o YouTube não libera o download. É a página de verdade do YouTube, com
as regras dele, e por isso não precisa de conta nem de cookies. O som é capturado do mesmo
jeito que o de qualquer outro programa aberto.

A página e o programa conversam por um endereço local: a cada instante ela conta como está
e recebe o que fazer.
"""
import collections
import ctypes
import json
import os
import re
import secrets
import threading
import time
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import wx

VIDEO = re.compile(r"(?:[?&]v=|youtu\.be/|/shorts/|/embed/|/live/)([\w-]{11})(?![\w-])")
ERROS = {2: "O endereço do vídeo não é válido", 5: "O tocador do YouTube não conseguiu tocar este vídeo",
         100: "Este vídeo não existe mais ou é particular",
         101: "O dono deste vídeo não deixa tocar fora do site do YouTube. Tente outro resultado",
         150: "O dono deste vídeo não deixa tocar fora do site do YouTube. Tente outro resultado"}
PAGINA = """<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Tocador do YouTube</title>
<meta name="referrer" content="strict-origin-when-cross-origin">
<style>html,body{margin:0;height:100%%;background:#000}#v{width:100%%;height:100%%}</style><div id="v"></div>
<script>
var tocador = null, erro = 0;
function onYouTubeIframeAPIReady() {
  tocador = new YT.Player("v", {width: "100%%", height: "100%%", videoId: %(video)s,
    playerVars: {autoplay: 1, playsinline: 1, rel: 0, hl: "pt", origin: location.origin},
    events: {onReady: function (e) { e.target.setVolume(100); e.target.playVideo(); },
             onError: function (e) { erro = e.data; }}});
}
function contar() {
  var t = tocador && tocador.getPlayerState ? tocador : null;
  fetch(location.pathname, {method: "POST", body: JSON.stringify({
    estado: t ? t.getPlayerState() : -2, tempo: t ? t.getCurrentTime() || 0 : 0,
    duracao: t ? t.getDuration() || 0 : 0, erro: erro})
  }).then(function (r) { return r.json(); }).then(function (ordens) {
    ordens.forEach(function (o) {
      if (!t) return;
      if (o[0] === "pausar") t.pauseVideo();
      if (o[0] === "tocar") t.playVideo();
      if (o[0] === "ir") t.seekTo(o[1], true);
    });
  }).catch(function () {}).then(function () { setTimeout(contar, 200); });
}
contar();
</script><script src="https://www.youtube.com/iframe_api"></script></html>"""


class _Processo(ctypes.Structure):       # PROCESSENTRY32W
    _fields_ = [("tam", wintypes.DWORD), ("uso", wintypes.DWORD), ("pid", wintypes.DWORD),
                ("heap", ctypes.c_size_t), ("modulo", wintypes.DWORD), ("linhas", wintypes.DWORD),
                ("pai", wintypes.DWORD), ("prioridade", wintypes.LONG), ("flags", wintypes.DWORD),
                ("nome", ctypes.c_wchar * 260)]


def processo_do_tocador():
    """O processo principal do WebView2, aberto por este programa. Zero se ainda não abriu."""
    k = ctypes.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Processo)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    foto = k.CreateToolhelp32Snapshot(2, 0)
    p, eu = _Processo(), os.getpid()
    p.tam = ctypes.sizeof(p)
    try:
        ok = k.Process32FirstW(foto, ctypes.byref(p))
        while ok:
            if p.pai == eu and p.nome.lower() == "msedgewebview2.exe":
                return p.pid
            ok = k.Process32NextW(foto, ctypes.byref(p))
    finally:
        k.CloseHandle(foto)
    return 0


def disponivel():
    """O WebView2 vem com o Windows 11 e com quase todo Windows 10 atualizado."""
    try:
        import wx.html2 as web
        return web.WebView.IsBackendAvailable(web.WebViewBackendEdge)
    except (ImportError, AttributeError):
        return False


class _Janela(wx.Frame):
    def __init__(self, pai, endereco, ao_fechar):
        import wx.html2 as web
        # sem isto o Edge espera um clique na página para começar
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = "--autoplay-policy=no-user-gesture-required"
        super().__init__(pai, title="Tocador do YouTube", size=(480, 330),
                         style=wx.CAPTION | wx.CLOSE_BOX | wx.RESIZE_BORDER | wx.FRAME_NO_TASKBAR
                         | wx.FRAME_FLOAT_ON_PARENT)
        self.web = web.WebView.New(self, url=endereco, backend=web.WebViewBackendEdge)
        self.Bind(wx.EVT_CLOSE, lambda e: ao_fechar())
        tela = wx.GetClientDisplayRect()
        self.SetPosition((tela.Right - 490, tela.Bottom - 340))
        self.ShowWithoutActivating()


class Tocador:
    """Guarda o último estado contado pela página: estado, tempo, duracao e erro."""
    TOCANDO, PAUSADO, FIM = 1, 2, 0

    def __init__(self, video, pai=None, ao_fechar=None):
        self.estado = {"estado": -2, "tempo": 0, "duracao": 0, "erro": 0}
        self.noticia = 0                 # quando a página falou pela última vez
        self._ordens = collections.deque()
        caminho, dono = "/" + secrets.token_hex(16), self
        pagina = (PAGINA % {"video": json.dumps(video)}).encode("utf-8")

        class Atender(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _responder(self, corpo, tipo):
                self.send_response(200)
                self.send_header("Content-Type", tipo)
                self.send_header("Content-Length", str(len(corpo)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):
                if self.path == caminho:
                    self._responder(pagina, "text/html; charset=utf-8")
                else:
                    self.send_error(404)

            def do_POST(self):
                if self.path != caminho:
                    self.send_error(404)
                    return
                try:
                    d = json.loads(self.rfile.read(min(4096, int(self.headers["Content-Length"]))))
                    dono.estado = {c: float(d[c] or 0) for c in ("estado", "tempo", "duracao", "erro")}
                    dono.noticia = time.monotonic()
                except (ValueError, KeyError, TypeError):
                    pass
                ordens = []
                while dono._ordens:
                    ordens.append(dono._ordens.popleft())
                self._responder(json.dumps(ordens).encode(), "application/json")

        self._servidor = ThreadingHTTPServer(("127.0.0.1", 0), Atender)
        self._servidor.daemon_threads = True
        threading.Thread(target=self._servidor.serve_forever, daemon=True).start()
        self.endereco = "http://127.0.0.1:%d%s" % (self._servidor.server_port, caminho)
        try:
            self.janela = self._abrir(pai, ao_fechar)
        except Exception:
            self._parar_servidor()
            raise

    def _abrir(self, pai, ao_fechar):
        return _Janela(pai, self.endereco, ao_fechar)

    def mandar(self, *ordem):
        self._ordens.append(ordem)

    def ir_para(self):
        self.janela.Raise()
        self.janela.web.SetFocus()

    def _parar_servidor(self):
        threading.Thread(target=self._servidor.shutdown, daemon=True).start()
        self._servidor.server_close()

    def fechar(self):
        self._parar_servidor()
        self.janela.Destroy()
