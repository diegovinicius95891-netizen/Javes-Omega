; Instala para o usuário atual, sem pedir senha de administrador, ou cria uma cópia portátil.
Unicode true
!include "MUI2.nsh"
!include "nsDialogs.nsh"
!include "FileFunc.nsh"
!define NOME "Javes_Ômega"
!define CHAVE "Software\Microsoft\Windows\CurrentVersion\Uninstall\Javes_Omega"
Name "${NOME}"
OutFile "${SAIDA}"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 32
InstallDir "$LOCALAPPDATA\Programs\Javes_Omega"
BrandingText "${NOME} ${VERSAO}"
VIProductVersion "${VERSAO}.0"
VIAddVersionKey "ProductName" "${NOME}"
VIAddVersionKey "FileDescription" "Instalador do ${NOME}"
VIAddVersionKey "FileVersion" "${VERSAO}"
VIAddVersionKey "LegalCopyright" "Diego Grando"
Var Portatil
Var BotaoInstalar
Var BotaoPortatil

Page custom PaginaModo SairModo
!define MUI_PAGE_CUSTOMFUNCTION_PRE PrepararPasta
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\Javes_Omega.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Abrir o ${NOME} agora"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "PortugueseBR"

Function .onInit
  StrCpy $Portatil 0
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/PORTATIL" $R1
  IfErrors +2
  StrCpy $Portatil 1
FunctionEnd

Function PaginaModo
  !insertmacro MUI_HEADER_TEXT "Como você quer usar" "Escolha entre instalar e criar uma cópia portátil."
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateGroupBox} 0 0 100% 70u "Como você quer usar o ${NOME}?"
  Pop $0
  ${NSD_CreateRadioButton} 8u 16u 95% 12u "&Instalar neste computador, com atalho na área de trabalho e no menu Iniciar"
  Pop $BotaoInstalar
  ${NSD_AddStyle} $BotaoInstalar ${WS_GROUP}
  ${NSD_CreateRadioButton} 8u 36u 95% 12u "&Portátil: criar uma pasta que funciona sozinha, para levar em um pendrive"
  Pop $BotaoPortatil
  ${If} $Portatil == 1
    ${NSD_Check} $BotaoPortatil
    ${NSD_SetFocus} $BotaoPortatil
  ${Else}
    ${NSD_Check} $BotaoInstalar
    ${NSD_SetFocus} $BotaoInstalar
  ${EndIf}
  nsDialogs::Show
FunctionEnd

Function SairModo
  ${NSD_GetState} $BotaoPortatil $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $Portatil 1
  ${Else}
    StrCpy $Portatil 0
  ${EndIf}
FunctionEnd

Function PrepararPasta
  ${If} $Portatil == 1
    StrCpy $INSTDIR "$DESKTOP\Javes_Omega portatil"
  ${Else}
    StrCpy $INSTDIR "$LOCALAPPDATA\Programs\Javes_Omega"
  ${EndIf}
FunctionEnd

; O executável em uso não abre para escrita. Assim nada é apagado com o programa aberto.
Function ConferirFechado
  Pop $1
  ${If} ${FileExists} "$INSTDIR\$1"
    ClearErrors
    FileOpen $2 "$INSTDIR\$1" a
    ${If} ${Errors}
      MessageBox MB_OK|MB_ICONSTOP "O ${NOME} está aberto. Feche o programa e instale de novo." /SD IDOK
      Abort
    ${EndIf}
    FileClose $2
  ${EndIf}
FunctionEnd

Section
  SetOutPath "$INSTDIR"
  ClearErrors
  FileOpen $0 "$INSTDIR\teste.tmp" w
  ${If} ${Errors}
    MessageBox MB_OK|MB_ICONSTOP "Não consigo gravar nesta pasta. Feche o programa, se ele estiver aberto, ou escolha outra pasta." /SD IDOK
    Abort
  ${EndIf}
  FileClose $0
  Delete "$INSTDIR\teste.tmp"
  ; as pastas do programa são trocadas inteiras; dados, sdk e sons da pessoa ficam
  Push "lib\pythonw.exe"
  Call ConferirFechado
  Push "apoio\1\pythonw.exe"
  Call ConferirFechado
  RMDir /r "$INSTDIR\lib"
  RMDir /r "$INSTDIR\programa"
  RMDir /r "$INSTDIR\apoio"
  RMDir /r "$INSTDIR\versoes"
  RMDir /r "$INSTDIR\atualizacao"
  Delete "$INSTDIR\atual.txt"
  Delete "$INSTDIR\baixando.zip"
  File /r "${ORIGEM}/*"
  Delete "$INSTDIR\experiencia.txt"
  Delete "$INSTDIR\recusada.txt"
  ${If} $Portatil == 1
    FileOpen $0 "$INSTDIR\portatil.txt" w
    FileWrite $0 "Este arquivo faz os dados ficarem na pasta dados, aqui ao lado."
    FileClose $0
  ${Else}
    CreateShortcut "$DESKTOP\${NOME}.lnk" "$INSTDIR\Javes_Omega.exe"
    CreateShortcut "$SMPROGRAMS\${NOME}.lnk" "$INSTDIR\Javes_Omega.exe"
    WriteUninstaller "$INSTDIR\Desinstalar.exe"
    WriteRegStr HKCU "${CHAVE}" "DisplayName" "${NOME}"
    WriteRegStr HKCU "${CHAVE}" "Publisher" "Diego Grando"
    WriteRegStr HKCU "${CHAVE}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${CHAVE}" "DisplayIcon" "$INSTDIR\Javes_Omega.exe"
    WriteRegStr HKCU "${CHAVE}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
    WriteRegDWORD HKCU "${CHAVE}" "NoModify" 1
    WriteRegDWORD HKCU "${CHAVE}" "NoRepair" 1
  ${EndIf}
SectionEnd

Section "Uninstall"
  ; só o que o programa criou; as configurações em %APPDATA% ficam
  RMDir /r "$INSTDIR\programa"
  RMDir /r "$INSTDIR\lib"
  RMDir /r "$INSTDIR\atualizacao"
  RMDir /r "$INSTDIR\versoes"
  RMDir /r "$INSTDIR\apoio"
  Delete "$INSTDIR\Javes_Omega.exe"
  Delete "$INSTDIR\atual.txt"
  Delete "$INSTDIR\experiencia.txt"
  Delete "$INSTDIR\baixando.zip"
  Delete "$INSTDIR\recusada.txt"
  Delete "$INSTDIR\Desinstalar.exe"
  RMDir "$INSTDIR"
  Delete "$DESKTOP\${NOME}.lnk"
  Delete "$SMPROGRAMS\${NOME}.lnk"
  DeleteRegKey HKCU "${CHAVE}"
SectionEnd
