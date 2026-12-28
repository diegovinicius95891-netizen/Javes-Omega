"""Camada sobre o SDK do TeamTalk: som, volume, eventos sonoros e utilidades.

Os nomes e as contas seguem o cliente oficial (Client/qtTeamTalk, arquivos
utilsound.cpp e utiltt.cpp).
"""
import math
import ctypes
import os
import sys
import time
import winsound
from ctypes import byref
from types import SimpleNamespace

from . import reducao
from .modificador import Modificador, predefinicoes
from .pastas import EXTERNOS, achar_sdk, achar_sons

sys.path.insert(0, os.path.join(achar_sdk() or "", "TeamTalkPy"))
import TeamTalk5 as T  # noqa: E402

# O módulo Python do SDK 5.22 erra o nome do tipo na conferência de tamanho desta
# estrutura e quebra ao criá-la. Pulamos só essa conferência, sem alterar o SDK.
T.SoundDeviceEffects.__init__ = lambda self: None
# Também declara um argumento a mais em TT_SetUserMute do que a função tem na DLL.
T._SetUserMute.argtypes = [T._TTInstance, T.INT32, T.INT32, T.BOOL]

PASTA_SONS = achar_sons()
VIRTUAL = T.TT_SOUNDDEVICE_ID_TEAMTALK_VIRTUAL
IGNORAR = T.TT_MEDIAPLAYBACK_OFFSET_IGNORE

# id, arquivo, descrição (tabela de utilsound.cpp)
SONS = [
    ("abertura", "", "Abertura do programa"),          # este é do próprio programa
    ("entrou_canal", "newuser", "Usuário entrou no canal"),
    ("saiu_canal", "removeuser", "Usuário saiu do canal"),
    ("conexao_perdida", "serverlost", "Conexão com o servidor perdida"),
    ("msg_privada", "user_msg", "Mensagem privada recebida"),
    ("msg_privada_enviada", "user_msg_sent", "Mensagem privada enviada"),
    ("msg_canal", "channel_msg", "Mensagem de canal recebida"),
    ("msg_canal_enviada", "channel_msg_sent", "Mensagem de canal enviada"),
    ("msg_global", "broadcast_msg", "Mensagem global recebida"),
    ("tecla_falar", "hotkey", "Pressionar para falar"),
    ("arquivos", "fileupdate", "Lista de arquivos atualizada"),
    ("transferencia", "filetx_complete", "Transferência de arquivo concluída"),
    ("modo_pergunta", "questionmode", "Modo de pergunta"),
    ("entrou_servidor", "logged_on", "Usuário conectou-se ao servidor"),
    ("saiu_servidor", "logged_off", "Usuário desconectou-se do servidor"),
    ("voz_ligada", "vox_me_enable", "Ativação por voz ligada"),
    ("voz_desligada", "vox_me_disable", "Ativação por voz desligada"),
    ("mudo_ligado", "mute_all", "Mudo para todos ligado"),
    ("mudo_desligado", "unmute_all", "Mudo para todos desligado"),
    ("fila_inicio", "txqueue_start", "Chegou a sua vez de falar"),
    ("fila_fim", "txqueue_stop", "Terminou a sua vez de falar"),
    ("transmissao_iniciada", "voiceact_on", "Ativação por voz começou a transmitir"),
    ("transmissao_parada", "voiceact_off", "Ativação por voz parou de transmitir"),
]
_ARQUIVO_SOM = {i: a for i, a, _ in SONS}

ERROS = {
    1000: "Erro de sintaxe", 1001: "Comando desconhecido",
    1002: "Este programa não é compatível com o servidor, a ação não pode ser feita",
    1003: "O servidor usa um protocolo incompatível", 1004: "Codec de áudio desconhecido",
    1005: "Nome de usuário inválido", 2001: "Senha do canal incorreta",
    2002: "Nome de usuário ou senha incorretos", 2003: "O servidor está cheio",
    2004: "O canal está cheio", 2005: "Você foi banido deste servidor",
    2006: "Você não tem permissão para isso", 2008: "O limite de armazenamento foi atingido",
    2010: "Senha de operador incorreta", 2011: "A taxa de bits passa do limite permitido",
    2012: "Conexões demais a partir do seu endereço IP", 2013: "O limite de canais foi atingido",
    2014: "Comandos demais em pouco tempo", 2015: "Você foi banido deste canal",
    2016: "Transferências de arquivo demais", 3000: "Você não está conectado",
    3001: "Você já está conectado", 3002: "Você não está em um canal",
    3003: "Você já está neste canal", 3004: "O canal já existe", 3005: "Canal não encontrado",
    3006: "Usuário não encontrado", 3007: "Banimento não encontrado",
    3008: "Transferência não encontrada", 3009: "Falha ao abrir o arquivo",
    3010: "Conta não encontrada", 3011: "Arquivo não encontrado", 3012: "O arquivo já existe",
    3013: "O compartilhamento de arquivos está desativado", 3015: "O canal tem usuários",
    3016: "O serviço de login não está disponível", 3017: "Este canal não pode ser oculto",
    10000: "Falha no dispositivo de entrada de som", 10001: "Falha no dispositivo de saída de som",
    10002: "Falha ao iniciar o codec de áudio", 10003: "Falha no processador de áudio",
    10004: "Eventos demais na fila", 10005: "Falha nos efeitos do dispositivo de som",
}


def erro_texto(codigo, original=""):
    return ERROS.get(codigo) or original or "Erro %d" % codigo


def para_volume(percentual):
    """refVolume() do cliente oficial: 50 por cento equivale ao volume original."""
    if percentual <= 0:
        return 0
    return min(32000, int(82.832 * math.exp(0.0508 * percentual) - 50))


def ganho_da_sala(percentual):
    """O volume de uma transmissão, em milésimos. 50 é o som original, e 100 é oito vezes ele."""
    if percentual <= 50:
        return para_volume(percentual)
    return round(1000 * 8 ** ((min(100, percentual) - 50) / 50))


def para_percentual(volume):
    if volume <= 0:
        return 0
    return max(0, min(100, int(math.log((volume + 50) / 82.832) / 0.0508 + .5)))


def foto(estrutura):
    """Copia os campos simples de uma estrutura do SDK para um objeto Python leve."""
    valores = {}
    for nome, *_ in estrutura._fields_:
        v = getattr(estrutura, nome)
        if isinstance(v, (int, str, float)):
            valores[nome] = v
    return SimpleNamespace(**valores)


def partes_de_texto(texto, tipo, uid=0, canal=0):
    """Divide um texto longo em mensagens de até 511 bytes em UTF-8.

    O limite do TeamTalk é em bytes. A função buildTextMessage() do módulo Python
    conta letras, e no Windows isso faz sumir o fim das partes com acento.
    """
    pedacos, atual, usado = [], [], 0
    for letra in texto:
        peso = len(letra.encode("utf-8", "replace"))
        if usado + peso > T.TT_STRLEN - 1:
            pedacos.append("".join(atual))
            atual, usado = [], 0
        atual.append(letra)
        usado += peso
    pedacos.append("".join(atual))
    mensagens = []
    for n, pedaco in enumerate(pedacos):
        m = T.TextMessage()
        m.nMsgType, m.nToUserID, m.nChannelID = tipo, uid, canal
        m.szMessage, m.bMore = pedaco, n < len(pedacos) - 1
        mensagens.append(m)
    return mensagens


def tamanho_legivel(n):
    for unidade in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unidade == "GB":
            return ("%d %s" if unidade == "bytes" else "%.1f %s") % (n, unidade)
        n /= 1024


def codec_padrao():
    c = T.AudioCodec()
    c.nCodec = T.Codec.OPUS_CODEC
    o = c.opus
    o.nSampleRate, o.nChannels, o.nApplication = 48000, 1, T.OPUS_APPLICATION_VOIP
    o.nComplexity, o.bFEC, o.bDTX, o.nBitRate = 10, True, False, 32000
    o.bVBR, o.bVBRConstraint, o.nTxIntervalMSec, o.nFrameSizeMSec = True, False, 40, 0
    return c


def pacotes_de_som():
    if not PASTA_SONS:
        return []
    return sorted(p for p in os.listdir(PASTA_SONS) if os.path.isdir(os.path.join(PASTA_SONS, p)))


def tempo(segundos):
    h, resto = divmod(int(segundos or 0), 3600)
    return "%d:%02d:%02d" % (h, *divmod(resto, 60)) if h else "%d:%02d" % divmod(resto, 60)


class Nucleo(T.TeamTalk):
    def __init__(self, cfg):
        self.cfg = cfg
        if cfg["licenca_nome"] and cfg["licenca_chave"]:
            T.setLicense(cfg["licenca_nome"], cfg["licenca_chave"])
        super().__init__()
        self.entrada = self.saida = None
        self.canal_agc = None      # AudioConfig do canal atual, se ele controlar o ganho
        self._fechado = False
        self.modificador = None    # modificador.Modificador, enquanto a voz está mudada
        self.canal_da_sessao = 0   # o canal em que o SDK ainda espera a voz do modificador
        self.sessao_de_voz, self.espera_sdk = 0, 0.0
        self.sem_tratamento = False              # o microfone não abriu pelo programa; fica o do SDK
        self.por_voz = False       # a ativação por voz foi pedida
        self.voz_pendente = False  # o SDK ainda não aceitou o último pedido
        self.filtro = lambda evento: True      # trocado pela janela, para o não perturbe

    def closeTeamTalk(self):
        if not getattr(self, "_fechado", True):
            self._fechado = True
            self.fechar_modificador()
            super().closeTeamTalk()

    # ---- estado -----------------------------------------------------------
    def tem(self, flag):
        return bool(self.getFlags() & flag)

    def conectado(self):
        return self.tem(T.ClientFlags.CLIENT_AUTHORIZED)

    def falando(self):
        if self.modificador:
            return self.modificador.falando()
        f, C = self.getFlags(), T.ClientFlags
        return bool(f & C.CLIENT_TX_VOICE or
                    (f & C.CLIENT_SNDINPUT_VOICEACTIVATED and f & C.CLIENT_SNDINPUT_VOICEACTIVE))

    def fechar_modificador(self):
        if self.modificador:
            self.modificador.fechar()
            self.modificador, self.voz_pendente = None, True

    def saiu_do_canal(self):
        """O número do canal pode voltar com outro codec, então a sessão velha não serve mais."""
        self.fechar_modificador()
        if self.canal_da_sessao:
            self.canal_da_sessao = -1

    def _mic_windows(self):
        """O identificador do microfone no Windows; vazio é o padrão de comunicação."""
        if not self.entrada:
            return ""
        wasapi = [d for d in self.dispositivos() if d.nSoundSystem == T.SoundSystem.SOUNDSYSTEM_WASAPI and
                  d.nMaxInputChannels > 0]
        if self.entrada.nSoundSystem == T.SoundSystem.SOUNDSYSTEM_WASAPI:
            return self.entrada.szDeviceID
        nome = self.entrada.szDeviceName         # o WinMM corta o nome em 31 letras
        return next((d.szDeviceID for d in wasapi if nome and d.szDeviceName.startswith(nome[:31])), "")

    @staticmethod
    def _formato(codec):
        if codec.nCodec == T.Codec.OPUS_CODEC:
            return codec.opus.nSampleRate, codec.opus.nChannels
        s = codec.speex if codec.nCodec == T.Codec.SPEEX_CODEC else codec.speex_vbr
        return {0: 8000, 1: 16000}.get(s.nBandmode, 32000), 1

    def ganho_do_microfone(self):
        """Em milésimos. Se o canal controla o ganho, o meu não vale."""
        return 1000 if self.canal_agc and self.canal_agc.bEnableAGC else para_volume(self.cfg["microfone"])

    def predefinicao(self):
        """(número, se é para música) da predefinição escolhida."""
        if self.cfg["predefinicao"]:
            for n, (nome, _, musica) in enumerate(predefinicoes()):
                if nome == self.cfg["predefinicao"]:
                    return n, musica
        return 0, False

    def trata(self):
        """O microfone passa pelo programa mesmo sem voz mudada?"""
        return not self.sem_tratamento and (self.cfg["reducao"] >= reducao.LEVE or self.predefinicao()[0] > 0)

    def por_pc(self, dados):
        m = self.modificador
        if m:
            m.por_pc(dados)

    def aplicar_voz(self, falar, por_voz, voz, canal, pc=None):
        """Decide por onde a voz sai: direto do SDK, ou pelo modificador, com ele no lugar do microfone.

        O SDK não aceita os dois juntos, então um só começa quando o outro acabou. A voz 0 é a
        normal; com o modificador já aberto ela passa por ele sem mudança, e None fecha tudo.
        pc: o volume do som do computador que vai junto com a voz, em milésimos, ou None."""
        self.por_voz = por_voz
        self.voz_pendente = True
        if time.monotonic() < self.espera_sdk:   # ele está encerrando a sessão anterior
            return
        # com o som do computador junto, o ganho do microfone é dado só na voz, antes da mistura
        T._SetSoundInputGainLevel(self._tt, self.ganho_do_microfone() if pc is None else 1000)
        if canal and (voz or self.trata() or pc is not None or voz == 0 and self.canal_da_sessao == canal):
            T._EnableVoiceTransmission(self._tt, False)
            T._EnableVoiceActivation(self._tt, False)
            if self.canal_da_sessao != canal:
                self.fechar_modificador()
                self.canal_da_sessao = canal
                self.sessao_de_voz += 1
            if not self.modificador:
                self.modificador = Modificador(
                    self._tt, T._InsertAudioBlock, T._GetMyChannelID, canal, self.sessao_de_voz, self._mic_windows(),
                    voz or 0, self._formato(self.getChannel(canal).audiocodec), pc)
            self.modificador.tratar(self.predefinicao()[0], reducao.caminho(self.cfg["reducao"]))
            self.modificador.ajustar(voz or 0, falar, por_voz, self.cfg["nivel_voz"], self.ganho_do_microfone(), pc)
            self.voz_pendente = False
            return
        self.fechar_modificador()
        if self.canal_da_sessao:
            if canal or falar:
                self._encerrar_sessao(canal)
            else:                                # sem canal, ou outra janela na frente: fica para depois
                self.voz_pendente = False
            return
        certo = bool(T._EnableVoiceTransmission(self._tt, falar)) or not falar
        if por_voz != self.tem(T.ClientFlags.CLIENT_SNDINPUT_VOICEACTIVATED):
            certo = bool(T._EnableVoiceActivation(self._tt, por_voz)) and certo
        self.voz_pendente = not certo

    def _encerrar_sessao(self, canal):
        """Devolve o microfone ao SDK. A sessão de outro canal não pode soltar o som velho aqui,
        então um bloco de silêncio de uma sessão nova toma o lugar dela primeiro."""
        if canal and canal != self.canal_da_sessao:
            taxa, canais = self._formato(self.getChannel(canal).audiocodec)
            silencio = ctypes.create_string_buffer(taxa // 50 * canais * 2)
            b = T.AudioBlock()
            self.sessao_de_voz += 1
            b.nStreamID, b.nSampleRate, b.nChannels, b.nSamples = self.sessao_de_voz, taxa, canais, taxa // 50
            b.lpRawAudio, b.uStreamTypes = ctypes.addressof(silencio), T.StreamType.STREAMTYPE_VOICE
            T._InsertAudioBlock(self._tt, byref(b))
        T._InsertAudioBlock(self._tt, None)
        self.canal_da_sessao, self.espera_sdk = 0, time.monotonic() + 0.3

    def direitos(self):
        return T._GetMyUserRights(self._tt)

    def admin(self):
        return bool(T._GetMyUserType(self._tt) & T.UserType.USERTYPE_ADMIN)

    def operador(self, canal, uid=None):
        return bool(T._IsChannelOperator(self._tt, self.getMyUserID() if uid is None else uid, canal))

    def pode(self, direito):
        return self.admin() or bool(self.direitos() & direito)

    # ---- dispositivos de som ----------------------------------------------
    def dispositivos(self):
        return [d for d in self.getSoundDevices() if d.nDeviceID != VIRTUAL]

    def _escolher(self, entrada):
        """Escolha salva; senão o padrão de comunicação; senão o padrão do Windows."""
        canais = "nMaxInputChannels" if entrada else "nMaxOutputChannels"
        lista = [d for d in self.dispositivos() if getattr(d, canais) > 0]
        uid, sistema = self.cfg["entrada_uid" if entrada else "saida_uid"], self.cfg["sistema_som"]
        if uid:
            for d in lista:
                if (d.szDeviceID or d.szDeviceName) == uid and (not sistema or d.nSoundSystem == sistema):
                    return d
        if not sistema or sistema == T.SoundSystem.SOUNDSYSTEM_WASAPI:
            for d in lista:
                if d.uSoundDeviceFeatures & T.SoundDeviceFeature.SOUNDDEVICEFEATURE_DEFAULTCOMDEVICE:
                    return d
        ent, sai = T.INT32(-1), T.INT32(-1)
        if sistema:
            T._GetDefaultSoundDevicesEx(sistema, byref(ent), byref(sai))
        else:
            T._GetDefaultSoundDevices(byref(ent), byref(sai))
        alvo = ent.value if entrada else sai.value
        return next((d for d in lista if d.nDeviceID == alvo), None)

    def _duplex_possivel(self):
        if not self.entrada or not self.saida:
            return False
        D = T.SoundDeviceFeature.SOUNDDEVICEFEATURE_DUPLEXMODE
        return bool(self.entrada.uSoundDeviceFeatures & D and self.saida.uSoundDeviceFeatures & D and
                    self.saida.nDefaultSampleRate in list(self.entrada.inputSampleRates))

    def iniciar_som(self):
        """initSoundDevices() do cliente oficial. Devolve uma lista de erros."""
        erros = []
        self.sem_tratamento = False
        self.fechar_modificador()              # quem chama, ou o relógio da janela, liga de novo
        T._CloseSoundInputDevice(self._tt)
        T._CloseSoundOutputDevice(self._tt)
        T._CloseSoundDuplexDevices(self._tt)
        T._RestartSoundSystem()
        self.entrada, self.saida = self._escolher(True), self._escolher(False)
        eco = self.cfg["cancelar_eco"]
        duplex = eco and self._duplex_possivel()
        efeitos = T.SoundDeviceEffects()
        if eco and not duplex and self.entrada and self.saida:
            efeitos.bEnableEchoCancellation = bool(
                self.entrada.uSoundDeviceFeatures & T.SoundDeviceFeature.SOUNDDEVICEFEATURE_AEC)
            duplex = self.saida.nSoundSystem == T.SoundSystem.SOUNDSYSTEM_WASAPI
        T._SetSoundDeviceEffects(self._tt, byref(efeitos))
        if duplex:
            if T._InitSoundDuplexDevices(self._tt, self.entrada.nDeviceID, self.saida.nDeviceID):
                self.aplicar_audio()
                return erros
            erros.append("O cancelamento de eco não funciona com estes dispositivos de som")
            T._SetSoundDeviceEffects(self._tt, byref(T.SoundDeviceEffects()))
        if not self.entrada or not self.initSoundInputDevice(self.entrada.nDeviceID):
            erros.append("Não consegui abrir o microfone")
            self.initSoundInputDevice(VIRTUAL)   # sem microfone ainda dá para ouvir
        if not self.saida or not self.initSoundOutputDevice(self.saida.nDeviceID):
            erros.append("Não consegui abrir a saída de som")
            self.initSoundOutputDevice(VIRTUAL)
        self.aplicar_audio()
        return erros

    def aplicar_audio(self):
        """updateAudioConfig() do cliente oficial, mais volume, ganho e nível de voz."""
        c = self.cfg
        p = T.AudioPreprocessor()
        canal = self.canal_agc if self.canal_agc and self.canal_agc.bEnableAGC else None
        # as outras reduções são do programa; se o microfone não passa por ele, fica a do SDK
        ruido = (c["reducao"] == reducao.SIMPLES or c["reducao"] and self.sem_tratamento) and not self.predefinicao()[1]
        if canal or ruido or c["ganho_automatico"] or c["cancelar_eco"]:
            p.nPreprocessor = T.AudioPreprocessorType.WEBRTC_AUDIOPREPROCESSOR
            w = p.webrtc
            w.preamplifier_fFixedGainFactor = 1.0
            w.echocanceller_bEnable = c["cancelar_eco"] and self._duplex_possivel()
            w.noisesuppression_bEnable, w.noisesuppression_nLevel = bool(ruido), 2
            w.gaincontroller2_bEnable = bool(canal) or c["ganho_automatico"]
            w.gaincontroller2_fixeddigital_fGainDB = (
                49.9 * canal.nGainLevel / 32000.0 if canal else 0.0)
            w.gaincontroller2_adaptivedigital_bEnable = True
            w.gaincontroller2_adaptivedigital_fHeadRoomDB = 5.0
            w.gaincontroller2_adaptivedigital_fMaxGainDB = 50.0
            w.gaincontroller2_adaptivedigital_fInitialGainDB = 15.0
            w.gaincontroller2_adaptivedigital_fMaxGainChangeDBPerSecond = 6.0
            w.gaincontroller2_adaptivedigital_fMaxOutputNoiseLevelDBFS = -50.0
        else:
            p.nPreprocessor = T.AudioPreprocessorType.TEAMTALK_AUDIOPREPROCESSOR
            p.ttpreprocessor.nGainLevel = 1000
        T._SetSoundInputPreprocessEx(self._tt, byref(p))
        T._SetSoundInputGainLevel(self._tt, self.ganho_do_microfone())
        T._SetSoundOutputVolume(self._tt, para_volume(c["volume"]))
        T._SetVoiceActivationLevel(self._tt, c["nivel_voz"])

    def volume_usuario(self, uid, voz=None, midia=None):
        S = T.StreamType
        if voz is not None:
            T._SetUserVolume(self._tt, uid, S.STREAMTYPE_VOICE, para_volume(voz))
        if midia is not None:
            T._SetUserVolume(self._tt, uid, S.STREAMTYPE_MEDIAFILE_AUDIO, para_volume(midia))

    def mudo_usuario(self, uid, tipo, mudo):
        T._SetUserMute(self._tt, uid, tipo, mudo)

    def estereo_usuario(self, uid, esquerda, direita):
        for tipo in (T.StreamType.STREAMTYPE_VOICE, T.StreamType.STREAMTYPE_MEDIAFILE_AUDIO):
            T._SetUserStereo(self._tt, uid, tipo, esquerda, direita)

    # ---- eventos sonoros --------------------------------------------------
    def arquivo_som(self, evento):
        if evento == "abertura":
            return os.path.join(EXTERNOS, "abertura.wav")
        nome = _ARQUIVO_SOM[evento] + ".wav"
        caminho = os.path.join(PASTA_SONS, self.cfg["sons_pacote"], nome)
        if not os.path.isfile(caminho):
            caminho = os.path.join(PASTA_SONS, nome)
        return caminho

    def tocar(self, evento, sempre=False):
        if not sempre and (not self.cfg["sons_ativos"] or not self.filtro(evento) or
                           evento in self.cfg["sons_desligados"]):
            return False
        caminho = self.arquivo_som(evento)
        if not os.path.isfile(caminho):
            return False
        m = T.MediaFilePlayback()
        m.uOffsetMSec, m.bPaused = IGNORAR, False
        m.audioPreprocessor.nPreprocessor = T.AudioPreprocessorType.TEAMTALK_AUDIOPREPROCESSOR
        m.audioPreprocessor.ttpreprocessor.nGainLevel = para_volume(self.cfg["sons_volume"] / 2)
        if self.initLocalPlayback(caminho, m) > 0:
            return True
        try:
            winsound.PlaySound(caminho, winsound.SND_FILENAME | winsound.SND_ASYNC)
            return True
        except RuntimeError:
            return False

    # ---- mídia para o canal -----------------------------------------------
    def _reproducao(self, volume, pausado, posicao):
        m = T.MediaFilePlayback()
        m.uOffsetMSec, m.bPaused = posicao, pausado
        m.audioPreprocessor.nPreprocessor = T.AudioPreprocessorType.TEAMTALK_AUDIOPREPROCESSOR
        m.audioPreprocessor.ttpreprocessor.nGainLevel = ganho_da_sala(volume)
        return m

    def transmitir(self, arquivo, volume, posicao=0):
        return bool(T._StartStreamingMediaFileToChannelEx(
            self._tt, arquivo, byref(self._reproducao(volume, False, posicao)), byref(T.VideoCodec())))

    def atualizar_transmissao(self, volume, pausado, posicao=IGNORAR):
        return bool(T._UpdateStreamingMediaFileToChannel(
            self._tt, byref(self._reproducao(volume, pausado, posicao)), byref(T.VideoCodec())))


class Tocador:
    """Toca um MP3 por vez só para mim, no dispositivo e no volume principal escolhidos no programa."""
    BYTES_POR_SEGUNDO = 6000                     # a voz online vem a 48 mil bits por segundo

    def __init__(self, nucleo):
        self.n, self.numero, self._ate = nucleo, 0, 0.0

    def tocar(self, arquivo, volume):
        self.parar()
        self.numero = max(0, self.n.initLocalPlayback(arquivo, self.n._reproducao(volume, False, IGNORAR)))
        # se o SDK não avisar o fim, a fila de quem chama não fica presa
        self._ate = time.monotonic() + os.path.getsize(arquivo) / self.BYTES_POR_SEGUNDO + 5
        return bool(self.numero)

    def pausar(self, sim, volume):
        if self.numero:
            self.n.updateLocalPlayback(self.numero, self.n._reproducao(volume, sim, IGNORAR))
            self._ate = time.monotonic() + 60

    def parar(self):
        if self.numero:
            self.n.stopLocalPlayback(self.numero)
        self.numero = 0

    def tocando(self):
        return bool(self.numero) and time.monotonic() < self._ate

    def mudou(self, situacao):
        M = T.MediaFileStatus
        if situacao in (M.MFS_FINISHED, M.MFS_ERROR, M.MFS_ABORTED):
            self.numero = 0
