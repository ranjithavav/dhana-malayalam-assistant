<#
  Creates the HTTPS certificate Dhana needs so browsers allow the microphone.
    .\scripts\make_cert.ps1            create/refresh the certificate (run again if this PC's IP changes)
    .\scripts\make_cert.ps1 -Install   also trust Dhana's certificate authority on THIS PC (Windows asks to confirm)
#>
param([switch]$Install)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$tools = Join-Path $root "tools"
$mkcert = Join-Path $tools "mkcert.exe"
$certs = Join-Path $root "certs"
$env:CAROOT = Join-Path $certs "ca"   # keep the CA inside the project

New-Item -ItemType Directory -Force $tools, $certs, $env:CAROOT | Out-Null
if (-not (Test-Path $mkcert)) {
    Write-Host "Downloading mkcert v1.4.4 ..."
    Invoke-WebRequest "https://github.com/FiloSottile/mkcert/releases/download/v1.4.4/mkcert-v1.4.4-windows-amd64.exe" -OutFile $mkcert
}

$ips = Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" -and $_.PrefixOrigin -ne "WellKnown" } |
    Select-Object -ExpandProperty IPAddress
$names = @("localhost", "127.0.0.1", "::1", $env:COMPUTERNAME, "$($env:COMPUTERNAME).local") + $ips

if ($Install) { & $mkcert -install }
& $mkcert -cert-file (Join-Path $certs "dhana.pem") -key-file (Join-Path $certs "dhana-key.pem") @names

Write-Host ""
Write-Host "Certificate created for: $($names -join ', ')"
Write-Host "CA file for phones / other PCs: $(Join-Path $env:CAROOT 'rootCA.pem')"
if (-not $Install) { Write-Host "To trust it on this PC too, run:  .\scripts\make_cert.ps1 -Install" }
