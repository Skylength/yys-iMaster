param([string]$OutputDirectory = 'dist')
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    uv sync --frozen --quiet
    if ($LASTEXITCODE) { throw 'Dependency sync failed' }
    $python = '.\.venv\Scripts\python.exe'
    $ffmpeg = & $python -c 'from imaster.capture import executable; print(executable("ffmpeg"))'
    $ffprobe = & $python -c 'from imaster.capture import executable; print(executable("ffprobe"))'
    if (!$ffmpeg -or !$ffprobe) { throw 'Set IMASTER_FFMPEG_DIR to an FFmpeg bin directory' }
    $model = '.venv\Lib\site-packages\rapidocr_onnxruntime\models\ch_PP-OCRv4_rec_infer.onnx'
    & $python -m PyInstaller --name yys-iMaster --onedir --windowed --noconfirm --log-level WARN `
        --specpath build --paths src --distpath $OutputDirectory --add-data "$(Resolve-Path src\imaster\resources);imaster/resources" `
        --add-data "$(Resolve-Path $model);rapidocr_onnxruntime/models" --collect-binaries onnxruntime `
        --add-data "$ffmpeg;." --add-data "$ffprobe;." scripts/launcher.py
    if ($LASTEXITCODE) { throw 'PyInstaller failed' }
    $dist = Join-Path $OutputDirectory 'yys-iMaster'
    $licenses = New-Item -Path "$dist\notices" -ItemType Directory -Force
    Copy-Item -LiteralPath "src\imaster\resources\NOTICE.md" -Destination $licenses
    $ffRoot = Split-Path -Parent (Split-Path -Parent $ffmpeg)
    foreach ($file in 'LICENSE','README.txt') {
        if (Test-Path -LiteralPath "$ffRoot\$file") {
            Copy-Item -LiteralPath "$ffRoot\$file" -Destination "$licenses\FFmpeg-$file"
        }
    }
    Get-ChildItem -Directory .venv\Lib\site-packages\*.dist-info | ForEach-Object {
        $package = $_.Name
        Get-ChildItem -Path $_.FullName -File -Recurse -Include '*license*','*copying*','*notice*' | ForEach-Object {
            Copy-Item -LiteralPath $_.FullName -Destination "$licenses\$package-$($_.Name)"
        }
    }
    Write-Output (Resolve-Path "$dist\yys-iMaster.exe")
} finally {
    Pop-Location
}
