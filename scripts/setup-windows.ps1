param([string]$Destination = (Join-Path $PSScriptRoot "../runtime"))
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force $Destination | Out-Null
$revision = "7be6f65f1db715fe5dc5a4634c0d459b4eed42ec"
$modelBase = "https://huggingface.co/bartowski/SmolLM2-360M-Instruct-GGUF/resolve/$revision"

function Get-VerifiedFile($Name, $Url, $Expected) {
    $file = Join-Path $Destination $Name
    if ((Test-Path -LiteralPath $file) -and ((Get-FileHash $file).Hash -eq $Expected)) { return }
    $partial = "$file.download"
    curl.exe --fail --location --retry 2 --output $partial $Url
    if ($LASTEXITCODE -ne 0 -or (Get-FileHash $partial).Hash -ne $Expected) {
        throw "Download verification failed for $Name"
    }
    Move-Item -Force -LiteralPath $partial -Destination $file
}
Get-VerifiedFile "llama.zip" "https://github.com/ggml-org/llama.cpp/releases/download/b5046/llama-b5046-bin-win-avx2-x64.zip" "5D534B910F803FD5D4E137EDCD58EBEB225A6B6D046AB6B3813D2C0D0EE8DCAF"
Get-VerifiedFile "SmolLM2-360M-Instruct-Q4_K_M.gguf" "$modelBase/SmolLM2-360M-Instruct-Q4_K_M.gguf" "2FA3F013DCDD7B99F9B237717FA0B12D75BBB89984CC1274BE1471A465BAC9C2"
Get-VerifiedFile "SmolLM2-360M-Instruct-Q8_0.gguf" "$modelBase/SmolLM2-360M-Instruct-Q8_0.gguf" "C004AC34CCE45E03E4452BCA472535BC371FCB0D07AE560BBA2C57CE4A284B7B"
Expand-Archive -Force -LiteralPath (Join-Path $Destination "llama.zip") -DestinationPath (Join-Path $Destination "b5046")
