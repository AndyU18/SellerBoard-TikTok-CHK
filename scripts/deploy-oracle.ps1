<#
  Despliega CHK Profit en una VM Ubuntu (Oracle Cloud Always Free u otra) por SSH.
  Guía completa: docs/DESPLIEGUE_ORACLE.md

  Primera vez:   powershell -ExecutionPolicy Bypass -File .\scripts\deploy-oracle.ps1 -HostName 1.2.3.4 -KeyPath C:\ruta\llave.key -Setup
  Actualizar:    powershell -ExecutionPolicy Bypass -File .\scripts\deploy-oracle.ps1 -HostName 1.2.3.4 -KeyPath C:\ruta\llave.key

  Requiere en esta carpeta: backend\.env y .env (plantilla: .env.example). Sus valores NUNCA se muestran:
  solo se copian por scp a la VM (permisos 600).
#>
param(
  [Parameter(Mandatory = $true)][string]$HostName,
  [Parameter(Mandatory = $true)][string]$KeyPath,
  [string]$User = "ubuntu",
  [switch]$Setup
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Fail($msg) { Write-Host "ERROR: $msg" -ForegroundColor Red; exit 1 }
function Run($what, [scriptblock]$cmd) {
  & $cmd
  if ($LASTEXITCODE -ne 0) { Fail "falló: $what (código $LASTEXITCODE)" }
}

if (-not (Test-Path $KeyPath)) { Fail "no encuentro la llave SSH: $KeyPath" }
if (-not (Test-Path "backend\.env")) { Fail "falta backend\.env (plantilla: backend\.env.example)" }
if (-not (Test-Path ".env")) { Fail "falta .env en la raíz (copia .env.example a .env y rellénalo)" }
foreach ($tool in "ssh", "scp", "tar") {
  if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { Fail "no encuentro '$tool' (activa 'Cliente OpenSSH' en Windows > Características opcionales)" }
}

$target = "$User@$HostName"
$sshOpts = @("-i", $KeyPath, "-o", "StrictHostKeyChecking=accept-new")

Write-Host "==> Empaquetando el proyecto (sin .env, datos ni carpetas pesadas)"
$tmp = Join-Path $env:TEMP "chk.tar.gz"
if (Test-Path $tmp) { Remove-Item $tmp -Force }
Run "tar" {
  tar -czf $tmp `
    --exclude=.git --exclude=node_modules --exclude=.venv --exclude=__pycache__ --exclude=.pytest_cache `
    --exclude=dist --exclude=.codegraph --exclude=.env `
    --exclude="Documentación-Datos" --exclude="Presentaciones" --exclude="Images Reference Sellerboard" `
    --exclude="doc-xlsx-y-csv" --exclude="*.pptx" --exclude="*.xlsx" `
    -C $root .
}

Write-Host "==> Subiendo a $target"
Run "ssh mkdir" { ssh @sshOpts $target "mkdir -p ~/incoming" }
Run "scp código" { scp @sshOpts $tmp "${target}:incoming/chk.tar.gz" }
Run "scp backend.env" { scp @sshOpts "backend\.env" "${target}:incoming/backend.env" }
Run "scp root.env" { scp @sshOpts ".env" "${target}:incoming/root.env" }
Run "scp scripts" { scp @sshOpts "scripts\vm\setup-vm.sh" "scripts\vm\deploy-remote.sh" "${target}:incoming/" }
Remove-Item $tmp -Force

# Los scripts pueden llegar con saltos de línea de Windows: se normalizan antes de ejecutarlos.
Run "normalizar" { ssh @sshOpts $target "sed -i 's/\r$//' ~/incoming/setup-vm.sh ~/incoming/deploy-remote.sh" }

if ($Setup) {
  Write-Host "==> Preparando la VM (Docker, firewall, swap) - solo la primera vez"
  Run "setup-vm" { ssh @sshOpts $target "bash ~/incoming/setup-vm.sh" }
}

Write-Host "==> Desplegando (la primera compilación tarda varios minutos)"
Run "deploy-remote" { ssh @sshOpts $target "bash ~/incoming/deploy-remote.sh" }

Write-Host "==> Comprobando la salud de la API"
$code = ssh @sshOpts $target "curl -s -o /dev/null -w '%{http_code}' http://localhost/api/health"
if ($code -eq "200") { Write-Host "OK: la API responde (200). Abre http://$HostName o tu dominio." -ForegroundColor Green }
else { Write-Host "La API respondió '$code'. Revisa: ssh -i `"$KeyPath`" $target 'cd ~/chk && sudo docker compose -f docker-compose.prod.yml logs --tail 80 backend'" -ForegroundColor Yellow }
