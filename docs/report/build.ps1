# Builds docs/report/PeopleOS_Report.pdf from main.tex.
#
#   powershell -File docs/report/build.ps1
#
# Needs MiKTeX (or TeX Live) with XeLaTeX. Fonts: Libertinus (libertinus-fonts) and Latin Modern.
# MiKTeX installs missing packages on first use when AutoInstall is on:
#   initexmf --set-config-value=[MPM]AutoInstall=1
# The script runs XeLaTeX twice so the contents and the references settle, then the language check.

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$miktex = Join-Path $env:LOCALAPPDATA "Programs\MiKTeX\miktex\bin\x64"
if (Test-Path $miktex) { $env:PATH = "$miktex;$env:PATH" }

Push-Location $here
try {
  for ($i = 1; $i -le 2; $i++) {
    xelatex -interaction=nonstopmode -halt-on-error main.tex | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "xelatex failed. See docs/report/main.log." }
  }
  Copy-Item -Force main.pdf PeopleOS_Report.pdf
  $pages = (Select-String -Path main.log -Pattern "Output written on main.pdf \((\d+) page").Matches[0].Groups[1].Value
  Write-Host "PeopleOS_Report.pdf: $pages pages"
  $over = (Select-String -Path main.log -Pattern "Overfull").Count
  Write-Host "Overfull boxes: $over"
  if ([int]$pages -gt 30) { throw "The report has more than 30 pages." }
  node check_language.mjs
} finally {
  Pop-Location
}
