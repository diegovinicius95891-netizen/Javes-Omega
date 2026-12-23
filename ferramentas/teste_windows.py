"""Confere no Windows de verdade o que não dá para testar no Linux: o tocador e o download do SDK."""
import hashlib
import os
import sys
import tempfile
import time

os.environ["JAVES_DADOS"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import wx  # noqa: E402

from javes import pastas, sdk, tocador  # noqa: E402

falhas = []


def ok(nome, certo):
    print("OK   " if certo else "FALHA", nome, flush=True)
    if not certo:
        falhas.append(nome)


pastas.preparar()
sdk.instalar(lambda por: None)
achado = pastas.achar_sdk()
ok("SDK baixado do site oficial", bool(achado))
if achado:
    with open(os.path.join(achado, pastas.DLL), "rb") as f:
        print("DLL", hashlib.md5(f.read()).hexdigest())
ok("sons", bool(pastas.achar_sons()))

from javes import forum  # noqa: E402

cats, _ = forum.categorias()
print("fórum:", len(cats), [c["texto"][:70] for c in cats[:3]])
ok("categorias do fórum", len(cats) > 5 and all(c["id"] for c in cats))
tops = next((t for t in (forum.topicos(c["id"])[0] for c in cats) if t), [])
print([t["texto"] for t in tops[:4]])
ok("tópicos do fórum", bool(tops))
msgs, fechado = forum.mensagens(tops[-1]["id"]) if tops else ([], False)
print([(m["titulo"], len(m["corpo"])) for m in msgs[:4]], "fechado:", fechado)
ok("mensagens do fórum", bool(msgs) and all(m["autor"] and m["corpo"] for m in msgs))
print("permissões:", forum.conta.permissoes())
versao, sha, texto = forum.regras()
print("regras:", versao, sha[:12], len(texto))
ok("regras do fórum", len(sha) == 64 and len(texto) > 1000)
try:
    forum.conta.entrar("teste@example.com", "senha-que-nao-existe")
    ok("conta inventada não entra", False)
except forum.ErroForum as e:
    print("recusa:", e)
    ok("conta inventada não entra", not forum.conta.aberta())

app = wx.App()
laco = wx.GUIEventLoop()
wx.EventLoopBase.SetActive(laco)
principal = wx.Frame(None, title="teste", size=(600, 400))
principal.Show()


def rodar(segundos, ate=lambda: False):
    fim = time.time() + segundos
    while time.time() < fim and not ate():
        while laco.Pending():
            laco.Dispatch()
        app.ProcessPendingEvents()
        laco.ProcessIdle()
        time.sleep(0.02)
    return ate()


ok("WebView2 disponível", tocador.disponivel())
t = tocador.Tocador("jNQXAC9IVRw", principal, lambda: None)
rodar(20, lambda: t.estado["estado"] == 1 or t.estado["erro"])
print("incorporado:", t.estado, "volume", t.volume, "ganho", t.ganho())
if t.estado["estado"] == -2 and not t.estado["erro"]:
    print("AVISO: o tocador incorporado não respondeu; o programa passaria para a página")
ok("o tocador incorporado toca abafado", rodar(5, lambda: 0 < t.volume < 1))
ok("achou o processo do tocador", tocador.processo_do_tocador() > 0)
crus = []
contou = t.contou


def espiar(texto):
    if "espia" in texto:
        crus.append(texto)
    else:
        contou(texto)


t.janela.ao_contar = espiar
t.janela.web.AddUserScript("""(function () {
  if (window.top !== window) return;
  window.chrome.webview.addEventListener("message", function (e) {
    window.chrome.webview.postMessage("espia eco " + e.data); });
  setTimeout(function () {
    var v = document.querySelector("video"), p = document.querySelector("#movie_player");
    window.chrome.webview.postMessage("espia pagina " + location.href + " | " + document.title + " | video "
      + (v ? [v.readyState, v.paused, v.muted, v.networkState, v.error && v.error.message].join(",") : "nenhum")
      + " | classes " + (p ? p.className : "") + " | erros " + Array.from(document.querySelectorAll("[id*=error], [class*=error], yt-playability-error-supported-renderers"))
        .filter(function (n) { return n.offsetParent && n.innerText; })
        .slice(0, 6).map(function (n) { return n.tagName + "#" + n.id + "." + n.className + "=" + n.innerText.slice(0, 200); }).join(" ;; ")
      + " | texto " + document.body.innerText.slice(0, 500));
  }, 12000);
})();""")
t.ir_ao_site()
rodar(30, lambda: t.estado["estado"] == 1 or t.recado)
print("site:", t.estado, "recado:", ascii(t.recado), "volume", t.volume, "ganho", t.ganho())
ok("a página do YouTube toca abafada", 0 < t.volume < 1)
ok("a página do YouTube conversa com o programa", t.estado["estado"] != -2)
if t.estado["estado"] != 1:
    ok("o aviso do YouTube chegou ao programa", bool(t.recado))
t.mandar("eco")
ok("o programa consegue mandar ordens para a página", rodar(5, lambda: any("eco" in c for c in crus)))
for cru in crus:
    print(ascii(cru))
if t.estado["estado"] == 1:
    t.mandar("pausar")
    ok("pausou no site", rodar(5, lambda: t.estado["estado"] == 2))
    t.mandar("ir", 10)
    ok("avançou no site", rodar(5, lambda: abs(t.estado["tempo"] - 10) < 1.5))
    t.mandar("tocar")
    ok("voltou a tocar no site", rodar(5, lambda: t.estado["estado"] == 1))
else:
    print("AVISO: o YouTube não tocou neste computador do GitHub; pausar e avançar não foram testados")
t.fechar()
rodar(1)
import subprocess  # noqa: E402

for modo in ("velho", "novo", "lista"):
    r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(os.path.dirname(os.path.abspath(__file__)), "teste_quedas.py"), modo],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    print("quedas,", modo, hex(r.returncode & 0xFFFFFFFF), r.stdout.strip(), "|", " / ".join(r.stderr.strip().splitlines()[:6]))
    if modo != "velho":
        ok("fechar janela com relógio não derruba o programa, " + modo,
           r.returncode == 0 and "relógio batendo: False" in r.stdout)
sys.stdout.flush()
os._exit(1 if falhas else 0)
