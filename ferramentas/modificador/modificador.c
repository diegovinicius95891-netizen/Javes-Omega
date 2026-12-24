/* Modificador de voz: lê o microfone, muda a voz e entrega ao SDK do TeamTalk no lugar dele.

   Fica fora do Python para o atraso ser pequeno e não depender da janela. Enquanto recebe o som
   daqui, o SDK não usa o microfone dele, então quem decide quando falar é este arquivo: a tecla
   de falar ou o microfone aberto (mv_falar) e a ativação por voz (mv_por_voz).

   Cada canal da sala usa uma sessão só, que nunca é encerrada daqui. O SDK 5.22 trava o programa
   inteiro se outra sessão chega enquanto ele encerra a anterior. Sem fala, basta não entregar
   nada: ele não transmite, e recomeça de onde parou. Ao mudar de canal ele também não encerra a
   sessão, e a velha estragaria o som do canal novo; por isso o canal é conferido a cada bloco.

   x86_64-w64-mingw32-gcc -O2 -s -shared -static modificador.c -o modificador.dll -lole32 */
#define COBJMACROS
#define INITGUID
#include <windows.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <stdint.h>
#include "vozes.h"

#define SAIDA __declspec(dllexport)
#define BLOCO 960                            /* 20 ms */

typedef struct {                             /* AudioBlock do SDK */
    int32_t sessao, taxa, canais;
    void *som;
    int32_t quantas;
    uint32_t indice, tipos;
} Bloco;
typedef int32_t (__cdecl *Entregar)(void *, const Bloco *);

typedef int32_t (__cdecl *QualCanal)(void *);

typedef struct {
    void *tt;
    Entregar entregar;
    QualCanal qual_canal;
    int canal, sessao;
    WCHAR aparelho[512];
    HANDLE linha, parar, pronto;
    volatile LONG voz, falar, por_voz, nivel, ganho, aberto, erro, pular, medido, recusas;
    int cauda, silencio;                     /* em blocos */
    Mudador m;
    float junta[BLOCO];
    int tem;
    int taxa, canais;                        /* o formato do canal */
    Filtro corta[3];
} Modificador;

/* O SDK recusa o som que não vem na taxa e nos canais do canal da sala. */
static void converter(Modificador *o, float *x, int quantas, int16_t *pcm) {
    if (o->taxa < TAXA)
        for (int k = 0; k < 3; k++) for (int i = 0; i < BLOCO; i++) x[i] = filtro_passo(&o->corta[k], x[i]);
    for (int i = 0; i < quantas; i++) {
        float p = (float)i * TAXA / o->taxa, f = p - (int)p;
        int a = (int)p;
        float v = f && a + 1 < BLOCO ? x[a] * (1 - f) + x[a + 1] * f : x[a];
        for (int c = 0; c < o->canais; c++) pcm[i * o->canais + c] = (int16_t)(LIMITAR(v, -1, 1) * 32767);
    }
}

static void entregar(Modificador *o, const float *x) {
    int voz = o->voz;
    if (voz != o->m.qual) mudador_zerar(&o->m, voz);
    /* o mesmo cálculo de nível do SDK, já com o ganho do microfone */
    float soma = 0, entra[BLOCO], sai[BLOCO];
    for (int i = 0; i < BLOCO; i++) soma += fabsf(x[i]);
    LONG medido = (LONG)LIMITAR(soma / BLOCO * 32768 * o->ganho / 1000 / 80, 0, 100);
    InterlockedExchange(&o->medido, medido);
    if (o->por_voz) {
        if (medido >= o->nivel) o->silencio = 1500 / 20;
        else if (o->silencio) o->silencio--;
    } else o->silencio = 0;
    int fala = o->falar || o->silencio;
    if (fala) o->cauda = mudador_cauda(voz) / 20;
    /* com a tecla solta, o microfone não entra: a sala só ouve o resto do eco */
    if (fala || o->por_voz) memcpy(entra, x, sizeof entra); else memset(entra, 0, sizeof entra);
    mudador_passo(&o->m, entra, sai, BLOCO);
    if (!fala && o->cauda) o->cauda--;
    if (fala || o->cauda) {
        InterlockedExchange(&o->aberto, 1);
        if (o->pular > 0) { InterlockedDecrement(&o->pular); return; }
        if (o->qual_canal(o->tt) != o->canal) return;
        int16_t pcm[BLOCO * 2];
        int quantas = BLOCO * o->taxa / TAXA;
        converter(o, sai, quantas, pcm);
        Bloco b = {o->sessao, o->taxa, o->canais, pcm, quantas, 0, 1};
        /* seguidas; quem olha decide abrir outra sessão */
        InterlockedExchange(&o->recusas, o->entregar(o->tt, &b) ? 0 : o->recusas + 1);
    } else InterlockedExchange(&o->aberto, 0);
}

/* Um tom de 200 Hz no lugar do microfone, para testar onde não há placa de som. */
static void provar(Modificador *o) {
    DWORD inicio = GetTickCount();
    unsigned n = 0;
    SetEvent(o->pronto);
    while (WaitForSingleObject(o->parar, 5) == WAIT_TIMEOUT)
        for (; n * 20 < GetTickCount() - inicio; n++) {
            for (int i = 0; i < BLOCO; i++) o->junta[i] = .1f * sinf(2 * PI * (i % 240) / 240);
            entregar(o, o->junta);
        }
    InterlockedExchange(&o->aberto, 0);
}

static DWORD WINAPI rodar(void *p) {
    Modificador *o = p;
    if (!lstrcmpW(o->aparelho, L"prova")) { provar(o); return 0; }
    IMMDeviceEnumerator *lista = NULL;
    IMMDevice *mic = NULL;
    IAudioClient *cliente = NULL;
    IAudioCaptureClient *captura = NULL;
    HANDLE evento = CreateEventW(NULL, FALSE, FALSE, NULL), espera[2] = {o->parar, evento};
    WAVEFORMATEX f = {WAVE_FORMAT_IEEE_FLOAT, 1, TAXA, TAXA * 4, 4, 32, 0};
    HRESULT hr = CoInitializeEx(NULL, COINIT_MULTITHREADED);
    BOOL com = SUCCEEDED(hr);
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_TIME_CRITICAL);
    hr = CoCreateInstance(&CLSID_MMDeviceEnumerator, NULL, CLSCTX_ALL, &IID_IMMDeviceEnumerator, (void **)&lista);
    if (SUCCEEDED(hr)) hr = o->aparelho[0] ? IMMDeviceEnumerator_GetDevice(lista, o->aparelho, &mic)
        : IMMDeviceEnumerator_GetDefaultAudioEndpoint(lista, eCapture, eCommunications, &mic);
    if (SUCCEEDED(hr)) hr = IMMDevice_Activate(mic, &IID_IAudioClient, CLSCTX_ALL, NULL, (void **)&cliente);
    /* EVENTCALLBACK, AUTOCONVERTPCM e SRC_DEFAULT_QUALITY */
    if (SUCCEEDED(hr)) hr = IAudioClient_Initialize(cliente, AUDCLNT_SHAREMODE_SHARED,
        0x00040000 | 0x80000000 | 0x08000000, 1000000, 0, &f, NULL);
    if (SUCCEEDED(hr)) hr = IAudioClient_SetEventHandle(cliente, evento);
    if (SUCCEEDED(hr)) hr = IAudioClient_GetService(cliente, &IID_IAudioCaptureClient, (void **)&captura);
    if (SUCCEEDED(hr)) hr = IAudioClient_Start(cliente);
    InterlockedExchange(&o->erro, FAILED(hr) ? hr : 0);
    SetEvent(o->pronto);
    while (SUCCEEDED(hr) && WaitForMultipleObjects(2, espera, FALSE, 200) != WAIT_OBJECT_0) {
        UINT32 n = 0;
        BYTE *dados;
        DWORD marcas;
        while (SUCCEEDED(hr = IAudioCaptureClient_GetNextPacketSize(captura, &n)) && n) {
            if (FAILED(hr = IAudioCaptureClient_GetBuffer(captura, &dados, &n, &marcas, NULL, NULL))) break;
            for (UINT32 i = 0; i < n; i++) {
                o->junta[o->tem++] = marcas & AUDCLNT_BUFFERFLAGS_SILENT ? 0 : ((float *)dados)[i];
                if (o->tem == BLOCO) { o->tem = 0; entregar(o, o->junta); }
            }
            IAudioCaptureClient_ReleaseBuffer(captura, n);
        }
    }
    if (FAILED(hr)) InterlockedExchange(&o->erro, hr);   /* o microfone foi tirado, por exemplo */
    InterlockedExchange(&o->aberto, 0);
    if (captura) { IAudioClient_Stop(cliente); IAudioCaptureClient_Release(captura); }
    if (cliente) IAudioClient_Release(cliente);
    if (mic) IMMDevice_Release(mic);
    if (lista) IMMDeviceEnumerator_Release(lista);
    CloseHandle(evento);
    if (com) CoUninitialize();
    return 0;
}

SAIDA int mv_quantas(void) { return QUANTAS; }
SAIDA const char *mv_nome(int n) { return n >= 0 && n < QUANTAS ? VOZES[n].nome : ""; }

/* Começa a ler o microfone. Quem chama confere mv_erro logo depois. */
SAIDA Modificador *mv_abrir(void *tt, Entregar funcao, QualCanal qual_canal, int canal, int sessao,
                              const WCHAR *aparelho, int voz, int taxa, int canais) {
    Modificador *o = calloc(1, sizeof *o);
    if (!o) return NULL;
    o->taxa = LIMITAR(taxa, 8000, TAXA); o->canais = canais == 2 ? 2 : 1;
    for (int k = 0; k < 3; k++) filtro_fazer(&o->corta[k], o->taxa * .43f, 0);
    o->qual_canal = qual_canal; o->canal = canal; o->sessao = sessao;
    o->tt = tt; o->entregar = funcao; o->ganho = 1000; o->nivel = 2;
    if (aparelho) lstrcpynW(o->aparelho, aparelho, 512);
    o->voz = LIMITAR(voz, 0, QUANTAS - 1);
    mudador_zerar(&o->m, o->voz);
    o->parar = CreateEventW(NULL, TRUE, FALSE, NULL);
    o->pronto = CreateEventW(NULL, TRUE, FALSE, NULL);
    o->linha = CreateThread(NULL, 0, rodar, o, 0, NULL);
    if (!o->linha) o->erro = E_FAIL; else WaitForSingleObject(o->pronto, 3000);
    return o;
}

SAIDA void mv_voz(Modificador *o, int n) { InterlockedExchange(&o->voz, LIMITAR(n, 0, QUANTAS - 1)); }
SAIDA void mv_falar(Modificador *o, int liga) { InterlockedExchange(&o->falar, liga); }
SAIDA void mv_por_voz(Modificador *o, int liga, int nivel, int ganho) {
    InterlockedExchange(&o->nivel, nivel);
    InterlockedExchange(&o->ganho, ganho);
    InterlockedExchange(&o->por_voz, liga);
}
SAIDA int mv_falando(Modificador *o) { return o->aberto; }
SAIDA int mv_nivel(Modificador *o) { return o->medido; }
SAIDA int mv_recusas(Modificador *o) { return o->recusas; }
SAIDA int mv_erro(Modificador *o) { return o->erro; }
SAIDA void mv_pular(Modificador *o, int blocos) { InterlockedExchange(&o->pular, blocos); }

SAIDA void mv_fechar(Modificador *o) {
    SetEvent(o->parar);
    if (o->linha) { WaitForSingleObject(o->linha, INFINITE); CloseHandle(o->linha); }
    CloseHandle(o->parar);
    CloseHandle(o->pronto);
    free(o);
}

/* Para os testes: passa um som inteiro por uma voz. */
SAIDA void mv_provar(int voz, const float *entra, float *sai, int n) {
    Mudador *m = malloc(sizeof *m);
    if (!m) return;
    mudador_zerar(m, LIMITAR(voz, 0, QUANTAS - 1));
    mudador_passo(m, entra, sai, n);
    free(m);
}
