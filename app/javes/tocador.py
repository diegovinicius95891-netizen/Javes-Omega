"""O tocador oficial do YouTube, em uma janela pequena do programa.

É a página de verdade do YouTube, com as regras dele, e por isso não precisa de conta. O som é capturado do mesmo
jeito que o de qualquer outro programa aberto.

A página e o programa conversam por um endereço local: a cada instante ela conta como está
e recebe o que fazer.

Quando o tocador incorporado não toca, porque o dono do vídeo não permite ou porque o
YouTube desconfia da conexão, a mesma janela abre a página
normal do vídeo em youtube.com, como um navegador. Aí a conversa é pelo canal de mensagens
do WebView2.
"""
import collections
import ctypes
import json
import os
import re
import secrets
import threading
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import wx

VIDEO = re.compile(r"(?:[?&]v=|youtu\.be/|/shorts/|/embed/|/live/)([\w-]{11})(?![\w-])")
ERROS = {2: "O endereço do vídeo não é válido", 5: "O tocador do YouTube não conseguiu tocar este vídeo",
         100: "Este vídeo não existe mais ou é particular",
         101: "O dono deste vídeo só deixa tocar no site do YouTube",
         150: "O dono deste vídeo só deixa tocar no site do YouTube"}
BAIXINHO = 3                             # volume da página, em por cento, se o ajuste abaixo não funcionar
FATOR = 0.001                            # o que sai no computador da pessoa: 60 dB abaixo, inaudível
# Entra em toda página do YouTube, também na do tocador incorporado, antes do código dela. A
# página pensa que está no volume normal, e o elemento de vídeo toca mil vezes mais baixo. A
# captura é em ponto flutuante, então aumentar de volta não perde qualidade.
ABAFAR = r"""(function () {
  if (!/(^|\.)(youtube|youtube-nocookie)\.com$/.test(location.hostname)) return;
  var p = HTMLMediaElement.prototype, d = Object.getOwnPropertyDescriptor(p, "volume"), tocar = p.play;
  if (!d || !d.set || !d.configurable) return;
  var pedidos = new WeakMap();
  Object.defineProperty(p, "volume", {configurable: true, enumerable: d.enumerable,
    get: function () { return pedidos.has(this) ? pedidos.get(this) : 1; },
    set: function (v) { v = +v; if (!(v >= 0 && v <= 1)) { d.set.call(this, v); return; }
      pedidos.set(this, v); d.set.call(this, v * FATOR); }});
  function abafar(m) { if (m instanceof HTMLMediaElement && !pedidos.has(m)) m.volume = 1; }
  p.play = function () { abafar(this); return tocar.apply(this, arguments); };
  ["loadstart", "loadedmetadata", "play"].forEach(function (n) {
    document.addEventListener(n, function (e) { abafar(e.target); }, true); });
  window.javesFator = FATOR;
  if (window.top !== window) {
    var avisar = function () { window.top.postMessage({javesFator: FATOR}, "*"); };
    avisar(); setInterval(avisar, 500);
  }
})();""".replace("FATOR", str(FATOR))
SEM_SAIDA = (2, 100)                     # erros que a página do vídeo também daria
SITE = r"""(function () {
  if (window.top !== window || !/(^|\.)youtube\.com$/.test(location.hostname)) return;
  function video() { return document.querySelector("#movie_player video") || document.querySelector("video"); }
  window.chrome.webview.addEventListener("message", function (e) {
    var v = video(), o;
    try { o = JSON.parse(e.data); } catch (x) { return; }
    if (!v) return;
    if (o[0] === "pausar") v.pause();
    if (o[0] === "tocar") v.play();
    if (o[0] === "ir") v.currentTime = o[1];
  });
  setInterval(function () {
    var v = video(), p = document.querySelector("#movie_player"), estado = -1;
    var anuncio = !!(p && p.classList.contains("ad-showing"));
    if (v && v.readyState > 1) estado = v.ended && !anuncio ? 0 : v.paused ? 2 : 1;
    var vol = 0;
    if (p && p.setVolume && p.getVolume) {
      if (p.isMuted && p.isMuted()) p.unMute();
      var alvo = window.javesFator ? 100 : BAIXINHO;
      if (p.getVolume() !== alvo) p.setVolume(alvo);
      vol = p.getVolume() * (window.javesFator || 1);
    }
    var r = Array.from(document.querySelectorAll(
      "yt-playability-error-supported-renderers, .ytp-error-content-wrap-reason")).find(function (n) {
        return n.offsetParent && n.innerText.trim(); });
    window.chrome.webview.postMessage(JSON.stringify({
      video: new URLSearchParams(location.search).get("v") || "", estado: estado, anuncio: anuncio, volume: vol,
      tempo: v && !anuncio ? v.currentTime || 0 : 0, duracao: v && !anuncio && isFinite(v.duration) ? v.duration : 0,
      recado: r && estado !== 1 ? r.innerText.trim().slice(0, 200) : ""}));
  }, 300);
})();""".replace("BAIXINHO", str(BAIXINHO))
PAGINA = r"""<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Tocador do YouTube</title>
<meta name="referrer" content="strict-origin-when-cross-origin">
<style>html,body{margin:0;height:100%%;background:#000}#v{width:100%%;height:100%%}</style><div id="v"></div>
<script>
var tocador = null, erro = 0, fator = 1;
window.addEventListener("message", function (e) {
  if (/^https:\/\/www\.youtube(-nocookie)?\.com$/.test(e.origin) && e.data && e.data.javesFator)
    fator = e.data.javesFator;
});
function onYouTubeIframeAPIReady() {
  tocador = new YT.Player("v", {width: "100%%", height: "100%%", videoId: %(video)s,
    playerVars: {autoplay: 1, playsinline: 1, rel: 0, hl: "pt", origin: location.origin},
    events: {onReady: function (e) { e.target.unMute(); e.target.setVolume(fator < 1 ? 100 : %(volume)d); e.target.playVideo(); },
             onError: function (e) { erro = e.data; }}});
}
function contar() {
  var t = tocador && tocador.getPlayerState ? tocador : null;
  fetch(location.pathname, {method: "POST", body: JSON.stringify({
    estado: t ? t.getPlayerState() : -2, tempo: t ? t.getCurrentTime() || 0 : 0,
    duracao: t ? t.getDuration() || 0 : 0, erro: erro, volume: t ? t.getVolume() * fator : 0})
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
    def __init__(self, pai, endereco, ao_fechar, ao_contar):
        import wx.html2 as web
        # sem isto o Edge espera um clique na página para começar
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = "--autoplay-policy=no-user-gesture-required"
        super().__init__(pai, title="Tocador do YouTube", size=(480, 330),
                         style=wx.CAPTION | wx.CLOSE_BOX | wx.RESIZE_BORDER | wx.FRAME_NO_TASKBAR
                         | wx.FRAME_FLOAT_ON_PARENT)
        self.ao_contar = ao_contar
        self.web = web.WebView.New(self, url=endereco, backend=web.WebViewBackendEdge)
        self.web.AddScriptMessageHandler("javes")
        self.web.AddUserScript(ABAFAR)
        self.web.AddUserScript(SITE)
        self.web.Bind(web.EVT_WEBVIEW_SCRIPT_MESSAGE_RECEIVED, lambda e: self.ao_contar(e.GetString()))
        self.web.Bind(web.EVT_WEBVIEW_NEWWINDOW, lambda e: None)      # nada abre outra janela
        self.Bind(wx.EVT_CLOSE, lambda e: ao_fechar())
        tela = wx.GetClientDisplayRect()
        self.SetPosition((tela.Right - 490, tela.Bottom - 340))
        self.ShowWithoutActivating()

    def abrir(self, endereco):
        self.web.LoadURL(endereco)

    def mandar(self, texto):
        """ICoreWebView2::PostWebMessageAsString. O RunScript do wx usa eval, que o YouTube bloqueia."""
        objeto = ctypes.c_void_p(int(self.web.GetNativeBackend()))
        tabela = ctypes.cast(objeto, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        ctypes.WINFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_wchar_p)(tabela[33])(objeto, texto)


class Tocador:
    """Guarda o último estado contado pela página: estado, tempo, duracao e erro."""
    TOCANDO, PAUSADO, FIM = 1, 2, 0

    def __init__(self, video, pai=None, ao_fechar=None):
        self.video, self.no_site, self.recado = video, False, ""
        self.volume = 0                  # o que a página informou; zero é desconhecido
        self.estado = self._novo()
        self._ordens = collections.deque()
        caminho, dono = "/" + secrets.token_hex(16), self
        pagina = (PAGINA % {"video": json.dumps(video), "volume": BAIXINHO}).encode("utf-8")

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
                    if not dono.no_site:
                        dono.volume = float(d.get("volume") or 0)
                        dono.estado = {c: float(d[c] or 0) for c in ("estado", "tempo", "duracao", "erro")}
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
        return _Janela(pai, self.endereco, ao_fechar, self.contou)

    @staticmethod
    def _novo():
        return {"estado": -2, "tempo": 0, "duracao": 0, "erro": 0}

    def ganho(self):
        """Quanto aumentar o som capturado para compensar o volume baixo da página.

        A página toca quase muda, e a pessoa ouve a transmissão que volta do servidor. Assim
        o volume da sala e o volume para ela ficam separados."""
        return min(5000.0, 100.0 / self.volume) if self.volume > 0 else 1.0

    def ir_ao_site(self):
        """Troca o tocador incorporado pela página do vídeo em youtube.com."""
        self.no_site, self.estado, self.volume = True, self._novo(), 0
        self.janela.abrir("https://www.youtube.com/watch?v=" + self.video)

    def contou(self, texto):
        """O que a página do YouTube informou. Outro vídeo na tela quer dizer que este acabou."""
        try:
            d = json.loads(texto)
            d = json.loads(d) if isinstance(d, str) else d
            if not self.no_site or not isinstance(d, dict):
                return
            if d["video"] and d["video"] != self.video:
                self.estado = {**self.estado, "estado": self.FIM, "duracao": self.estado["duracao"] or 1}
                return
            self.recado, self.volume = str(d["recado"]), float(d.get("volume") or 0)
            novo = {"estado": float(d["estado"]), "erro": 0}
            if not d["anuncio"]:                 # durante um anúncio, o tempo da música fica parado
                novo.update(tempo=float(d["tempo"]), duracao=float(d["duracao"]))
            self.estado = {**self.estado, **novo}
        except (ValueError, KeyError, TypeError):
            pass

    def mandar(self, *ordem):
        if self.no_site:
            self.janela.mandar(json.dumps(ordem))
        else:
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
