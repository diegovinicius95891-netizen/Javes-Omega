"""Baixa o SDK do TeamTalk do site oficial, no computador de cada pessoa.

O SDK e os sons são da BearWare.dk e não vêm com o programa. O SDK baixado é a versão de
teste que ela oferece a todos, sem nenhuma alteração.
"""
import hashlib
import logging
import os
import shutil
import struct
import subprocess
import tempfile
import urllib.error
import urllib.request

from . import VERSAO, pastas

PAGINA = "https://bearware.dk/?p=419"
_BASE = "https://bearware.dk/teamtalksdk/"
# A primeira é a versão com que o programa foi testado; a outra serve se ela sair do ar
ENDERECOS = os.environ.get("JAVES_SDK", "").split() or [
    _BASE + "v5.22a/tt5sdk_v5.22a_win64.7z", _BASE + "v5.23a/tt5sdk_v5.23a_win64.7z"]
SETE = os.path.join(pastas.EXTERNOS, "7za.exe")
LIMITE = 500 * 1024 * 1024
_SONS = os.environ.get("JAVES_SONS") or (
    "https://raw.githubusercontent.com/BearWare/TeamTalk5/0c052d3e30a63c1bdad4f717d152e54d38b47d02/Setup/Client/Sounds/")
SONS = {
    "broadcast_msg": "a4785eb2ab8b243ad043fba812cb830347412c75ecb5e8d8587bc2ae9a334aba",
    "channel_msg": "7c9d43c36d1b8e206da157eecdd8d9a1c0692eac4ff0eb68b2aa4c884f19f4ac",
    "channel_msg_sent": "884d7f69329db7030e7df88b8129a4fa6dd6012da5435a3d8e485a2087f050a3",
    "filetx_complete": "72b2aecd7e4dd0898eb302d685e9f00399ea4ae6a50422985ca165e3e0614645",
    "fileupdate": "691a579d6f7eb5911b82a08477d5fe1d36880b058ea36f41ca9aebea4364704e",
    "hotkey": "6d7205909a2de482f0bdcf84f14f7d46ad75766e3fda8420394755a3bafff213",
    "logged_off": "b26c4f1a8023006ab05a5dd0047b4ebfc8b392835056c2c6041475bb2907b2de",
    "logged_on": "f31080788cebf5dda81dbba0ec44b12c91d6073b3159cad290a4466a7e5a681f",
    "mute_all": "0f95ef619fbc611b465ee1cbc1117af5798eb9cb61ca025b45927a3f046b7f48",
    "newuser": "672dea16c82032c6c7a5d78a53b72e3eaa9123d9d7b701628a1b026fc014619c",
    "questionmode": "40a5e6a32eff045e1f84c1e5deb7513080a744f8ea961a968f945af351dd75ef",
    "removeuser": "a27155b71ea496eca5fdd1bde9c346789279241da1682da0f96d6a446371f932",
    "serverlost": "eb3d3bdf2d3d45433418182cdd264d1075456e2eb0fea8af7016d6222049e653",
    "txqueue_start": "7ef2a90552ccb9188ce102850844cc3d08b2430d5a35c6ddee7a9fd9e8a47ed9",
    "txqueue_stop": "35c42d2c0ab4c8ef08af3624a9998f8bccb9b4e9a763e77b75de6b4be14508bc",
    "unmute_all": "95772200cb1fd1dc51d310c0b66411670d64fee3688c744aa059e9560210ee3e",
    "user_msg": "73a39220c0281efb36ae0c9c4b6ec1e677b6037bb41f1c866170554915d9fd31",
    "user_msg_sent": "95f8907c05cb7091ad9ee69579958b0758eb3e453f18f0d5ef24bf0da8b220b9",
    "voiceact_off": "a067d073615a2ed7d594070cb5e9a5841f5826952547596f81f861c3e1d2c685",
    "voiceact_on": "3998b2443ce1581e6bcd5c71b7b1d1c402583807ec132a3b0fa259736f55483e",
    "vox_me_disable": "a13f3aca3b1c3a9810cf63fed279965d7ad63a3f09155dd6eb351ad60ba0120b",
    "vox_me_enable": "77e99955e016aaa5854b37fba2684432558fba24c93a92dd26b62086b0e8dbdc",
}


class ErroSDK(Exception):
    pass


class Cancelado(Exception):
    pass


def _abrir(endereco):
    return urllib.request.urlopen(urllib.request.Request(
        endereco, headers={"User-Agent": "Javes_Omega/" + VERSAO}), timeout=20)


def _baixar(endereco, destino, andar):
    with _abrir(endereco) as r, open(destino, "wb") as f:
        total, feito = int(r.headers.get("Content-Length") or 0), 0
        while bloco := r.read(1 << 17):
            feito += len(bloco)
            if feito > LIMITE:
                raise ErroSDK("O arquivo do SDK é grande demais")
            f.write(bloco)
            andar(min(99, 100 * feito // total) if total else 0)
    if total and feito != total:
        raise ErroSDK("O download foi interrompido")


def _de_64_bits(dll):
    with open(dll, "rb") as f:
        inicio = f.read(4096)
    if inicio[:2] != b"MZ":
        return False
    pe = struct.unpack_from("<I", inicio, 60)[0]
    return inicio[pe:pe + 4] == b"PE\0\0" and struct.unpack_from("<H", inicio, pe + 4)[0] == 0x8664


def _extrair(arquivo, pasta):
    """Tira do pacote só o que o programa usa, e a licença."""
    r = subprocess.run([SETE, "x", "-y", "-bd", "-o" + pasta, arquivo, "-r", "TeamTalk5.dll", "TeamTalk5.py",
                        "License.txt"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, creationflags=0x08000000, timeout=300)
    achada = pastas.procurar_sdk(pasta)
    if r.returncode or not achada or not _de_64_bits(os.path.join(achada, pastas.DLL)):
        logging.error("Extração do SDK, código %d: %s", r.returncode, r.stdout.decode("utf-8", "replace")[-1500:])
        raise ErroSDK("O arquivo do SDK não veio como eu esperava")
    pastas.guardar_sdk(achada)
    for atual, _, nomes in os.walk(pasta):
        for nome in nomes:
            if nome.lower() == "license.txt":
                shutil.copyfile(os.path.join(atual, nome), os.path.join(pastas.DADOS, "sdk", "LICENCA-SDK.txt"))
                return


def baixar_sons():
    """Sem os sons o programa funciona do mesmo jeito, então uma falha aqui não impede nada."""
    if pastas.achar_sons():
        return
    provisoria = os.path.join(pastas.DADOS, "sons.tmp")
    try:
        shutil.rmtree(provisoria, ignore_errors=True)
        os.makedirs(provisoria)
        for nome, certo in SONS.items():
            with _abrir(_SONS + nome + ".wav") as r:
                dados = r.read(5 << 20)
            if hashlib.sha256(dados).hexdigest() != certo:
                raise ValueError("som diferente do esperado: " + nome)
            with open(os.path.join(provisoria, nome + ".wav"), "wb") as f:
                f.write(dados)
        os.replace(provisoria, os.path.join(pastas.DADOS, "sons"))
    except (OSError, ValueError):
        logging.exception("Não consegui baixar os sons")
        shutil.rmtree(provisoria, ignore_errors=True)


def instalar(andar):
    """Baixa, confere e guarda. andar(porcentagem) pode levantar Cancelado."""
    ultimo = "O site da BearWare não respondeu. Confira a internet"
    with tempfile.TemporaryDirectory(dir=pastas.DADOS, prefix="baixando-", ignore_cleanup_errors=True) as pasta:
        arquivo = os.path.join(pasta, "sdk.7z")
        for endereco in ENDERECOS:
            try:
                _baixar(endereco, arquivo, andar)
                _extrair(arquivo, os.path.join(pasta, "aberto"))
                break
            except ErroSDK as e:
                logging.error("SDK de %s: %s", endereco, e)
                ultimo = str(e)
            except (OSError, ValueError, struct.error, subprocess.SubprocessError) as e:
                logging.error("SDK de %s: %r", endereco, e)
        else:
            raise ErroSDK(ultimo)
    andar(99)
    baixar_sons()
