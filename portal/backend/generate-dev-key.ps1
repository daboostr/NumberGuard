$ErrorActionPreference = 'Stop'
$keyPath = Join-Path $PSScriptRoot 'NumberGuard.Plugins\NumberGuard.Demo.snk'
if (Test-Path -LiteralPath $keyPath) {
    throw "Signing key already exists; it will not be overwritten: $keyPath"
}

$rsa = [System.Security.Cryptography.RSACryptoServiceProvider]::new(2048)
try {
    $blob = $rsa.ExportCspBlob($true)
    $stream = [System.IO.File]::Open($keyPath, [System.IO.FileMode]::CreateNew,
        [System.IO.FileAccess]::Write, [System.IO.FileShare]::None)
    try {
        $stream.Write($blob, 0, $blob.Length)
    }
    finally {
        $stream.Dispose()
    }
}
finally {
    if ($blob) { [Array]::Clear($blob, 0, $blob.Length) }
    $rsa.Dispose()
}
Write-Host "Created a new local development signing key: $keyPath"
Write-Host 'The resulting public key token will differ from any existing deployment.'
