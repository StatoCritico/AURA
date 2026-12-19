# SPDX-License-Identifier: AGPL-3.0-or-later
# AURA - pubblica le modifiche della sola cartella sito/ (commit + push su v1; Cloudflare Pages ripubblica da solo).
# Uso (PowerShell, dalla radice del repository AURA):
#   powershell -ExecutionPolicy Bypass -File .\sito\_build\pubblica_sito.ps1 -Messaggio "Sito: ..."
param([string]$Messaggio = "Sito: aggiornamento")
$ErrorActionPreference = "Continue"
Set-Location (Join-Path $PSScriptRoot "..\..")
function Ferma($t) { Write-Host "FERMATO: $t" -ForegroundColor Red; exit 1 }
$ramo = (& git.exe rev-parse --abbrev-ref HEAD).Trim()
if ($ramo -ne "v1") { Ferma "il ramo attivo e' '$ramo', non v1" }
& git.exe add sito
if ($LASTEXITCODE -ne 0) { Ferma "git add sito" }
$fuori = & git.exe diff --cached --name-only | Where-Object { $_ -notlike "sito/*" }
if ($fuori) { Ferma "nell'area di commit ci sono file fuori da sito/:`n$($fuori -join "`n")" }
$n = (& git.exe diff --cached --name-only | Measure-Object).Count
if ($n -eq 0) { Write-Host "Nessuna modifica nel sito." -ForegroundColor Yellow; exit 0 }
& git.exe commit -q -m $Messaggio
if ($LASTEXITCODE -ne 0) { Ferma "git commit" }
Write-Host "Commit: $n file del sito"
& git.exe push origin v1
if ($LASTEXITCODE -ne 0) { Ferma "push non riuscito: mandami il messaggio qui sopra" }
Write-Host "FATTO. Cloudflare ripubblica aura.statocritico.it in 1-2 minuti." -ForegroundColor Green
