/* Javes_Omega.exe: abre o programa e, antes disso, põe no lugar a atualização que já foi baixada.

   programa\      o código
   lib\           Python e bibliotecas
   atualizacao\   só existe durante uma troca:
     pronta.txt        versão nova, inteira, em atualizacao\programa (e em atualizacao\lib, se ela mudou)
     antes\            o que saiu, guardado até a versão nova abrir direito
     experiencia.txt   "versão vezes": a versão nova ainda não confirmou que abriu
     recusada.txt      versão que não abriu e foi desfeita

   Se a versão nova não abrir, a próxima abertura desfaz a troca. Quando ela abre, o próprio
   programa apaga a pasta atualizacao inteira. As versões até a 1.4 usavam versoes\ e apoio\. */
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <tlhelp32.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>

#define TAM 1024
static wchar_t base[MAX_PATH];
static int tentativas = 10;
static const wchar_t *PARTES[] = {L"lib", L"programa"};

static void caminho(wchar_t *saida, const wchar_t *nome) { _snwprintf(saida, TAM - 1, L"%ls\\%ls", base, nome); saida[TAM - 1] = 0; }
static int existe(const wchar_t *nome) { wchar_t c[TAM]; caminho(c, nome); return GetFileAttributesW(c) != INVALID_FILE_ATTRIBUTES; }
static void apagar(const wchar_t *nome) { wchar_t c[TAM]; caminho(c, nome); DeleteFileW(c); }
static void criar(const wchar_t *nome) { wchar_t c[TAM]; caminho(c, nome); CreateDirectoryW(c, NULL); }

static int mover(const wchar_t *de, const wchar_t *para) {
    wchar_t a[TAM], b[TAM]; caminho(a, de); caminho(b, para);
    for (int n = 0; n < tentativas; n++) {       /* antivírus e programa fechando seguram os arquivos por um instante */
        if (MoveFileExW(a, b, 0)) return 1;
        if (GetLastError() == ERROR_FILE_NOT_FOUND || GetLastError() == ERROR_PATH_NOT_FOUND) return 0;
        Sleep(100);
    }
    return 0;
}

static int ler(const wchar_t *nome, char *versao, int *a, int *b) {
    wchar_t c[TAM]; caminho(c, nome);
    FILE *f = _wfopen(c, L"rb");
    if (!f) return 0;
    *a = *b = 0;
    int n = fscanf(f, "%31[0-9.] %d %d", versao, a, b);
    fclose(f);
    return n;
}

static int gravar(const wchar_t *nome, const char *versao, int numero) {
    wchar_t c[TAM], t[TAM]; caminho(c, nome); caminho(t, L"gravando.tmp");
    FILE *f = _wfopen(t, L"wb");
    if (!f) return 0;
    fprintf(f, "%s %d\n", versao, numero);
    fclose(f);
    return MoveFileExW(t, c, MOVEFILE_REPLACE_EXISTING);
}

/* Algum programa desta pasta está aberto? O Windows deixa renomear a pasta de um programa em
   uso, e a cópia aberta perderia os arquivos, então a troca só acontece com tudo fechado. */
static int aberto_agora(void) {
    HANDLE foto = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    PROCESSENTRY32W e; e.dwSize = sizeof e;
    size_t n = wcslen(base); int achou = 0;
    for (int ok = Process32FirstW(foto, &e); ok && !achou; ok = Process32NextW(foto, &e)) {
        wchar_t c[TAM]; DWORD tam = TAM;
        if (e.th32ProcessID == GetCurrentProcessId()) continue;
        HANDLE p = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, e.th32ProcessID);
        if (!p) continue;
        if (QueryFullProcessImageNameW(p, 0, c, &tam) && !_wcsnicmp(c, base, n) && c[n] == L'\\') {
            const wchar_t *resto = c + n + 1;
            achou = !_wcsnicmp(resto, L"lib\\", 4) || !_wcsnicmp(resto, L"apoio\\", 6) ||
                    !_wcsnicmp(resto, L"programa\\", 9) || !_wcsnicmp(resto, L"versoes\\", 8);
        }
        CloseHandle(p);
    }
    CloseHandle(foto);
    return achou;
}

static int em_uso(void) {
    for (int n = 0; n < tentativas; n++) {
        if (!aberto_agora()) return 0;
        Sleep(100);
    }
    return 1;
}

/* Devolve ao lugar o que estava em antes\. Vale também para uma troca interrompida no meio. */
static int desfazer(void) {
    wchar_t antes[TAM], fora[TAM];
    criar(L"atualizacao\\fora");
    for (int i = 0; i < 2; i++) {
        _snwprintf(antes, TAM, L"atualizacao\\antes\\%ls", PARTES[i]);
        _snwprintf(fora, TAM, L"atualizacao\\fora\\%ls", PARTES[i]);
        if (!existe(antes)) continue;
        if (existe(PARTES[i]) && !mover(PARTES[i], fora)) return 0;
        if (!mover(antes, PARTES[i])) return 0;
    }
    return 1;
}

static void trocar(const char *versao) {
    wchar_t nova[TAM], antes[TAM];
    criar(L"atualizacao\\antes");
    if (!gravar(L"atualizacao\\experiencia.txt", versao, 1)) return;
    for (int i = 0; i < 2; i++) {
        _snwprintf(nova, TAM, L"atualizacao\\%ls", PARTES[i]);
        _snwprintf(antes, TAM, L"atualizacao\\antes\\%ls", PARTES[i]);
        if (!existe(nova)) continue;             /* a lib só vem quando mudou */
        if (!mover(PARTES[i], antes) || !mover(nova, PARTES[i])) {
            /* outra cópia está aberta: põe tudo como estava e tenta na próxima vez */
            for (int j = i; j >= 0; j--) {
                _snwprintf(nova, TAM, L"atualizacao\\%ls", PARTES[j]);
                _snwprintf(antes, TAM, L"atualizacao\\antes\\%ls", PARTES[j]);
                if (!existe(antes)) continue;
                if (existe(PARTES[j])) mover(PARTES[j], nova);
                mover(antes, PARTES[j]);
            }
            if (existe(L"programa") && existe(L"lib")) apagar(L"atualizacao\\experiencia.txt");
            return;
        }
    }
    apagar(L"atualizacao\\pronta.txt");
}

static void atualizar(void) {
    char versao[32]; int vezes, nada;
    if (!existe(L"atualizacao") || em_uso()) return;
    if (ler(L"atualizacao\\experiencia.txt", versao, &vezes, &nada) >= 1) {
        int completa = !existe(L"atualizacao\\pronta.txt");
        if (!desfazer()) return;
        if (completa) {
            gravar(L"atualizacao\\recusada.txt", versao, 0);
            MessageBoxW(NULL, L"A versão nova não conseguiu abrir. Voltei para a anterior.", L"Javes_Ômega", MB_OK | MB_ICONWARNING);
        } else apagar(L"atualizacao\\pronta.txt");     /* faltou luz no meio da troca; o programa baixa de novo */
        apagar(L"atualizacao\\experiencia.txt");
    } else if (ler(L"atualizacao\\pronta.txt", versao, &vezes, &nada) >= 1 && existe(L"atualizacao\\programa\\Javes_Omega.pyw"))
        trocar(versao);
}

/* Passa a organização antiga para a nova. Se algo estiver em uso, fica para a próxima vez. */
static void reorganizar(void) {
    char versao[32]; int apoio, nada; wchar_t velha[TAM], velho[TAM];
    if (existe(L"programa") || ler(L"atual.txt", versao, &apoio, &nada) < 2 || existe(L"experiencia.txt")) return;
    _snwprintf(velha, TAM, L"versoes\\%hs", versao); _snwprintf(velho, TAM, L"apoio\\%d", apoio);
    if (!existe(velha) || (!existe(velho) && !existe(L"lib")) || em_uso()) return;
    if (existe(velho)) {
        if (!mover(velho, L"lib")) return;
        gravar(L"lib\\numero.txt", "0", apoio);
    }
    if (!mover(velha, L"programa")) mover(L"lib", velho);
}

int WINAPI wWinMain(HINSTANCE i, HINSTANCE a, PWSTR argumentos, int mostrar) {
    wchar_t python[TAM], programa[TAM], trecho[TAM]; char versao[32]; int apoio, nada;
    static wchar_t linha[32768];
    GetModuleFileNameW(NULL, base, MAX_PATH);
    wchar_t *barra = wcsrchr(base, L'\\'); if (barra) *barra = 0;
    if (!wcsncmp(argumentos, L"--depois-de ", 12)) {     /* o programa pediu para reiniciar: espera ele sair */
        wchar_t *resto; HANDLE p = OpenProcess(SYNCHRONIZE, FALSE, wcstoul(argumentos + 12, &resto, 10));
        if (p) { WaitForSingleObject(p, 20000); CloseHandle(p); }
        argumentos = resto; tentativas = 50;
    }
    reorganizar();
    if (existe(L"programa") || existe(L"atualizacao\\antes\\programa")) {
        atualizar();
        wcscpy(python, L"lib"); wcscpy(trecho, L"programa");
    } else if (ler(L"atual.txt", versao, &apoio, &nada) >= 2) {
        _snwprintf(python, TAM, L"%ls\\%d", L"apoio", apoio);
        _snwprintf(trecho, TAM, L"versoes\\%hs", versao);
    } else { wcscpy(python, L"lib"); wcscpy(trecho, L"programa"); }
    wcscat(python, L"\\pythonw.exe"); wcscat(trecho, L"\\Javes_Omega.pyw");
    wchar_t inteiro[TAM]; caminho(inteiro, python); caminho(programa, trecho);
    _snwprintf(linha, 32767, L"\"%ls\" -s -X utf8 \"%ls\" %ls", inteiro, programa, argumentos);
    SetEnvironmentVariableW(L"PYTHONHOME", NULL); SetEnvironmentVariableW(L"PYTHONPATH", NULL);
    STARTUPINFOW s = {sizeof s}; PROCESS_INFORMATION p;
    if (GetFileAttributesW(programa) != INVALID_FILE_ATTRIBUTES &&
        CreateProcessW(inteiro, linha, NULL, NULL, FALSE, 0, NULL, NULL, &s, &p)) {
        AllowSetForegroundWindow(p.dwProcessId);
        CloseHandle(p.hThread); CloseHandle(p.hProcess);
        return 0;
    }
    MessageBoxW(NULL, L"Faltam arquivos do programa. Instale de novo.", L"Javes_Ômega", MB_OK | MB_ICONERROR);
    return 1;
}
