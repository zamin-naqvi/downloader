# Downloads the helper programs the app bundles into .\bin
#   ffmpeg + ffprobe (gyan.dev essentials), aria2c, lux, QuickJS, Tor
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$root = Split-Path $PSScriptRoot -Parent
$bin = Join-Path $root "bin"
$tmp = Join-Path $env:TEMP "downloader-bins"
New-Item -ItemType Directory $bin, $tmp -Force | Out-Null

function Get-Zip($url, $name, $exe) {
    $zip = Join-Path $tmp "$name.zip"
    Write-Host "Downloading $name..."
    Invoke-WebRequest $url -OutFile $zip
    Expand-Archive $zip (Join-Path $tmp $name) -Force
    foreach ($e in $exe) {
        Copy-Item (Get-ChildItem (Join-Path $tmp $name) -Recurse -Filter $e | Select-Object -First 1).FullName $bin -Force
    }
}

if (-not (Test-Path "$bin\ffmpeg.exe")) { Get-Zip "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" "ffmpeg" @("ffmpeg.exe", "ffprobe.exe") }
if (-not (Test-Path "$bin\aria2c.exe")) { Get-Zip "https://github.com/aria2/aria2/releases/download/release-1.37.0/aria2-1.37.0-win-64bit-build1.zip" "aria2" @("aria2c.exe") }
if (-not (Test-Path "$bin\lux.exe")) { Get-Zip "https://github.com/iawia002/lux/releases/download/v0.24.1/lux_0.24.1_Windows_x86_64.zip" "lux" @("lux.exe") }
if (-not (Test-Path "$bin\qjs.exe")) { Invoke-WebRequest "https://github.com/quickjs-ng/quickjs/releases/download/v0.18.0/qjs-windows-x86_64.exe" -OutFile "$bin\qjs.exe" }
if (-not (Test-Path "$bin\tor\tor.exe")) {
    Write-Host "Downloading Tor..."
    Invoke-WebRequest "https://archive.torproject.org/tor-package-archive/torbrowser/16.0.3/tor-expert-bundle-windows-x86_64-16.0.3.tar.gz" -OutFile "$tmp\tor.tar.gz"
    New-Item -ItemType Directory "$tmp\tor", "$bin\tor" -Force | Out-Null
    tar -xzf "$tmp\tor.tar.gz" -C "$tmp\tor"
    Copy-Item "$tmp\tor\tor\tor.exe", "$tmp\tor\tor\pluggable_transports\lyrebird.exe", "$tmp\tor\tor\pluggable_transports\pt_config.json" "$bin\tor" -Force
}
Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
Get-ChildItem $bin | Format-Table Name, @{n = "MB"; e = { [math]::Round($_.Length / 1MB, 1) } }
