/* O microfone do programa: lê o som, tira o ruído, aplica a predefinição, muda a voz, junta o som do computador quando ele vai pelo
   microfone, e entrega ao SDK do TeamTalk no lugar do microfone dele.

   Fica fora do Python para o atraso ser pequeno e não depender da janela. Enquanto recebe o som
   daqui, o SDK não usa o microfone dele, então quem decide quando falar é este arquivo: a tecla
   de falar ou o microfone aberto (mv_falar) e a ativação por voz (mv_por_voz).

   Cada canal da sala usa uma sessão só, que nunca é encerrada daqui. O SDK 5.22 trava o programa
   inteiro se outra sessão chega enquanto ele encerra a anterior. Sem fala, basta não entregar
   nada: ele não transmite, e recomeça de onde parou. Ao mudar de canal ele também não encerra a
   sessão, e a velha estragaria o som do canal novo; por isso o canal é conferido a cada bloco.

   A redução de ruído vem de outra DLL, leve ou forte, com a mesma interface. Abrir a forte leva
   uns 200 ms, então uma linha à parte abre e a do som só troca o ponteiro.

   x86_64-w64-mingw32-gcc -O2 -s -shared -static modificador.c -o modificador.dll -lole32 */
#define COBJMACROS
#define INITGUID
#include <windows.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <stdint.h>
#include "vozes.h"
#include "tratamento.h"

#define SAIDA __declspec(dllexport)
#define BLOCO 960                            /* 20 ms */
#define FILA 16384                           /* som do computador à espera, em quadros; potência de 2 */
#define FOLGA 1920                           /* 40 ms de reserva contra engasgos */

typedef struct {                             /* AudioBlock do SDK */
    int32_t sessao, taxa, canais;
    void *som;
    int32_t quantas;
    uint32_t indice, tipos;
} Bloco;
typedef int32_t (__cdecl *Entregar)(void *, const Bloco *);

typedef int32_t (__cdecl *QualCanal)(void *);

typedef struct {
    void *(__cdecl *criar)(void);
    int (__cdecl *passo)(void *, const float *, float *);
    void (__cdecl *soltar)(void *);
    void *estado;
    int atraso;                              /* em blocos, para não cortar o fim da fala */
} Redutor;

/* A DLL fica carregada até o programa fechar: a forte é em Rust, e descarregar não é seguro. */
static Redutor *redutor_abrir(const WCHAR *caminho) {
    HMODULE d = LoadLibraryW(caminho);
    Redutor *r = d ? calloc(1, sizeof *r) : NULL;
    if (!r) return NULL;
    r->criar = (void *)GetProcAddress(d, "red_criar");
    r->passo = (void *)GetProcAddress(d, "red_passo");
    r->soltar = (void *)GetProcAddress(d, "red_soltar");
    if (!r->criar || !r->passo || !r->soltar || !(r->estado = r->criar())) { free(r); return NULL; }
    r->atraso = 3;
    /* o primeiro bloco com som é bem mais demorado; melhor aqui do que no meio da fala */
    float x[480], y[480];
    for (int k = 0; k < 8; k++) {
        for (int i = 0; i < 480; i++) x[i] = .002f * ((i * 7919 + k * 104729) % 200 / 100.0f - 1);
        r->passo(r->estado, x, y);
    }
    return r;
}
static void redutor_fechar(Redutor *r) { if (r) { r->soltar(r->estado); free(r); } }
static int redutor_passo(Redutor *r, const float *entra, float *sai) {
    for (int i = 0; i < BLOCO; i += 480) if (!r->passo(r->estado, entra + i, sai + i)) return 0;
    for (int i = 0; i < BLOCO; i++) if (!(fabsf(sai[i]) < 8)) return 0;          /* pega também o que não é número */
    return 1;
}

typedef struct {
    void *tt;
    Entregar entregar;
    QualCanal qual_canal;
    int canal, sessao;
    WCHAR aparelho[512];
    HANDLE linha, parar, pronto;
    volatile LONG voz, falar, por_voz, nivel, ganho, aberto, erro, pular, medido, recusas;
    volatile LONG com_pc, volume_pc, sem_mic;
    CRITICAL_SECTION trava;                  /* só da fila */
    float fila[FILA][2], porta;
    unsigned entrou, saiu;
    int tocando;
    float forca_pc;                          /* o pico do som do computador, para o limitador */
    int cauda, segura, silencio;                     /* em blocos */
    Mudador m;
    float junta[BLOCO];
    int tem;
    int taxa, canais;                        /* o formato do canal */
    Filtro corta[2][3];
    volatile LONG pred;
    Tratamento t;
    /* a redução: a linha que abre deixa em "nova", e a do som devolve a que saiu em "velha" */
    WCHAR quer[MAX_PATH];                    /* vazio é sem redução */
    CRITICAL_SECTION trava_red;
    HANDLE linha_red, pedido;
    Redutor *red;                            /* só da linha do som */
    Redutor *volatile nova, *volatile velha;
    volatile LONG tem_nova, pedir_red, estado_red;      /* estado: 0 sem, 1 abrindo, 2 em uso, -1 não abriu, -2 lenta, -3 falhou */
    LONGLONG gasto, por_segundo;
    int contados;
    /* na gravação de teste, o som só é guardado */
    float *gravado;
    volatile LONG cabem, gravados;
} Modificador;

static DWORD WINAPI abrir_reducao(void *p) {
    Modificador *o = p;
    HANDLE espera[2] = {o->parar, o->pedido};
    WCHAR caminho[MAX_PATH];
    while (WaitForMultipleObjects(2, espera, FALSE, INFINITE) != WAIT_OBJECT_0) {
        redutor_fechar(InterlockedExchangePointer((void *volatile *)&o->velha, NULL));
        if (o->tem_nova || !InterlockedExchange(&o->pedir_red, 0)) continue;  /* a do som avisa quando pegar a anterior */
        EnterCriticalSection(&o->trava_red);
        lstrcpynW(caminho, o->quer, MAX_PATH);
        LeaveCriticalSection(&o->trava_red);
        Redutor *r = caminho[0] ? redutor_abrir(caminho) : NULL;
        InterlockedExchange(&o->estado_red, !caminho[0] ? 0 : r ? 2 : -1);
        o->nova = r;
        InterlockedExchange(&o->tem_nova, 1);
    }
    return 0;
}

/* Tira o ruído de um bloco. Se o computador não dá conta, ou se falha, segue sem ela e avisa pelo estado. */
static void reduzir(Modificador *o, const float *entra, float *sai) {
    if (o->tem_nova && !o->velha) {
        o->velha = o->red;
        o->red = o->nova;
        o->nova = NULL;
        o->gasto = o->contados = 0;
        InterlockedExchange(&o->tem_nova, 0);
        SetEvent(o->pedido);
    }
    memcpy(sai, entra, BLOCO * sizeof *sai);
    if (!o->red || PREDEFINICOES[o->pred].musica) return;
    LARGE_INTEGER a, b;
    QueryPerformanceCounter(&a);
    int certo = redutor_passo(o->red, entra, sai);
    QueryPerformanceCounter(&b);
    o->gasto += b.QuadPart - a.QuadPart;
    int lenta = 0;
    if (++o->contados == 100) {              /* 2 segundos de som; mais de 1,2 trabalhando já é demais */
        lenta = o->gasto > o->por_segundo * 6 / 5;
        o->gasto = o->contados = 0;
    }
    if (!certo) memcpy(sai, entra, BLOCO * sizeof *sai);
    if ((!certo || lenta) && !o->velha) {
        InterlockedCompareExchange(&o->estado_red, certo ? -2 : -3, 2);      /* se já pediram outra, não avisa */
        o->velha = o->red;
        o->red = NULL;
        SetEvent(o->pedido);
    }
}

/* O SDK recusa o som que não vem na taxa e nos canais do canal da sala. */
static void converter(Modificador *o, float lados[2][BLOCO], int quantas, int16_t *pcm) {
    for (int c = 0; c < o->canais; c++) {
        float *x = lados[c];
        if (o->taxa < TAXA)
            for (int k = 0; k < 3; k++) for (int i = 0; i < BLOCO; i++) x[i] = filtro_passo(&o->corta[c][k], x[i]);
        for (int i = 0; i < quantas; i++) {
            float p = (float)i * TAXA / o->taxa, f = p - (int)p;
            int a = (int)p;
            float v = f && a + 1 < BLOCO ? x[a] * (1 - f) + x[a + 1] * f : x[a];
            pcm[i * o->canais + c] = (int16_t)(LIMITAR(v, -1, 1) * 32767);
        }
    }
}

/* Aumenta um quadro sem estourar: o pico sobe na hora e desce em uns 200 ms, e o ganho cede só o que passar. */
static void subir(float *forca, const float *q, float v, float *sai) {
    float e = fabsf(q[0] * v), d = fabsf(q[1] * v);
    if (d > e) e = d;
    if (!(e < 1000)) e = 1000;
    *forca = e > *forca ? e : *forca * .9999f;
    float g = *forca > .85f ? .85f / *forca : 1;
    float a = q[0] * v * g, b = q[1] * v * g;
    sai[0] = a; sai[1] = b;
}

/* Soma o som do computador à voz. Ele chega no passo dele, então a fila tem uma pequena folga,
   e o que passar de 120 ms é jogado fora para o atraso não crescer. */
static void juntar_pc(Modificador *o, float lados[2][BLOCO]) {
    float v = o->volume_pc / 1000.0f;
    EnterCriticalSection(&o->trava);
    unsigned tem = o->entrou - o->saiu;
    if (tem > FOLGA * 3) { o->saiu = o->entrou - FOLGA; tem = FOLGA; }
    if (!o->tocando && tem >= FOLGA) o->tocando = 1;
    for (int i = 0; o->tocando && i < BLOCO; i++) {
        if (o->saiu == o->entrou) { o->tocando = 0; break; }
        float q[2];
        subir(&o->forca_pc, o->fila[o->saiu++ & (FILA - 1)], v, q);
        if (o->canais == 2) { lados[0][i] += q[0]; lados[1][i] += q[1]; }
        else lados[0][i] += (q[0] + q[1]) * .5f;
    }
    LeaveCriticalSection(&o->trava);
    for (int c = 0; c < o->canais; c++) for (int i = 0; i < BLOCO; i++) {
        float y = lados[c][i], a = fabsf(y);
        if (a > .85f) lados[c][i] = copysignf(.85f + .14f * tanhf((a - .85f) / .14f), y);
    }
}

static void entregar(Modificador *o, const float *cru) {
    if (o->gravado) {
        int n = min(BLOCO, o->cabem - o->gravados);
        if (n > 0) { memcpy(o->gravado + o->gravados, cru, n * sizeof *cru); InterlockedExchangeAdd(&o->gravados, n); }
        return;
    }
    int voz = o->voz, pc = o->com_pc, pred = o->pred;
    float x[BLOCO];
    reduzir(o, cru, x);
    if (pred != o->t.qual) tratamento_zerar(&o->t, pred);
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
    if (fala) {
        o->cauda = (mudador_cauda(voz) + tratamento_cauda(pred)) / 20;
        o->segura = o->red ? o->red->atraso : 0;
    } else if (o->segura) { o->segura--; o->cauda++; }
    /* com a tecla solta, o microfone não entra: a sala só ouve o resto do eco. Com o som do
       computador junto, a transmissão nunca fecha, então a ativação por voz também passa por aqui,
       e o ganho do microfone é dado aqui para não mexer no som do computador */
    float alvo = fala || o->segura || (o->por_voz && !pc) ? 1 : 0, ganho = pc ? o->ganho / 1000.0f : 1;
    for (int i = 0; i < BLOCO; i++) {
        o->porta += LIMITAR(alvo - o->porta, -1 / 240.0f, 1 / 240.0f);
        entra[i] = x[i] * o->porta * ganho;
    }
    tratamento_passo(&o->t, entra, BLOCO);
    mudador_passo(&o->m, entra, sai, BLOCO);
    if (!fala && o->cauda) o->cauda--;
    if (fala || o->cauda || pc) {
        InterlockedExchange(&o->aberto, 1);
        if (o->pular > 0) { InterlockedDecrement(&o->pular); return; }
        if (o->qual_canal(o->tt) != o->canal) return;
        int16_t pcm[BLOCO * 2];
        int quantas = BLOCO * o->taxa / TAXA;
        float lados[2][BLOCO];
        memcpy(lados[0], sai, sizeof sai);
        memcpy(lados[1], sai, sizeof sai);
        if (pc) juntar_pc(o, lados);
        converter(o, lados, quantas, pcm);
        Bloco b = {o->sessao, o->taxa, o->canais, pcm, quantas, 0, 1};
        /* seguidas; quem olha decide abrir outra sessão */
        InterlockedExchange(&o->recusas, o->entregar(o->tt, &b) ? 0 : o->recusas + 1);
    } else InterlockedExchange(&o->aberto, 0);
}

/* No lugar do microfone: silêncio, quando só o som do computador vai, ou um tom de 200 Hz nos testes. */
static void sem_aparelho(Modificador *o, float forca) {
    DWORD inicio = GetTickCount();
    unsigned n = 0;
    SetEvent(o->pronto);
    while (WaitForSingleObject(o->parar, 5) == WAIT_TIMEOUT)
        for (; n * 20 < GetTickCount() - inicio; n++) {
            for (int i = 0; i < BLOCO; i++) o->junta[i] = forca * sinf(2 * PI * (i % 240) / 240);
            entregar(o, o->junta);
            if (!forca && !o->com_pc) { InterlockedExchange(&o->erro, E_FAIL); return; }
        }
    InterlockedExchange(&o->aberto, 0);
}

static DWORD WINAPI rodar(void *p) {
    Modificador *o = p;
    if (!lstrcmpW(o->aparelho, L"prova")) { sem_aparelho(o, .1f); return 0; }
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
    InterlockedExchange(&o->erro, FAILED(hr) && !o->com_pc ? hr : 0);
    InterlockedExchange(&o->sem_mic, FAILED(hr));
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
    /* o microfone foi tirado, por exemplo; o som do computador segue sem ele */
    if (FAILED(hr) && o->com_pc) { InterlockedExchange(&o->sem_mic, 1); sem_aparelho(o, 0); }
    else if (FAILED(hr)) InterlockedExchange(&o->erro, hr);
    InterlockedExchange(&o->aberto, 0);
    if (captura) { IAudioClient_Stop(cliente); IAudioCaptureClient_Release(captura); }
    if (cliente) IAudioClient_Release(cliente);
    if (mic) IMMDevice_Release(mic);
    if (lista) IMMDeviceEnumerator_Release(lista);
    CloseHandle(evento);
    if (com) CoUninitialize();
    return 0;
}

static void preparar_reducao(Modificador *o) {
    LARGE_INTEGER f;
    QueryPerformanceFrequency(&f);
    o->por_segundo = f.QuadPart;
    InitializeCriticalSection(&o->trava_red);
    o->pedido = CreateEventW(NULL, FALSE, FALSE, NULL);
    if (!o->gravado) o->linha_red = CreateThread(NULL, 0, abrir_reducao, o, 0, NULL);
}

SAIDA int mv_quantas(void) { return QUANTAS; }
SAIDA const char *mv_nome(int n) { return n >= 0 && n < QUANTAS ? VOZES[n].nome : ""; }

/* Começa a ler o microfone. Quem chama confere mv_erro logo depois. */
SAIDA Modificador *mv_abrir(void *tt, Entregar funcao, QualCanal qual_canal, int canal, int sessao,
                              const WCHAR *aparelho, int voz, int taxa, int canais, int com_pc, int volume_pc) {
    Modificador *o = calloc(1, sizeof *o);
    if (!o) return NULL;
    o->taxa = LIMITAR(taxa, 8000, TAXA); o->canais = canais == 2 ? 2 : 1;
    for (int k = 0; k < 6; k++) filtro_fazer(&o->corta[k / 3][k % 3], o->taxa * .43f, 0);
    o->com_pc = com_pc; o->volume_pc = volume_pc;
    InitializeCriticalSection(&o->trava);
    o->qual_canal = qual_canal; o->canal = canal; o->sessao = sessao;
    o->tt = tt; o->entregar = funcao; o->ganho = 1000; o->nivel = 2;
    if (aparelho) lstrcpynW(o->aparelho, aparelho, 512);
    o->voz = LIMITAR(voz, 0, QUANTAS - 1);
    mudador_zerar(&o->m, o->voz);
    o->parar = CreateEventW(NULL, TRUE, FALSE, NULL);
    o->pronto = CreateEventW(NULL, TRUE, FALSE, NULL);
    preparar_reducao(o);
    o->linha = CreateThread(NULL, 0, rodar, o, 0, NULL);
    if (!o->linha) o->erro = E_FAIL; else WaitForSingleObject(o->pronto, 3000);
    return o;
}

/* Só grava o microfone, sem tocar no TeamTalk. */
SAIDA Modificador *mv_gravar(const WCHAR *aparelho, int amostras) {
    Modificador *o = calloc(1, sizeof *o);
    if (!o || !(o->gravado = calloc(amostras, sizeof *o->gravado))) { free(o); return NULL; }
    o->cabem = amostras;
    InitializeCriticalSection(&o->trava);
    if (aparelho) lstrcpynW(o->aparelho, aparelho, 512);
    o->parar = CreateEventW(NULL, TRUE, FALSE, NULL);
    o->pronto = CreateEventW(NULL, TRUE, FALSE, NULL);
    preparar_reducao(o);
    o->linha = CreateThread(NULL, 0, rodar, o, 0, NULL);
    if (!o->linha) o->erro = E_FAIL; else WaitForSingleObject(o->pronto, 3000);
    return o;
}
SAIDA int mv_gravadas(Modificador *o) { return o->gravados; }

/* Passa um som inteiro pela redução e pela predefinição, sem pressa. Devolve 0 se a redução não abriu. */
SAIDA int mv_tratar(const WCHAR *reducao, int pred, const float *entra, float *sai, int n) {
    pred = LIMITAR(pred, 0, PREDEFINIDAS - 1);
    int usa = reducao && reducao[0] && !PREDEFINICOES[pred].musica;
    Redutor *r = usa ? redutor_abrir(reducao) : NULL;
    Tratamento *t = malloc(sizeof *t);
    if (!t) { redutor_fechar(r); return 0; }
    tratamento_zerar(t, pred);
    for (int i = 0; i + BLOCO <= n; i += BLOCO) {
        if (!r || !redutor_passo(r, entra + i, sai + i)) memcpy(sai + i, entra + i, BLOCO * sizeof *sai);
        tratamento_passo(t, sai + i, BLOCO);
    }
    free(t);
    redutor_fechar(r);
    return !usa || r;
}
SAIDA void mv_copiar(Modificador *o, float *sai, int n) { memcpy(sai, o->gravado, LIMITAR(n, 0, o->gravados) * sizeof *sai); }

SAIDA int mv_predefinidas(void) { return PREDEFINIDAS; }
SAIDA const char *mv_pred_nome(int n) { return n >= 0 && n < PREDEFINIDAS ? PREDEFINICOES[n].nome : ""; }
SAIDA const char *mv_pred_conta(int n) { return n >= 0 && n < PREDEFINIDAS ? PREDEFINICOES[n].conta : ""; }
SAIDA int mv_pred_musica(int n) { return n >= 0 && n < PREDEFINIDAS && PREDEFINICOES[n].musica; }
SAIDA void mv_pred(Modificador *o, int n) { InterlockedExchange(&o->pred, LIMITAR(n, 0, PREDEFINIDAS - 1)); }
/* Vazio desliga. Volta logo; o resultado aparece em mv_estado_reducao. */
SAIDA void mv_reducao(Modificador *o, const WCHAR *caminho) {
    EnterCriticalSection(&o->trava_red);
    lstrcpynW(o->quer, caminho, MAX_PATH);
    LeaveCriticalSection(&o->trava_red);
    InterlockedExchange(&o->estado_red, caminho[0] ? 1 : 0);
    InterlockedExchange(&o->pedir_red, 1);
    SetEvent(o->pedido);
}
SAIDA int mv_estado_reducao(Modificador *o) { return o->estado_red; }

SAIDA void mv_voz(Modificador *o, int n) { InterlockedExchange(&o->voz, LIMITAR(n, 0, QUANTAS - 1)); }
SAIDA void mv_falar(Modificador *o, int liga) { InterlockedExchange(&o->falar, liga); }
SAIDA void mv_por_voz(Modificador *o, int liga, int nivel, int ganho) {
    InterlockedExchange(&o->nivel, nivel);
    InterlockedExchange(&o->ganho, ganho);
    InterlockedExchange(&o->por_voz, liga);
}
SAIDA void mv_pc(Modificador *o, int liga, int volume) {
    InterlockedExchange(&o->volume_pc, volume);
    InterlockedExchange(&o->com_pc, liga);
}
/* O mesmo volume com limitador, para quando o som do computador sai pela mídia. */
SAIDA void mv_subir(float *som, int quadros, int volume, float *forca) {
    for (int i = 0; i < quadros; i++) subir(forca, som + 2 * i, volume / 1000.0f, som + 2 * i);
}
/* Quadros em float, dois canais, 48000 por segundo. Pode ser chamada de outra linha de execução. */
SAIDA void mv_por_pc(Modificador *o, const float *som, int quadros) {
    EnterCriticalSection(&o->trava);
    for (int i = 0; i < quadros; i++) {
        float *q = o->fila[o->entrou++ & (FILA - 1)];
        q[0] = som[2 * i]; q[1] = som[2 * i + 1];
        if (o->entrou - o->saiu > FILA) o->saiu++;
    }
    LeaveCriticalSection(&o->trava);
}
SAIDA int mv_sem_microfone(Modificador *o) { return o->sem_mic; }
SAIDA int mv_falando(Modificador *o) { return o->aberto; }
SAIDA int mv_nivel(Modificador *o) { return o->medido; }
SAIDA int mv_recusas(Modificador *o) { return o->recusas; }
SAIDA int mv_erro(Modificador *o) { return o->erro; }
SAIDA void mv_pular(Modificador *o, int blocos) { InterlockedExchange(&o->pular, blocos); }

SAIDA void mv_fechar(Modificador *o) {
    SetEvent(o->parar);
    if (o->linha) { WaitForSingleObject(o->linha, INFINITE); CloseHandle(o->linha); }
    if (o->linha_red) { WaitForSingleObject(o->linha_red, INFINITE); CloseHandle(o->linha_red); }
    redutor_fechar(o->red); redutor_fechar(o->nova); redutor_fechar(o->velha);
    CloseHandle(o->parar);
    CloseHandle(o->pronto);
    CloseHandle(o->pedido);
    DeleteCriticalSection(&o->trava);
    DeleteCriticalSection(&o->trava_red);
    free(o->gravado);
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
