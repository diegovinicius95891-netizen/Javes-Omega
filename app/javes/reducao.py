"""As reduções de ruído do microfone.

A leve vem com o programa. A forte é grande, então só quem escolhe baixa, do ramo "reducao" do repositório
do programa. O endereço aponta para um commit exato e o arquivo é conferido, então ele não muda sozinho.
"""
import hashlib
import logging
import os
import tempfile
import threading
import urllib.request
import zipfile

from . import REPOSITORIO, VERSAO, pastas

DESLIGADA, SIMPLES, LEVE, FORTE = range(4)
NOMES = ["Desligada", "Simples, a do TeamTalk", "Leve, para qualquer computador", "Forte, para quem tem computador melhor"]
ENDERECO = os.environ.get("JAVES_REDUCAO") or (
    "https://raw.githubusercontent.com/%s/63afd77c79e00f88affd493dad616ad02580c64c/reducao-forte.zip" % REPOSITORIO)
SHA256 = "047a61c002ff6ec4de10bfdbcd55e97acfa235e67092aa87ca5b59f7dc163c0e"
TAMANHO = 13104645
MB = "%d MB" % round(TAMANHO / 1e6)
ARQUIVOS = ("ruido_forte.dll", "LICENCA-DeepFilterNet.txt")
_LEVE = os.path.join(pastas.EXTERNOS, "ruido_leve.dll")
_PASTA = os.path.join(pastas.DADOS, "reducao")
_FORTE = os.path.join(_PASTA, ARQUIVOS[0])


def tem_forte():
    return os.path.isfile(_FORTE)


def caminho(modo):
    """A DLL da redução, ou vazio quando ela não passa por aqui. Sem a forte, fica a leve."""
    if modo == FORTE and tem_forte():
        return _FORTE
    return _LEVE if modo >= LEVE else ""


def limpar():
    """Apaga o que ficou de uma remoção: uma DLL em uso não pode ser apagada, só mudar de nome."""
    try:
        for nome in os.listdir(_PASTA):
            if nome.endswith(".velha"):
                os.remove(os.path.join(_PASTA, nome))
    except OSError:
        pass


def remover():
    n = 0
    while os.path.exists("%s.%d.velha" % (_FORTE, n)):
        n += 1
    os.rename(_FORTE, "%s.%d.velha" % (_FORTE, n))
    limpar()


class Baixador:
    """Baixa a forte em outra linha de execução. ao_terminar(erro) é chamado de lá; erro vazio é sucesso,
    e quem cancela não recebe nada."""

    def __init__(self, ao_terminar):
        self.percentual, self._parar, self._ao_terminar = 0, threading.Event(), ao_terminar
        threading.Thread(target=self._rodar, daemon=True).start()

    def cancelar(self):
        self._parar.set()

    def _rodar(self):
        erro = ""
        try:
            self._baixar()
        except ValueError as e:
            logging.error("Redução forte: %s", e)
            erro = "o arquivo não chegou inteiro"
        except (OSError, zipfile.BadZipFile) as e:
            logging.error("Redução forte: %r", e)
            erro = "não consegui baixar. Confira a internet e o espaço no disco"
        except Exception:
            logging.exception("Redução forte")
            erro = "erro inesperado"
        if not self._parar.is_set():
            self._ao_terminar(erro)

    def _baixar(self):
        with tempfile.TemporaryDirectory(dir=pastas.DADOS, prefix="baixando-", ignore_cleanup_errors=True) as pasta:
            arquivo, conta, feito = os.path.join(pasta, "r.zip"), hashlib.sha256(), 0
            pedido = urllib.request.Request(ENDERECO, headers={"User-Agent": "Javes_Omega/" + VERSAO})
            with urllib.request.urlopen(pedido, timeout=20) as r, open(arquivo, "wb") as f:
                while bloco := r.read(1 << 16):
                    if self._parar.is_set():
                        return
                    feito += len(bloco)
                    if feito > TAMANHO:
                        break
                    conta.update(bloco)
                    f.write(bloco)
                    self.percentual = min(99, 100 * feito // TAMANHO)
            if feito != TAMANHO or conta.hexdigest() != SHA256:
                raise ValueError("vieram %d bytes, com resumo %s" % (feito, conta.hexdigest()))
            os.makedirs(_PASTA, exist_ok=True)
            with zipfile.ZipFile(arquivo) as z:
                for nome in reversed(ARQUIVOS):          # a DLL por último: é ela que diz que está pronto
                    z.extract(nome, pasta)
                    if self._parar.is_set():
                        return
                    os.replace(os.path.join(pasta, nome), os.path.join(_PASTA, nome))
