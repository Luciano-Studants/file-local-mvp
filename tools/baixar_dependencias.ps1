<#
 Baixa os programas externos que o Arquivo Local usa e coloca nas pastas certas (nada disso vai para o Git).
 Uso:  powershell -ExecutionPolicy Bypass -File tools\baixar_dependencias.ps1 [-Somente ffmpeg|tesseract|libreoffice|todos] [-FFmpegUrl <zip>] [-FFmpegSha256 <hash>]
   ffmpeg    : baixa um build LGPL do FFmpeg (BtbN/FFmpeg-Builds, win64-lgpl) para a pasta «ffmpeg\», confere o SHA-256 e a licença.
   libreoffice: baixa o LibreOffice (instalador MSI oficial da Document Foundation, 64 bits), confere o SHA-256 publicado, extrai SEM instalar (msiexec /a) para a pasta «libreoffice\» e registra a origem. ~350 MB de download; NÃO entra em «todos».
   tesseract : instala o Tesseract (winget, UB-Mannheim) se faltar e copia para «tesseract\» (tools\stage_tesseract.ps1). Os dados eng/por já estão em tessdata\.
 Para fixar a versão (recomendado para release): preencha tools\dependencias.json (url e sha256 do FFmpeg). Sem isso, usa o build mais recente e só confere o checksum publicado junto.
 O que for baixado é registrado em ffmpeg\ORIGEM.txt (url, SHA-256, data, versão).
#>
param([ValidateSet('todos','ffmpeg','tesseract','libreoffice')][string]$Somente = 'todos', [string]$FFmpegUrl = '', [string]$FFmpegSha256 = '', [switch]$AceitarSemChecksum)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$pin = Join-Path $PSScriptRoot 'dependencias.json'
$cfg = if (Test-Path $pin) { Get-Content $pin -Raw | ConvertFrom-Json } else { $null }
if (-not $FFmpegUrl -and $cfg -and $cfg.ffmpeg.url) { $FFmpegUrl = $cfg.ffmpeg.url }
if (-not $FFmpegSha256 -and $cfg -and $cfg.ffmpeg.sha256) { $FFmpegSha256 = $cfg.ffmpeg.sha256 }
$loPin = if ($cfg -and $cfg.libreoffice) { $cfg.libreoffice } else { $null }
$loBase = 'https://download.documentfoundation.org/libreoffice/stable/'
$latest = 'https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/'
function Get-Hash256($path) { (Get-FileHash $path -Algorithm SHA256).Hash.ToLower() }

# Para a release (LGPL): guarda o build exato que entrou no pacote e o código-fonte correspondente (commit ou tag lido da linha de versão).
# Vão para «ffmpeg-origem\» (fora do Git); o workflow anexa esses arquivos à release.
function Save-FFmpegOrigin($Zip, $Banner, $Hash) {
    $out = Join-Path $root 'ffmpeg-origem'
    if (Test-Path $out) { Remove-Item $out -Recurse -Force }
    New-Item -ItemType Directory $out | Out-Null
    Copy-Item $Zip (Join-Path $out ('ffmpeg-build-' + $Hash.Substring(0, 12) + '.zip'))
    $first = ($Banner -split "`n")[0]
    $ref = $null
    if ($first -match '-g([0-9a-f]{7,40})') { $ref = $Matches[1] }
    elseif ($first -match 'ffmpeg version n?(\d+\.\d+(\.\d+)?)') { $ref = 'refs/tags/n' + $Matches[1] }
    if (-not $ref) { Write-Host "AVISO: não consegui ler o commit/versão do FFmpeg em «$first»; o código-fonte NÃO foi baixado."; return }
    $url = "https://github.com/FFmpeg/FFmpeg/archive/$ref.tar.gz"
    $name = 'ffmpeg-fonte-' + ($ref -replace '[^0-9A-Za-z._-]', '_') + '.tar.gz'
    Write-Host "Baixando o código-fonte do FFmpeg: $url"
    Invoke-WebRequest -Uri $url -OutFile (Join-Path $out $name) -UseBasicParsing
    @("build: $first", "zip original: $Hash", "fonte: $url", ($Banner -split "`n" | Where-Object { $_ -match '^configuration:' } | Select-Object -First 1)) | Set-Content (Join-Path $out 'ffmpeg-LEIA-ME.txt') -Encoding UTF8
    Write-Host "Origem do FFmpeg guardada em $out"
}

function Install-FFmpeg {
    $dest = Join-Path $root 'ffmpeg'
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ('arquivo-local-ffmpeg-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory $tmp | Out-Null
    try {
        $pinned = [bool]$FFmpegSha256
        $url = if ($FFmpegUrl) { $FFmpegUrl } else { $latest + 'ffmpeg-master-latest-win64-lgpl-shared.zip' }
        if ($url -notmatch '^https://github\.com/') { throw 'Só aceito URL https://github.com/ para o FFmpeg.' }
        $zip = Join-Path $tmp 'ffmpeg.zip'
        Write-Host "Baixando $url ..."
        Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
        $hash = Get-Hash256 $zip
        if ($pinned) {
            if ($hash -ne $FFmpegSha256.ToLower()) { throw "SHA-256 diferente do fixado (esperado $FFmpegSha256, obtido $hash). Nada foi instalado." }
            Write-Host 'SHA-256 confere com o valor fixado.'
        } else {
            $sumFile = Join-Path $tmp 'checksums.sha256'
            $line = $null
            try {
                Invoke-WebRequest -Uri ($url.Substring(0, $url.LastIndexOf('/') + 1) + 'checksums.sha256') -OutFile $sumFile -UseBasicParsing
                $name = Split-Path $url -Leaf
                $line = Get-Content $sumFile | Where-Object { $_ -like "*$name*" } | Select-Object -First 1
            } catch { Write-Host "Não consegui ler o checksum publicado: $($_.Exception.Message)" }
            if (-not $line) {
                if (-not $AceitarSemChecksum) { throw "Sem checksum publicado para conferir. SHA-256 do arquivo baixado: $hash`nSe confiar na origem, rode de novo com -AceitarSemChecksum (ou fixe o valor em tools\dependencias.json)." }
                Write-Host "AVISO: sem checksum publicado; seguindo por sua conta. SHA-256 $hash"
            } elseif ($hash -ne ($line.Trim() -split '\s+')[0].ToLower()) { throw 'SHA-256 não confere com o publicado. Nada foi instalado.' }
            Write-Host "AVISO: versão não fixada; SHA-256 $hash. Para release, copie-o para tools\dependencias.json."
        }
        $ext = Join-Path $tmp 'x'
        Expand-Archive $zip $ext
        $bin = Get-ChildItem $ext -Recurse -Filter ffmpeg.exe | Select-Object -First 1
        if (-not $bin) { throw 'ffmpeg.exe não está no zip.' }
        $src = Split-Path -Parent (Split-Path -Parent $bin.FullName)
        $banner = & $bin.FullName -hide_banner -version | Out-String
        if ($banner -match '--enable-(gpl|nonfree)') { throw 'Este FFmpeg é GPL/nonfree; o app só aceita build LGPL. Nada foi instalado.' }
        if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
        New-Item -ItemType Directory $dest | Out-Null
        Copy-Item (Join-Path $src 'bin\*') $dest -Exclude 'ffplay.exe'   # o app não usa o player (136 MB)
        Get-ChildItem $src -File | Where-Object { $_.Name -match 'LICENSE|COPYING|README' } | Copy-Item -Destination $dest
        @("url: $url", "sha256: $hash", "data: $(Get-Date -Format s)", ($banner -split "`n")[0].Trim()) | Set-Content (Join-Path $dest 'ORIGEM.txt') -Encoding UTF8
        Write-Host "FFmpeg instalado em $dest"
        Save-FFmpegOrigin -Zip $zip -Banner $banner -Hash $hash
    } finally { Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue }
}

# Poda o que o app não usa (ele só converte por linha de comando, sem janela): dicionários e traduções de outros idiomas,
# temas de ícones extras, ajuda e galeria. Mantém en-US e pt-BR. O MSI extraído (cópia) também sai. O smoke do pacote confere que ainda converte.
function Remove-LibreOfficeExtras($dest) {
    $keep = @('en-US', 'pt-BR', 'pt')
    $before = (Get-ChildItem $dest -Recurse -File | Measure-Object Length -Sum).Sum
    Get-ChildItem $dest -Filter *.msi -File | Remove-Item -Force
    foreach ($sub in 'help', 'share\gallery') { $d = Join-Path $dest $sub; if (Test-Path $d) { Remove-Item $d -Recurse -Force } }
    Get-ChildItem (Join-Path $dest 'share\extensions') -Directory -Filter 'dict-*' -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
    $localeName = '^[a-z]{2,3}(-[A-Za-z0-9]+)?$'
    Get-ChildItem (Join-Path $dest 'program\resource') -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -match $localeName -and $keep -notcontains $_.Name } | Remove-Item -Recurse -Force
    Get-ChildItem (Join-Path $dest 'share\registry\res') -File -Filter '*.xcd' -ErrorAction SilentlyContinue | Where-Object { $_.BaseName -match '_([a-z]{2,3}(-[A-Za-z0-9]+)?)$' -and $keep -notcontains $Matches[1] } | Remove-Item -Force
    $themes = Get-ChildItem (Join-Path $dest 'share\config') -File -Filter 'images_*.zip' -ErrorAction SilentlyContinue
    if ($themes | Where-Object { $_.Name -like 'images_colibre*' }) { $themes | Where-Object { $_.Name -notlike 'images_colibre*' } | Remove-Item -Force }
    $after = (Get-ChildItem $dest -Recurse -File | Measure-Object Length -Sum).Sum
    Write-Host ('Poda do LibreOffice: {0:N0} MB -> {1:N0} MB' -f ($before / 1MB), ($after / 1MB))
}

function Install-LibreOffice {
    $dest = Join-Path $root 'libreoffice'
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ('arquivo-local-lo-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory $tmp | Out-Null
    $ProgressPreference = 'SilentlyContinue'
    try {
        $version = if ($loPin -and $loPin.version) { $loPin.version } else { '' }
        if (-not $version) {
            $listing = (Invoke-WebRequest -Uri $loBase -UseBasicParsing).Content
            $found = [regex]::Matches($listing, 'href="(\d+\.\d+\.\d+)/"') | ForEach-Object { [version]$_.Groups[1].Value } | Sort-Object -Descending | Select-Object -First 1
            if (-not $found) { throw 'Não consegui descobrir a versão estável do LibreOffice. Fixe a versão em tools\dependencias.json.' }
            $version = $found.ToString()
        }
        $name = "LibreOffice_${version}_Win_x86-64.msi"
        $url = "$loBase$version/win/x86_64/$name"
        $msi = Join-Path $tmp $name
        Write-Host "Baixando $url ..."
        try { Invoke-WebRequest -Uri $url -OutFile $msi -UseBasicParsing }
        catch {      # versões antigas saem de «stable» e vão para o arquivo da Document Foundation
            $url = "https://downloadarchive.documentfoundation.org/libreoffice/old/$version/win/x86_64/$name"
            Write-Host "Não achei em «stable»; tentando $url ..."
            Invoke-WebRequest -Uri $url -OutFile $msi -UseBasicParsing
        }
        $hash = Get-Hash256 $msi
        if ($loPin -and $loPin.sha256) {
            if ($hash -ne $loPin.sha256.ToLower()) { throw "SHA-256 diferente do fixado (esperado $($loPin.sha256), obtido $hash). Nada foi instalado." }
            Write-Host 'SHA-256 confere com o valor fixado.'
        } else {
            $line = $null
            try { $line = (Invoke-WebRequest -Uri ($url + '.sha256') -UseBasicParsing).Content.ToString().Trim() } catch { Write-Host "Não consegui ler o checksum publicado: $($_.Exception.Message)" }
            if (-not $line) {
                if (-not $AceitarSemChecksum) { throw "Sem checksum publicado para conferir. SHA-256 do arquivo baixado: $hash`nSe confiar na origem, rode de novo com -AceitarSemChecksum (ou fixe o valor em tools\dependencias.json)." }
                Write-Host "AVISO: sem checksum publicado; seguindo por sua conta. SHA-256 $hash"
            } elseif ($hash -ne ($line -split '\s+')[0].ToLower()) { throw 'SHA-256 não confere com o publicado. Nada foi instalado.' }
            Write-Host "AVISO: versão não fixada ($version); SHA-256 $hash. Para release, copie-os para tools\dependencias.json."
        }
        # Extração administrativa: só desempacota os arquivos, sem instalar, sem administrador e sem mexer no registro.
        $ext = Join-Path $tmp 'x'
        $proc = Start-Process msiexec.exe -ArgumentList @('/a', "`"$msi`"", '/qn', "TARGETDIR=`"$ext`"") -Wait -PassThru
        if ($proc.ExitCode -ne 0) { throw "msiexec /a terminou com código $($proc.ExitCode)." }
        $exe = Get-ChildItem $ext -Recurse -Filter soffice.exe | Select-Object -First 1
        if (-not $exe) { throw 'soffice.exe não está no MSI extraído.' }
        $src = Split-Path -Parent (Split-Path -Parent $exe.FullName)
        if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
        Move-Item $src $dest
        Remove-LibreOfficeExtras $dest
        @("url: $url", "sha256: $hash", "versao: $version", "data: $(Get-Date -Format s)", 'licença: MPL-2.0 (código-fonte em https://www.libreoffice.org/download/download-libreoffice/)') | Set-Content (Join-Path $dest 'ORIGEM.txt') -Encoding UTF8
        $mb = [math]::Round(((Get-ChildItem $dest -Recurse -File | Measure-Object Length -Sum).Sum) / 1MB)
        Write-Host "LibreOffice $version extraído em $dest ($mb MB)"
        Write-Host '-- LibreOffice: pastas por tamanho --'
        foreach ($nivel in @($dest, (Join-Path $dest 'program'), (Join-Path $dest 'share'))) {
            if (-not (Test-Path $nivel)) { continue }
            Write-Host "[$($nivel.Substring($dest.Length))]"
            Get-ChildItem $nivel -Directory | ForEach-Object { [pscustomobject]@{ B = (Get-ChildItem $_.FullName -Recurse -File | Measure-Object Length -Sum).Sum; N = $_.Name } } | Sort-Object B -Descending | Select-Object -First 25 | ForEach-Object { '{0,8:N1} MB  {1}' -f ($_.B / 1MB), $_.N }
        }
        Write-Host '-- LibreOffice: 30 maiores arquivos --'
        Get-ChildItem $dest -Recurse -File | Sort-Object Length -Descending | Select-Object -First 30 | ForEach-Object { '{0,8:N1} MB  {1}' -f ($_.Length / 1MB), $_.FullName.Substring($dest.Length) }
    } finally { Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue }
}

function Install-Tesseract {
    $exe = 'C:\Program Files\Tesseract-OCR\tesseract.exe'
    if (-not (Test-Path $exe)) {
        if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw 'winget não encontrado; instale o Tesseract (UB-Mannheim) à mão e rode de novo.' }
        winget install --id UB-Mannheim.TesseractOCR -e --accept-source-agreements --accept-package-agreements
    }
    & powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'stage_tesseract.ps1')
}

if ($Somente -in 'todos','ffmpeg') { Install-FFmpeg }
if ($Somente -in 'todos','tesseract') { Install-Tesseract }
if ($Somente -eq 'libreoffice') { Install-LibreOffice }
Write-Host 'Pronto. Confira com:  python tools\doctor.py'
