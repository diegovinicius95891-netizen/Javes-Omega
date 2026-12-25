# Javes_Ômega

Cliente para servidores TeamTalk, para Windows de 64 bits, feito para uso com leitor de tela.

Baixe o instalador em [Releases](../../releases/latest). Ele instala o programa ou cria uma cópia portátil. O manual está em [app/LEIA-ME.txt](app/LEIA-ME.txt).

O SDK e os sons do TeamTalk são da BearWare.dk e não estão neste repositório nem no instalador. Na primeira abertura, o programa oferece para baixar a versão de teste do site oficial. Para distribuir um programa que usa o SDK é preciso uma licença: contact@bearware.dk.

## Código

- `app/Javes_Omega.pyw` abre o programa.
- `app/javes/principal.py`: janela, menus e eventos. `dialogos.py`: diálogos e preferências. `nucleo.py`: som e ligação com o SDK.
- `app/javes/live.py`: Javes Live, a leitura dos comentários de lives do YouTube.
- `app/javes/modificador.py` e `ferramentas/modificador`: modificador de voz. As vozes ficam em `vozes.h`.
- `app/javes/forum.py` fala com a API do Clube AGB para aplicativos nativos. O identificador do aplicativo é público e não tem segredo.
- `app/javes/admin.py`: contas de usuário e banidos do servidor.
- `app/javes/captura.py` captura o áudio do computador.
- `app/javes/atualizador.py` e `ferramentas/iniciador.c` cuidam das atualizações. No computador da pessoa, o código fica em `programa` e o Python com as bibliotecas em `lib`.

## Lançar uma versão

1. Mude `VERSAO` em `app/javes/__init__.py` e escreva `app/NOVIDADES.txt`, com o número na primeira linha.
2. Envie para o `main` e espere o "Testar" passar, na aba Actions.
3. Na aba Actions, abra "Lançar versão" e aperte "Run workflow". Ele monta o instalador e publica.

Para trocar o Python ou as bibliotecas, mude `ferramentas/pacotes.txt` e aumente o número em `ferramentas/apoio.json`.

Os programas abertos percebem o lançamento em até três horas, ou na próxima abertura.
