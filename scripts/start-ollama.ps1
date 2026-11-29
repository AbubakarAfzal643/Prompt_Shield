$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..")
$bin = Join-Path $root "ollama\ollama.exe"
$models = Join-Path $root "ollama\models"

if (-not (Test-Path $bin)) {
    Write-Error "Missing $bin. Extract the Windows Ollama build into the ollama folder first."
}

New-Item -ItemType Directory -Force -Path $models | Out-Null
$env:OLLAMA_MODELS = $models
$env:OLLAMA_HOST = "127.0.0.1:11434"

$open = $false
try {
    $client = New-Object System.Net.Sockets.TcpClient
    $client.Connect("127.0.0.1", 11434)
    $client.Close()
    $open = $true
} catch {
    $open = $false
}

if ($open) {
    Write-Output "Ollama is already listening on 127.0.0.1:11434"
    Write-Output "Models stay in $models"
    exit 0
}

Write-Output "Starting Ollama from $bin"
Write-Output "Models stay in $models"
& $bin serve
