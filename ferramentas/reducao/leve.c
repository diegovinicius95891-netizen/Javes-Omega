/* Redução de ruído leve: a RNNoise 0.2, com o modelo dentro da própria DLL. A mesma interface da forte. */
#include "rnnoise.h"
#define SAIDA __declspec(dllexport)

SAIDA void *red_criar(void) { return rnnoise_create(0); }
/* Blocos de 480 amostras, um canal, 48000 por segundo, de -1 a 1 */
SAIDA int red_passo(void *d, const float *entra, float *sai) {
    float x[480];
    for (int i = 0; i < 480; i++) x[i] = entra[i] * 32768;
    rnnoise_process_frame(d, x, x);
    for (int i = 0; i < 480; i++) sai[i] = x[i] / 32768;
    return 1;
}
SAIDA void red_soltar(void *d) { rnnoise_destroy(d); }
