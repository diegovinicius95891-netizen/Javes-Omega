/* As predefinições de microfone. Som em float, um canal, 48000 por segundo. Usa os filtros de vozes.h.
   A ordem é a de uma mesa: corte do grave, porta, nivelador, equalização, chiado do S, compressor,
   calor, sala e limitador. Os limiares valem para uma voz em -20 dB, que é para onde o nivelador leva. */
enum { SINO = 1, GRAVES, AGUDOS };
typedef struct { int tipo; float hz, db, q; } Banda;
typedef struct {
    const char *nome, *conta;
    float corta;                         /* grave cortado, em Hz */
    Banda b[5];
    float porta;                         /* quantos dB abaixar entre as frases */
    float nivela;                        /* o máximo que o nivelador mexe, em dB */
    float limiar, razao, ataque, solta;  /* compressor: dB, x para 1, milésimos */
    float ganho;                         /* em dB, depois do compressor */
    float esse;                          /* o máximo a tirar do chiado do S, em dB */
    float calor;                         /* saturação leve, 0 a 1 */
    float sala, sala_volta;
    int musica;                          /* a redução de ruído estragaria o som */
} Predefinicao;

static const Predefinicao PREDEFINICOES[] = {
    {"Natural", "Sem mudar nada no som"},
    {"Voz limpa", "Conversa do dia a dia, com menos grave embolado e mais clareza",
        85, {{SINO, 280, -3, 1}, {SINO, 3200, 2.5f, .9f}, {AGUDOS, 9000, 2}},
        .nivela = 9, .limiar = -22, .razao = 2.5f, .ataque = 8, .solta = 120, .ganho = 2, .esse = 5},
    {"Rádio e locução", "Voz cheia e na frente, com volume bem parelho",
        70, {{GRAVES, 130, 3.5f}, {SINO, 350, -3.5f, 1.1f}, {SINO, 3500, 3, .9f}, {AGUDOS, 10000, 2.5f}},
        .nivela = 12, .limiar = -26, .razao = 4, .ataque = 4, .solta = 90, .ganho = 4.5f, .esse = 8, .calor = .35f, .porta = 8},
    {"Podcast", "Voz quente e confortável para conversa longa",
        80, {{GRAVES, 140, 2}, {SINO, 400, -2.5f, 1}, {SINO, 2800, 1.5f, .9f}, {AGUDOS, 9000, 1.5f}},
        .nivela = 12, .limiar = -24, .razao = 3, .ataque = 6, .solta = 120, .ganho = 3, .esse = 6, .calor = .2f, .porta = 6},
    {"Narração e devocional", "Leitura calma, natural e bem clara",
        75, {{GRAVES, 160, 1.5f}, {SINO, 300, -2, 1}, {SINO, 2500, 1.5f, .9f}, {AGUDOS, 8000, 1}},
        .nivela = 10, .limiar = -22, .razao = 2.5f, .ataque = 10, .solta = 180, .ganho = 2, .esse = 6, .porta = 6},
    {"Pregação", "Segura a diferença entre falar baixo e falar forte",
        100, {{SINO, 250, -2, 1}, {SINO, 2200, 3, .8f}, {AGUDOS, 7000, 1.5f}},
        .nivela = 12, .limiar = -26, .razao = 4.5f, .ataque = 3, .solta = 160, .ganho = 4.5f, .esse = 6, .sala = .06f, .sala_volta = .78f},
    {"Gospel, louvor", "Canto com brilho, corpo e reverberação de igreja",
        90, {{GRAVES, 180, 1.5f}, {SINO, 350, -3, 1}, {SINO, 2700, 2.5f, .8f}, {AGUDOS, 10000, 3.5f}},
        .nivela = 6, .limiar = -24, .razao = 3, .ataque = 10, .solta = 180, .ganho = 3, .esse = 6, .calor = .15f, .sala = .2f, .sala_volta = .88f},
    {"Música, canto", "Canto natural, com uma sala leve",
        90, {{SINO, 300, -2.5f, 1}, {SINO, 3000, 2, .8f}, {AGUDOS, 11000, 3}},
        .nivela = 6, .limiar = -22, .razao = 2.5f, .ataque = 12, .solta = 200, .ganho = 2, .esse = 5, .sala = .1f, .sala_volta = .8f},
    {"Música, canto pop", "Canto brilhante e bem na frente",
        110, {{SINO, 300, -3, 1}, {SINO, 4000, 3, .8f}, {AGUDOS, 12000, 4}},
        .nivela = 8, .limiar = -26, .razao = 4, .ataque = 5, .solta = 110, .ganho = 4.5f, .esse = 8, .calor = .2f, .sala = .08f, .sala_volta = .8f},
    {"Música, rap", "Voz seca, forte e com ataque",
        95, {{SINO, 200, 1.5f, .9f}, {SINO, 450, -3, 1.1f}, {SINO, 3500, 3.5f, .9f}, {AGUDOS, 9000, 2}},
        .nivela = 8, .limiar = -28, .razao = 5, .ataque = 2, .solta = 70, .ganho = 6, .esse = 7, .calor = .4f},
    {"Música, teclado e piano", "Som aberto e com dinâmica. Desliga a redução de ruído",
        30, {{SINO, 250, -1.5f, .8f}, {SINO, 3000, 1, .8f}, {AGUDOS, 10000, 1.5f}},
        .limiar = -16, .razao = 1.6f, .ataque = 25, .solta = 250, .ganho = 1, .sala = .05f, .sala_volta = .8f, .musica = 1},
    {"Música, violão", "Menos estouro no grave e cordas mais claras. Desliga a redução de ruído",
        80, {{SINO, 200, -3, 1}, {SINO, 2500, 1.5f, .8f}, {AGUDOS, 8000, 2.5f}},
        .limiar = -20, .razao = 2, .ataque = 20, .solta = 200, .ganho = 2, .sala = .06f, .sala_volta = .8f, .musica = 1},
    {"Música, banda ou caixa de som", "Quase sem mexer, só segura os picos. Desliga a redução de ruído",
        28, {{GRAVES, 100, 1}, {AGUDOS, 10000, 1}},
        .limiar = -12, .razao = 2, .ataque = 15, .solta = 200, .ganho = 0, .musica = 1},
    {"Microfone de notebook", "Dá corpo e tira o som de caixote",
        120, {{GRAVES, 220, 3}, {SINO, 800, -3.5f, 1.3f}, {SINO, 2500, 1.5f, .9f}, {AGUDOS, 7000, 3}},
        .nivela = 14, .limiar = -24, .razao = 3, .ataque = 6, .solta = 130, .ganho = 3, .esse = 6, .porta = 8},
    {"Headset simples", "Mais corpo e menos aspereza",
        100, {{GRAVES, 200, 2.5f}, {SINO, 1000, -2, 1}, {SINO, 3600, -2.5f, 1.5f}, {AGUDOS, 8500, 2}},
        .nivela = 12, .limiar = -24, .razao = 3, .ataque = 6, .solta = 130, .ganho = 3, .esse = 8, .porta = 6},
    {"Clarear voz abafada", "Para microfone ou voz sem brilho",
        110, {{SINO, 250, -5, .9f}, {SINO, 3500, 5, .8f}, {AGUDOS, 8000, 5}},
        .nivela = 10, .limiar = -22, .razao = 2.5f, .ataque = 8, .solta = 120, .ganho = 2.5f, .esse = 9},
    {"Encorpar voz fina", "Mais grave e menos ardido",
        65, {{GRAVES, 220, 5}, {SINO, 3000, -2.5f, .9f}, {AGUDOS, 9000, -1}},
        .nivela = 10, .limiar = -22, .razao = 2.5f, .ataque = 8, .solta = 130, .ganho = 1.5f, .esse = 6, .calor = .25f},
    {"Falar baixo", "Para falar de noite sem levantar a voz",
        90, {{SINO, 250, -2, 1}, {SINO, 3000, 2, .8f}, {AGUDOS, 9000, 1}},
        .nivela = 22, .limiar = -28, .razao = 5, .ataque = 4, .solta = 150, .ganho = 5.5f, .esse = 8, .porta = 10},
    {"Lugar barulhento", "Só o essencial da voz, e abaixa o fundo entre as frases",
        140, {{SINO, 350, -2, 1}, {SINO, 2500, 3, .8f}, {AGUDOS, 9000, -4}},
        .nivela = 9, .limiar = -24, .razao = 3.5f, .ataque = 4, .solta = 110, .ganho = 3.5f, .esse = 6, .porta = 18},
};
#define PREDEFINIDAS ((int)(sizeof PREDEFINICOES / sizeof *PREDEFINICOES))
#define PASSO 16                         /* de quantas em quantas amostras os ganhos são calculados */

static void banda_fazer(Filtro *f, const Banda *b) {
    float A = powf(10, b->db / 40), w = 2 * PI * b->hz / TAXA, c = cosf(w), s = sinf(w), z;
    memset(f, 0, sizeof *f);
    if (b->tipo == SINO) {
        float a = s / (2 * b->q);
        z = 1 + a / A;
        f->b0 = (1 + a * A) / z; f->b1 = f->a1 = -2 * c / z; f->b2 = (1 - a * A) / z; f->a2 = (1 - a / A) / z;
        return;
    }
    float r = 2 * sqrtf(A) * s / 1.41421356f, m = b->tipo == GRAVES ? 1 : -1;      /* prateleiras */
    z = (A + 1) + m * (A - 1) * c + r;
    f->b0 = A * ((A + 1) - m * (A - 1) * c + r) / z;
    f->b1 = m * 2 * A * ((A - 1) - m * (A + 1) * c) / z;
    f->b2 = A * ((A + 1) - m * (A - 1) * c - r) / z;
    f->a1 = m * -2 * ((A - 1) + m * (A + 1) * c) / z;
    f->a2 = ((A + 1) + m * (A - 1) * c - r) / z;
}

typedef struct {
    int qual;
    unsigned n;
    Filtro corta, b[5], agudo, grave_sala;
    float fundo, forca, rapido;          /* potências: o ruído de fundo, a voz e o momento */
    float nivel;                         /* do nivelador, em dB */
    float aperto, esse, porta;           /* o quanto cada um está tirando agora, em dB */
    float e_s, e_tudo, pico;
    float g_nivel, g_aperto, g_esse;     /* os mesmos, já como multiplicador */
    Sala sala;
} Tratamento;

static float db(float x) { return 10 * log10f(x + 1e-12f); }
static float vezes(float d) { return powf(10, d / 20); }
static float rumo(float ms) { return 1 - expf(-PASSO / (ms * .001f * TAXA)); }

static void tratamento_zerar(Tratamento *t, int qual) {
    const Predefinicao *p = &PREDEFINICOES[qual];
    memset(t, 0, sizeof *t);
    t->qual = qual;
    t->fundo = 1e-7f; t->g_nivel = t->g_aperto = t->g_esse = 1;
    if (p->corta) filtro_fazer(&t->corta, p->corta, 1);
    for (int k = 0; k < 5; k++) if (p->b[k].tipo) banda_fazer(&t->b[k], &p->b[k]);
    filtro_fazer(&t->agudo, 5200, 1);
    filtro_fazer(&t->grave_sala, 250, 1);
}

static int tratamento_cauda(int qual) {
    const Predefinicao *p = &PREDEFINICOES[qual];
    return p->sala > .15f ? 1000 : p->sala ? 500 : 0;
}

static void tratamento_passo(Tratamento *t, float *x, int n) {
    const Predefinicao *p = &PREDEFINICOES[t->qual];
    if (!t->qual) return;
    float ataque = rumo(p->ataque), solta = rumo(p->solta), lento = rumo(900), porta_abre = rumo(3), porta_fecha = rumo(140);
    float seco = 1 / (1 + p->calor);
    for (int i = 0; i < n; i++, t->n++) {
        float y = filtro_passo(&t->corta, x[i]);
        t->rapido += (y * y - t->rapido) / (TAXA * .02f);
        if (t->n % PASSO == 0) {
            /* o fundo desce logo e sobe devagar, então ele segue o ruído e não a voz */
            float agora = t->rapido + 1e-10f;
            t->fundo += (agora - t->fundo) * (agora < t->fundo ? rumo(60) : rumo(25000));
            /* 24 dB abaixo da voz já é fundo, mesmo que ele tenha acabado de aparecer */
            int fala = agora > 1e-6f && agora > t->fundo * 6 && agora > t->forca * .004f;
            if (fala) t->forca = t->forca ? t->forca + (agora - t->forca) * rumo(400) : agora;
            else t->forca -= t->forca * rumo(15000);
            if (p->nivela) {
                float quer = t->forca ? LIMITAR(-20 - db(t->forca), -p->nivela, p->nivela) : 0;
                if (fala) t->nivel += (quer - t->nivel) * (quer < t->nivel ? rumo(150) : lento);
            }
            if (p->porta) t->porta += ((fala ? 0 : p->porta) - t->porta) * (fala ? porta_abre : porta_fecha);
            float s = p->esse && t->e_tudo > 1e-7f ? LIMITAR((db(t->e_s) - db(t->e_tudo) + 7) * .9f, 0, p->esse) : 0;
            t->esse += (s - t->esse) * (s > t->esse ? rumo(1.5f) : rumo(40));
            /* joelho suave de 8 dB em volta do limiar */
            float acima = db(t->pico) - p->limiar, tira = 1 - 1 / p->razao;
            float a = acima < -4 ? 0 : acima > 4 ? acima * tira : tira * (acima + 4) * (acima + 4) / 16;
            t->aperto += (a - t->aperto) * (a > t->aperto ? ataque : solta);
            /* os ganhos andam aos poucos, para não estalar */
            t->g_nivel += (vezes(t->nivel - t->porta) - t->g_nivel) * .25f;
            t->g_aperto += (vezes(p->ganho - t->aperto) - t->g_aperto) * .5f;
            t->g_esse += (vezes(-t->esse) - t->g_esse) * .5f;
        }
        y *= t->g_nivel;
        for (int k = 0; k < 5 && p->b[k].tipo; k++) y = filtro_passo(&t->b[k], y);
        if (p->esse) {
            float s = filtro_passo(&t->agudo, y);
            t->e_s += (s * s - t->e_s) / (TAXA * .004f);
            t->e_tudo += (y * y - t->e_tudo) / (TAXA * .02f);
            y += s * (t->g_esse - 1);
        }
        t->pico += (y * y - t->pico) / (TAXA * .006f);
        y *= t->g_aperto;
        if (p->calor) y = seco * (y + p->calor * tanhf(y * 2.5f) / 1.6f) * (1 + p->calor * .1f);
        if (p->sala) y += sala_passo(&t->sala, filtro_passo(&t->grave_sala, y), p->sala_volta) * p->sala * 2;
        float a = fabsf(y);
        x[i] = a < .7f ? y : copysignf(.7f + .28f * tanhf((a - .7f) / .28f), y);
    }
}
