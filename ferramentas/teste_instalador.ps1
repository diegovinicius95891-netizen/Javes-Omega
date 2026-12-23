# Instala em modo portátil e confere se o programa abre no Windows de verdade.
$ErrorActionPreference = "Stop"
$pasta = "$env:RUNNER_TEMP\javes"
$exe = (Get-ChildItem *-instalador.exe)[0].FullName
Start-Process $exe -ArgumentList "/S", "/PORTATIL", "/D=$pasta" -Wait
foreach ($f in "Javes_Omega.exe", "programa\Javes_Omega.pyw", "lib\numero.txt", "portatil.txt") { if (-not (Test-Path "$pasta\$f")) { throw "Faltou $f" } }
& "$pasta\lib\python.exe" -X utf8 -c "import wx, wx.html2, yt_dlp, ssl, sys; print(wx.version(), yt_dlp.version.__version__, sys.version)"
if ($LASTEXITCODE) { throw "A lib não funciona" }
Start-Process "$pasta\Javes_Omega.exe"
Start-Sleep 15
# A primeira janela é a pergunta sobre o SDK
$p = Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$pasta*" }
if (-not $p) { Get-Content "$pasta\dados\erros.log" -ErrorAction SilentlyContinue; throw "O programa não ficou aberto" }
Write-Output "Janela: $($p.MainWindowTitle)"
$log = Get-Content "$pasta\dados\erros.log" -Raw -ErrorAction SilentlyContinue
$p | Stop-Process
if ($log) { Write-Output $log; throw "O programa registrou um erro ao abrir" }
Write-Output "OK    o programa abriu"

# Quem tem a 1.4.0 atualiza, a pasta é reorganizada, e uma cópia aberta nunca perde os arquivos.
$velha = "$env:RUNNER_TEMP\velha"
$rodando = { Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -like "*$velha*" } }
function Conferir($nome, $certo) { if (-not $certo) { Get-ChildItem $velha -Recurse -Depth 1 | ForEach-Object { $_.FullName }; Get-Content "$velha\dados\erros.log" -ErrorAction SilentlyContinue; throw "FALHA $nome" }; Write-Output "OK    $nome" }
function Esperar($segundos) { & "$pasta\lib\python.exe" -X utf8 ferramentas\fechar_avisos.py $segundos }
function Parar { & $rodando | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }; Start-Sleep 2 }
Invoke-WebRequest "https://github.com/$env:GITHUB_REPOSITORY/releases/download/v1.4.0/Javes_Omega-1.4.0-instalador.exe" -OutFile velho.exe
Start-Process .\velho.exe -ArgumentList "/S", "/PORTATIL", "/D=$velha" -Wait
New-Item -ItemType Directory "$velha\dados" -Force | Out-Null
'{"lista_ao_iniciar": false, "atualizar_sozinho": false}' | Set-Content "$velha\dados\config.json" -Encoding ascii
$env:JAVES_DADOS = "$velha\dados"
& "$pasta\lib\python.exe" -X utf8 -c "import sys; sys.path.insert(0, r'$pasta\programa'); from javes import sdk; sdk.instalar(lambda por: None)"
Remove-Item Env:JAVES_DADOS
$v = [regex]::Match((Get-Content "$pasta\programa\javes\__init__.py" -Raw), 'VERSAO = "([\d.]+)"').Groups[1].Value
Copy-Item "$pasta\programa" "$velha\versoes\$v" -Recurse
Copy-Item "$pasta\Javes_Omega.exe" "$velha\versoes\$v\Javes_Omega.exe"
"$v 1" | Set-Content "$velha\atual.txt" -Encoding ascii
"1.4.0 1 0" | Set-Content "$velha\experiencia.txt" -Encoding ascii
Start-Process "$velha\Javes_Omega.exe"; Esperar 12
Conferir "a versão nova abriu na organização antiga" ((& $rodando) -and -not (Test-Path "$velha\experiencia.txt"))
Start-Process "$velha\Javes_Omega.exe"; Esperar 12
Conferir "abrir de novo com ela aberta não mexe em nada" (@(& $rodando).Count -eq 2 -and (Test-Path "$velha\versoes\$v\Javes_Omega.pyw") -and -not (Test-Path "$velha\lib"))
Parar
Start-Process "$velha\Javes_Omega.exe"; Esperar 12
$itens = (Get-ChildItem $velha | Sort-Object Name | ForEach-Object { $_.Name }) -join " "
Write-Output $itens
Conferir "pasta reorganizada" ((& $rodando) -and $itens -eq "dados Javes_Omega.exe lib portatil.txt programa")
New-Item -ItemType Directory "$velha\atualizacao" | Out-Null
Copy-Item "$pasta\programa" "$velha\atualizacao\programa" -Recurse
"nova" | Set-Content "$velha\atualizacao\programa\marca.txt"
"9.9.9 0" | Set-Content "$velha\atualizacao\pronta.txt" -Encoding ascii
Start-Process "$velha\Javes_Omega.exe"; Esperar 12
Conferir "com o programa aberto a atualização espera" ((Test-Path "$velha\atualizacao\pronta.txt") -and (Test-Path "$velha\lib\pythonw.exe") -and -not (Test-Path "$velha\programa\marca.txt"))
$p = @(& $rodando); $p | Select-Object -Skip 1 | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Process "$velha\Javes_Omega.exe" -ArgumentList "--depois-de", $p[0].ProcessId
Start-Sleep 3; Parar; Esperar 14
Conferir "reiniciar troca e limpa" ((& $rodando) -and (Test-Path "$velha\programa\marca.txt") -and -not (Test-Path "$velha\atualizacao"))
$instalar = Start-Process $exe -ArgumentList "/S", "/PORTATIL", "/D=$velha" -Wait -PassThru
Conferir "instalar por cima do programa aberto não estraga nada" ((Test-Path "$velha\lib\pythonw.exe") -and (Test-Path "$velha\programa\marca.txt"))
Parar
Start-Process $exe -ArgumentList "/S", "/PORTATIL", "/D=$velha" -Wait
Conferir "com ele fechado instala por cima" ((Test-Path "$velha\lib\pythonw.exe") -and (Test-Path "$velha\programa\Javes_Omega.pyw") -and -not (Test-Path "$velha\programa\marca.txt") -and (Test-Path "$velha\dados\config.json"))
exit 0
