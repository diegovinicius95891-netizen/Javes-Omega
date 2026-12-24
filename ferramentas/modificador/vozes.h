/* As vozes do modificador. Som em float, um canal, 48000 por segundo.
   Tudo aqui é independente do Windows, para poder ser testado em qualquer lugar. */
#include <math.h>
#include <stdlib.h>
#include <string.h>

#define TAXA 48000
#define PI 3.14159265358979323846f
#define LINHA 8192               /* do mudador de tom: potência de 2 */
#define CRUZA 480                /* emenda de 10 ms */
#define FFT 1024
#define ECO 65536
#define LIMITAR(x, a, b) ((x) < (a) ? (a) : (x) > (b) ? (b) : (x))

typedef struct {
    const char *nome;
    float seco;                          /* quanto da voz original fica */
    float tom[3], forca[3];              /* até três vozes, em semitons, e a força de cada uma */
    float robo;                          /* altura fixa em Hz */
    float sussurro;                      /* 0 a 1 */
    float anel;                          /* modulação em anel, em Hz */
    float vibra_hz, vibra_ms;            /* oscilação do tom */
    float treme_hz, treme;               /* oscilação do volume */
    float corta_baixo, corta_alto;       /* filtros em Hz; 0 não usa */
    float suja;                          /* distorção */
    float eco_ms, eco_volta, eco;        /* repetição */
    float sala, sala_volta;              /* reverberação */
} Voz;

static const Voz VOZES[] = {
    {"Normal", 1},
    {"Esquilo", 0, {9}, {1}},
    {"Robô", 0, {0}, {0}, .robo = 110},
    {"Criança", 0, {5}, {1}},
    {"Fina", 0, {3}, {1}},
    {"Grossa", 0, {-3}, {1}},
    {"Gigante", 0, {-6.5f}, {1}, .sala = .12f, .sala_volta = .7f},
    {"Monstro", 0, {-9, -5}, {1, .5f}, .suja = 2.5f},
    {"Vilão de filme", .35f, {-5, -12}, {1, .5f}, .sala = .2f, .sala_volta = .8f},
    {"Robô grave", 0, {0}, {0}, .robo = 65},
    {"Robô metálico", .3f, {0}, {0}, .anel = 55, .suja = 1.5f, .eco_ms = 9, .eco_volta = .6f, .eco = .7f},
    {"Alienígena", 0, {4}, {1}, .anel = 28, .vibra_hz = 6, .vibra_ms = 1.2f},
    {"Sussurro", 0, {0}, {0}, .sussurro = 1},
    {"Fantasma", .3f, {-2}, {.5f}, .sussurro = .6f, .vibra_hz = 4, .vibra_ms = 1.5f, .sala = .45f, .sala_volta = .88f},
    {"Coral", .8f, {.25f, -.3f, 12}, {.7f, .7f, .2f}, .sala = .2f, .sala_volta = .8f},
    {"Tremida", 1, {0}, {0}, .vibra_hz = 7, .vibra_ms = 1, .treme_hz = 7, .treme = .6f},
    {"Fita estragada", 1, {0}, {0}, .vibra_hz = .9f, .vibra_ms = 9, .corta_baixo = 150, .corta_alto = 5000, .suja = 1.2f},
    {"Debaixo d'água", 1, {0}, {0}, .vibra_hz = 2.2f, .vibra_ms = 2.5f, .treme_hz = 3.1f, .treme = .35f, .corta_alto = 750},
    {"Telefone", 1, {0}, {0}, .corta_baixo = 400, .corta_alto = 3000, .suja = 1.2f},
    {"Rádio antigo", 1, {0}, {0}, .corta_baixo = 600, .corta_alto = 2400, .suja = 5},
    {"Megafone", 1, {0}, {0}, .corta_baixo = 700, .corta_alto = 4000, .suja = 8, .eco_ms = 90, .eco_volta = .15f, .eco = .2f},
    {"Eco", 1, {0}, {0}, .eco_ms = 320, .eco_volta = .4f, .eco = .5f},
    {"Caverna", 1, {0}, {0}, .eco_ms = 170, .eco_volta = .45f, .eco = .35f, .sala = .35f, .sala_volta = .86f},
    {"Catedral", 1, {0}, {0}, .sala = .4f, .sala_volta = .93f},
    {"Estádio", 1, {0}, {0}, .corta_baixo = 250, .corta_alto = 5000, .suja = 1.5f, .eco_ms = 480, .eco_volta = .35f, .eco = .4f, .sala = .2f, .sala_volta = .85f},
};
#define QUANTAS ((int)(sizeof VOZES / sizeof *VOZES))

/* ---------------------------------------------------------------- tom
   Lê uma fita em outra velocidade. Quando a leitura chega perto demais ou longe demais da
   gravação, pula para o ponto mais parecido por perto e emenda aos poucos. */
typedef struct { float fita[LINHA]; unsigned grava; double le, velho; int emenda; float razao; } Tom;

static float ler_fita(const float *f, double p, unsigned mascara) {
    double c = floor(p);
    float x = (float)(p - c);
    unsigned i = (unsigned)(long long)c;
    float a = f[(i - 1) & mascara], b = f[i & mascara], d = f[(i + 1) & mascara], e = f[(i + 2) & mascara];
    return b + .5f * x * (d - a + x * (2 * a - 5 * b + 4 * d - e + x * (3 * (b - d) + e - a)));
}

static void tom_zerar(Tom *t, float semitons) {
    memset(t, 0, sizeof *t);
    t->razao = powf(2, semitons / 12);
    t->grava = LINHA;
    t->le = LINHA - 1400;
}

static void tom_pular(Tom *t, int sentido) {
    unsigned m = LINHA - 1, base = (unsigned)(long long)t->le;
    int depois = (int)(t->grava - base) - 4, melhor = 720;
    float nota = -1e9f;
    if (depois > 480) depois = 480;
    /* menos que isto, a folga gasta durante a emenda não seria reposta */
    int menor = (int)(CRUZA * fabsf(t->razao - 1)) + 10;
    for (int j = menor > 240 ? menor : 240; j <= 1200; j += 2) {
        int s = sentido * j;
        if (sentido > 0 && (int)(t->grava - base) - j < 500) break;
        float xy = 0, yy = 1e-9f;
        for (int k = -480; k < (sentido > 0 ? 480 : depois); k += 4) {
            float a = t->fita[(base + k) & m], b = t->fita[(base + s + k) & m];
            xy += a * b;
            yy += b * b;
        }
        float n = xy / sqrtf(yy);
        if (n > nota) { nota = n; melhor = j; }
    }
    t->velho = t->le;
    t->le += sentido * melhor;
    t->emenda = CRUZA;
}

static float tom_passo(Tom *t, float x) {
    unsigned m = LINHA - 1;
    t->fita[t->grava++ & m] = x;
    double atraso = (double)t->grava - t->le;
    if (!t->emenda) {
        if (t->razao > 1 && atraso < CRUZA * (t->razao - 1) + 16) tom_pular(t, -1);
        else if (t->razao < 1 && atraso > 1900) tom_pular(t, 1);
    }
    float y = ler_fita(t->fita, t->le, m);
    t->le += t->razao;
    if (t->emenda) {
        float g = .5f - .5f * cosf(PI * t->emenda / CRUZA);      /* 1 no começo, 0 no fim */
        y = y * (1 - g) + ler_fita(t->fita, t->velho, m) * g;
        t->velho += t->razao;
        t->emenda--;
    }
    if (t->grava > 1u << 30) {                                   /* não deixa os contadores estourarem */
        unsigned menos = (1u << 30) - LINHA;
        t->grava -= menos; t->le -= menos; t->velho -= menos;
    }
    return y;
}

/* ---------------------------------------------------------------- robô e sussurro */
static void fft(float *re, float *im, int inversa) {
    for (int i = 1, j = 0; i < FFT; i++) {
        int b = FFT >> 1;
        for (; j & b; b >>= 1) j ^= b;
        j ^= b;
        if (i < j) { float t = re[i]; re[i] = re[j]; re[j] = t; t = im[i]; im[i] = im[j]; im[j] = t; }
    }
    for (int n = 2; n <= FFT; n <<= 1) {
        float ang = (inversa ? 2 : -2) * PI / n, pr = cosf(ang), pi = sinf(ang);
        for (int i = 0; i < FFT; i += n) {
            float wr = 1, wi = 0;
            for (int k = 0; k < n / 2; k++) {
                int a = i + k, b = a + n / 2;
                float r = re[b] * wr - im[b] * wi, s = re[b] * wi + im[b] * wr;
                re[b] = re[a] - r; im[b] = im[a] - s; re[a] += r; im[a] += s;
                r = wr * pr - wi * pi; wi = wr * pi + wi * pr; wr = r;
            }
        }
    }
}

typedef struct { float entra[FFT], sai[FFT]; int pos, falta, salto, ao_acaso; unsigned semente; } Espectro;

static void espectro_zerar(Espectro *e, int salto, int ao_acaso) {
    memset(e, 0, sizeof *e);
    e->salto = e->falta = salto; e->ao_acaso = ao_acaso; e->semente = 12345;
}

static float espectro_passo(Espectro *e, float x) {
    e->entra[e->pos] = x;
    float y = e->sai[e->pos];
    e->sai[e->pos] = 0;
    e->pos = (e->pos + 1) & (FFT - 1);
    if (--e->falta) return y;
    e->falta = e->salto;
    float re[FFT], im[FFT] = {0};
    for (int i = 0; i < FFT; i++)
        re[i] = e->entra[(e->pos + i) & (FFT - 1)] * (.5f - .5f * cosf(2 * PI * i / FFT));
    fft(re, im, 0);
    for (int i = 0; i <= FFT / 2; i++) {
        float forca = hypotf(re[i], im[i]), fase = 0;
        if (e->ao_acaso) {
            e->semente = e->semente * 1664525u + 1013904223u;
            fase = (e->semente >> 8) * (2 * PI / 16777216.0f);
        } else if (i & 1) forca = -forca;                        /* o pulso fica no meio da janela */
        re[i] = forca * cosf(fase); im[i] = i && i < FFT / 2 ? forca * sinf(fase) : 0;
        if (i && i < FFT / 2) { re[FFT - i] = re[i]; im[FFT - i] = -im[i]; }
    }
    fft(re, im, 1);
    for (int i = 0; i < FFT; i++)
        e->sai[(e->pos + i) & (FFT - 1)] += re[i] / FFT * (.5f - .5f * cosf(2 * PI * i / FFT)) * e->salto / (FFT * .375f);
    return y;
}

/* ---------------------------------------------------------------- filtros e sala */
typedef struct { float b0, b1, b2, a1, a2, x1, x2, y1, y2; } Filtro;

static void filtro_fazer(Filtro *f, float hz, int alto) {        /* alto: deixa passar o agudo */
    float w = 2 * PI * hz / TAXA, c = cosf(w), a = sinf(w) / 1.41421356f, z = 1 + a;
    memset(f, 0, sizeof *f);
    f->b1 = (alto ? -(1 + c) : 1 - c) / z;
    f->b0 = f->b2 = fabsf(f->b1) / 2;
    f->a1 = -2 * c / z; f->a2 = (1 - a) / z;
}

static float filtro_passo(Filtro *f, float x) {
    float y = f->b0 * x + f->b1 * f->x1 + f->b2 * f->x2 - f->a1 * f->y1 - f->a2 * f->y2 + 1e-20f;
    f->x2 = f->x1; f->x1 = x; f->y2 = f->y1; f->y1 = y;
    return y;
}

static const int PENTES[6] = {1687, 1601, 2053, 2251, 1777, 1949}, PASSA[2] = {556, 225};
typedef struct { float p[6][2400], q[2][600], abafa[6]; int i[6], j[2]; } Sala;

static float sala_passo(Sala *s, float x, float volta) {
    float y = 0;
    for (int k = 0; k < 6; k++) {
        float v = s->p[k][s->i[k]];
        s->abafa[k] = v * .7f + s->abafa[k] * .3f;
        s->p[k][s->i[k]] = x + s->abafa[k] * volta + 1e-20f;
        s->i[k] = (s->i[k] + 1) % PENTES[k];
        y += v;
    }
    y /= 6;
    for (int k = 0; k < 2; k++) {
        float v = s->q[k][s->j[k]];
        s->q[k][s->j[k]] = y + v * .5f;
        s->j[k] = (s->j[k] + 1) % PASSA[k];
        y = v - y * .5f;
    }
    return y;
}

/* ---------------------------------------------------------------- tudo junto */
typedef struct {
    int qual;
    Filtro limpa, baixo[2], alto[2];
    Tom tom[3];
    Espectro robo, sussurro;
    Sala sala;
    float eco[ECO], fita[LINHA];
    unsigned n;
    float nivel_e, nivel_s, ganho, abre;
} Mudador;

static void mudador_zerar(Mudador *m, int qual) {
    const Voz *v = &VOZES[qual];
    memset(m, 0, sizeof *m);
    m->qual = qual; m->ganho = 1;
    filtro_fazer(&m->limpa, 70, 1);
    for (int k = 0; k < 2; k++) {
        if (v->corta_baixo) filtro_fazer(&m->baixo[k], v->corta_baixo, 1);
        if (v->corta_alto) filtro_fazer(&m->alto[k], v->corta_alto, 0);
    }
    for (int k = 0; k < 3; k++) if (v->forca[k]) tom_zerar(&m->tom[k], v->tom[k]);
    if (v->robo) espectro_zerar(&m->robo, (int)(TAXA / v->robo), 0);
    if (v->sussurro) espectro_zerar(&m->sussurro, FFT / 4, 1);
}

/* Quanto tempo o som continua depois que a pessoa solta a tecla, em milésimos. */
static int mudador_cauda(int qual) {
    const Voz *v = &VOZES[qual];
    return v->eco_ms > 100 ? 1200 : v->sala_volta > .9f ? 1300 : v->sala ? 600 : 60;
}

static void mudador_passo(Mudador *m, const float *entra, float *sai, int n) {
    const Voz *v = &VOZES[m->qual];
    if (!m->qual) { memcpy(sai, entra, n * sizeof *sai); return; }
    for (int i = 0; i < n; i++, m->n++) {
        float x = filtro_passo(&m->limpa, entra[i]), y = x * v->seco;
        double t = (double)(m->n % (TAXA * 100)) / TAXA;
        for (int k = 0; k < 3; k++) if (v->forca[k]) y += tom_passo(&m->tom[k], x) * v->forca[k];
        if (v->robo) y += espectro_passo(&m->robo, x);
        if (v->sussurro) y += espectro_passo(&m->sussurro, x) * v->sussurro;
        if (v->anel) y = y * .25f + y * 1.2f * (float)sin(2 * PI * fmod(v->anel * t, 1));
        if (v->vibra_hz) {
            m->fita[m->n & (LINHA - 1)] = y;
            double atraso = 4 + v->vibra_ms * .001 * TAXA * (1 + sin(2 * PI * fmod(v->vibra_hz * t, 1)));
            y = ler_fita(m->fita, (double)m->n + LINHA - atraso, LINHA - 1);
        }
        if (v->treme_hz) y *= 1 - v->treme * (.5f + .5f * (float)sin(2 * PI * fmod(v->treme_hz * t, 1)));
        for (int k = 0; k < 2; k++) {
            if (v->corta_baixo) y = filtro_passo(&m->baixo[k], y);
            if (v->corta_alto) y = filtro_passo(&m->alto[k], y);
        }
        if (v->suja) y = tanhf(y * v->suja * 4) / (v->suja * 2);
        if (v->eco_ms) {
            float e = m->eco[(m->n - (unsigned)(v->eco_ms * TAXA / 1000)) & (ECO - 1)];
            m->eco[m->n & (ECO - 1)] = y + e * v->eco_volta;
            y += e * v->eco;
        }
        if (v->sala) y = y * (1 - v->sala * .5f) + sala_passo(&m->sala, y, v->sala_volta) * v->sala * 2;
        /* todas as vozes saem com a mesma força da voz original */
        m->nivel_e += (x * x - m->nivel_e) / (TAXA * .4f);
        m->nivel_s += (y * y - m->nivel_s) / (TAXA * .4f);
        if (x * x > 1e-6f && m->nivel_e > 1e-6f && m->n > TAXA / 5) {
            float quer = LIMITAR(sqrtf(m->nivel_e / (m->nivel_s + 1e-9f)), .2f, 6);
            m->ganho += (quer - m->ganho) / (TAXA * .15f);
        }
        if (m->abre < 1) m->abre += 1.0f / 960;
        y *= m->ganho * m->abre;
        float a = fabsf(y);
        sai[i] = a < .7f ? y : copysignf(.7f + .28f * tanhf((a - .7f) / .28f), y);
    }
}
