/* Javes_Omega.exe: abre a versão indicada em atual.txt ("1.0.0 1": versão e conjunto de apoio).
   Se uma versão recém-baixada não chegou a abrir, volta para a anterior, guardada em experiencia.txt. */
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

static wchar_t base[MAX_PATH];

static void caminho(wchar_t *saida, const wchar_t *nome) { _snwprintf(saida, 1023, L"%ls\\%ls", base, nome); saida[1023] = 0; }

static int ler(const wchar_t *nome, char *versao, int *apoio, int *vezes) {
    wchar_t c[1024]; caminho(c, nome);
    FILE *f = _wfopen(c, L"rb");
    if (!f) return 0;
    *vezes = 0;
    int n = fscanf(f, "%31[0-9.] %d %d", versao, apoio, vezes);
    fclose(f);
    return n >= 2;
}

static int gravar(const wchar_t *nome, const char *versao, int apoio, int vezes) {
    wchar_t c[1024], t[1024]; caminho(c, nome); caminho(t, L"gravando.tmp");
    FILE *f = _wfopen(t, L"wb");
    if (!f) return 0;
    fprintf(f, "%s %d %d\n", versao, apoio, vezes);
    fclose(f);
    return MoveFileExW(t, c, MOVEFILE_REPLACE_EXISTING);
}

int WINAPI wWinMain(HINSTANCE i, HINSTANCE a, PWSTR argumentos, int mostrar) {
    char versao[32], antes[32]; int apoio, vezes, apoio_antes; wchar_t c[1024], python[1024], programa[1024];
    static wchar_t linha[32768];
    GetModuleFileNameW(NULL, base, MAX_PATH);
    wchar_t *barra = wcsrchr(base, L'\\'); if (barra) *barra = 0;
    if (ler(L"experiencia.txt", antes, &apoio_antes, &vezes)) {
        if (vezes >= 1) {
            if (ler(L"atual.txt", versao, &apoio, &vezes)) gravar(L"recusada.txt", versao, apoio, 0);
            gravar(L"atual.txt", antes, apoio_antes, 0);
            caminho(c, L"experiencia.txt"); DeleteFileW(c);
            MessageBoxW(NULL, L"A versão nova não conseguiu abrir. Voltei para a anterior.", L"Javes_Ômega", MB_OK | MB_ICONWARNING);
        } else gravar(L"experiencia.txt", antes, apoio_antes, vezes + 1);
    }
    if (ler(L"atual.txt", versao, &apoio, &vezes)) {
        _snwprintf(python, 1023, L"%ls\\apoio\\%d\\pythonw.exe", base, apoio);
        _snwprintf(programa, 1023, L"%ls\\versoes\\%hs\\Javes_Omega.pyw", base, versao);
        _snwprintf(linha, 32767, L"\"%ls\" -s -X utf8 \"%ls\" %ls", python, programa, argumentos);
        SetEnvironmentVariableW(L"PYTHONHOME", NULL); SetEnvironmentVariableW(L"PYTHONPATH", NULL);
        STARTUPINFOW s = {sizeof s}; PROCESS_INFORMATION p;
        if (GetFileAttributesW(programa) != INVALID_FILE_ATTRIBUTES &&
            CreateProcessW(python, linha, NULL, NULL, FALSE, 0, NULL, NULL, &s, &p)) {
            AllowSetForegroundWindow(p.dwProcessId);
            CloseHandle(p.hThread); CloseHandle(p.hProcess);
            return 0;
        }
    }
    MessageBoxW(NULL, L"Faltam arquivos do programa. Instale de novo.", L"Javes_Ômega", MB_OK | MB_ICONERROR);
    return 1;
}
