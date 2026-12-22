# Instala em modo portátil e confere se o programa abre no Windows de verdade.
$ErrorActionPreference = "Stop"
$pasta = "$env:RUNNER_TEMP\javes"
$exe = (Get-ChildItem *-instalador.exe)[0].FullName
Start-Process $exe -ArgumentList "/S", "/PORTATIL", "/D=$pasta" -Wait
foreach ($f in "Javes_Omega.exe", "atual.txt", "portatil.txt") { if (-not (Test-Path "$pasta\$f")) { throw "Faltou $f" } }
& "$pasta\apoio\1\python.exe" -X utf8 -c "import wx, wx.html2, yt_dlp, ssl, sys; print(wx.version(), yt_dlp.version.__version__, sys.version)"
if ($LASTEXITCODE) { throw "O conjunto de apoio não funciona" }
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
exit 0
