# Baut den Windows-Installer von FloraSpec.
#   powershell -ExecutionPolicy Bypass -File windows\bauen.ps1 -Version 1.0.0
# Braucht: Python 3 (64 Bit, gleiche Version wird eingebettet) und Inno Setup 6 (fehlt es, wird es per winget/choco
# installiert). Ergebnis: build\FloraSpec-Setup-<Version>.exe
param([string]$Version = "0.0.0")
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"            # Invoke-WebRequest ist sonst sehr langsam

$wurzel = Split-Path -Parent $PSScriptRoot
$build = Join-Path $wurzel "build"
$app = Join-Path $build "app"
if (Test-Path $build) { Remove-Item -Recurse -Force $build }
New-Item -ItemType Directory -Force $app | Out-Null

# 1. Eingebettetes Python (dieselbe Version wie das Python, mit dem gebaut wird – passende Pakete)
$pyver = (python -c "import platform; print(platform.python_version())").Trim()
$kurz = (python -c "import sys; print(f'{sys.version_info[0]}{sys.version_info[1]}')").Trim()
$bits = (python -c "import struct; print(struct.calcsize('P') * 8)").Trim()
if ($bits -ne "64") { throw "Bitte mit 64-Bit-Python bauen" }
Write-Host "Python $pyver einbetten"
$zip = Join-Path $build "python-embed.zip"
Invoke-WebRequest "https://www.python.org/ftp/python/$pyver/python-$pyver-embed-amd64.zip" -OutFile $zip
Expand-Archive $zip (Join-Path $app "python")
Remove-Item $zip
# python3XX._pth: Standardbibliothek + Lib\site-packages, „import site“ an
$pth = Join-Path $app "python\python$kurz._pth"
Set-Content -Encoding ascii $pth "python$kurz.zip`r`n.`r`nLib\site-packages`r`nimport site`r`n"

# 2. Pakete: Pillow (Bilder), cryptography (HTTPS-Zertifikate ohne openssl), esptool (Kameras per USB)
python -m pip install --disable-pip-version-check --no-warn-script-location --prefer-binary `
    --target (Join-Path $app "python\Lib\site-packages") pillow cryptography esptool
if ($LASTEXITCODE -ne 0) { throw "pip install fehlgeschlagen" }

# 3. FloraSpec selbst
foreach ($d in "floraspec.py", "planty.py", "muster.svg", "icon.svg", "icon.ico", "README.md", "README.de.md", "LICENSE.md") {
    Copy-Item (Join-Path $wurzel $d) $app
}
foreach ($d in "bausteine", "floraspec_kern", "module", "sprachen", "marke", "pflanzenprofile_eingebaut") { Copy-Item -Recurse (Join-Path $wurzel $d) (Join-Path $app $d) }
New-Item -ItemType Directory -Force (Join-Path $app "firmware") | Out-Null
Copy-Item -Recurse (Join-Path $wurzel "firmware\bin") (Join-Path $app "firmware\bin")
Copy-Item (Join-Path $wurzel "firmware\LICENSE-APACHE-2.0.txt") (Join-Path $app "firmware")

# 4. Kurzer Selbsttest des eingebetteten Pythons
& (Join-Path $app "python\python.exe") -c "import PIL, cryptography, esptool, serial, ssl, ctypes, hashlib; hashlib.scrypt(b'x', salt=b'y', n=16, r=8, p=1); print('Pakete ok, Pillow', PIL.__version__)"
if ($LASTEXITCODE -ne 0) { throw "Eingebettetes Python unvollständig" }
# Sprachen mit allen Modulen prüfen: seit 1.13 kommen sie aus dem Katalog (tests/modulquelle.py, FLORASPEC_MODUL_QUELLE)
$pruefdaten = Join-Path ([IO.Path]::GetTempPath()) "floraspec-sprachpruefung"
Remove-Item -Recurse -Force $pruefdaten -ErrorAction SilentlyContinue
& (Join-Path $app "python\python.exe") (Join-Path $wurzel "tests\modulquelle.py") $pruefdaten
if ($LASTEXITCODE -ne 0) { throw "Module für die Sprachprüfung fehlen (Katalog-Repo auschecken)" }
$env:FLORASPEC_DATEN = $pruefdaten
& (Join-Path $app "python\python.exe") (Join-Path $app "floraspec.py") --sprachen-pruefen
$ergebnis = $LASTEXITCODE
Remove-Item Env:FLORASPEC_DATEN
Remove-Item -Recurse -Force $pruefdaten -ErrorAction SilentlyContinue
if ($ergebnis -ne 0) { throw "Sprachpakete unvollständig" }
Remove-Item -Recurse -Force (Join-Path $app "daten") -ErrorAction SilentlyContinue   # vom Selbsttest
Get-ChildItem $app -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force

# 5. Installer
$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
          "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    Write-Host "Inno Setup fehlt – wird installiert"
    if (Get-Command choco -ErrorAction SilentlyContinue) { choco install innosetup -y --no-progress | Out-Null }
    else { winget install --id JRSoftware.InnoSetup -e --silent --accept-package-agreements --accept-source-agreements }
    $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
              "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
}
$versionNum = ($Version -replace "[^0-9.].*$", "")          # 1.0.0-test → 1.0.0 (Windows will nur Zahlen)
& $iscc "/DVersion=$Version" "/DVersionNum=$versionNum" "/DQuelle=$app" "/O$build" (Join-Path $PSScriptRoot "floraspec.iss")
if ($LASTEXITCODE -ne 0) { throw "Inno Setup fehlgeschlagen" }
Get-ChildItem $build -Filter *.exe | ForEach-Object { Write-Host ("Fertig: {0} ({1:N1} MB)" -f $_.FullName, ($_.Length / 1MB)) }
