# The matching private key lives in the release maintainer's Windows user key store.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$version = & .\.venv\Scripts\python.exe -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])"
if ($LASTEXITCODE -or $version -notmatch '^\d+\.\d+\.\d+(-(alpha|beta|rc)\.\d+)?$') { throw 'Invalid version' }
$folder = Join-Path dist $version
$zip = Get-Item -LiteralPath (Join-Path $folder "UsageDesk-$version-windows-x64.zip")
$sha = (Get-FileHash -Algorithm SHA256 -LiteralPath $zip.FullName).Hash.ToLowerInvariant()
$payload = '{"product":"UsageDesk-windows-x64","version":"' + $version + '","size":' + $zip.Length + ',"sha256":"' + $sha + '"}'
$bytes = [Text.Encoding]::UTF8.GetBytes($payload)
$key = [Security.Cryptography.CngKey]::Open('UsageDesk.Release.P256.v1')
try {
    $public = [Convert]::ToBase64String($key.Export([Security.Cryptography.CngKeyBlobFormat]::EccPublicBlob))
    if (!(Get-Content packaging/UsageDeskUpdater.cs -Raw).Contains('"' + $public + '"')) {throw 'Unexpected key'}
    $ec = [Security.Cryptography.ECDsaCng]::new($key)
    $ec.HashAlgorithm = [Security.Cryptography.CngAlgorithm]::Sha256
    $signature = $ec.SignData($bytes)
    if (!$ec.VerifyData($bytes, $signature)) {throw 'Signature failed'}
    [IO.File]::WriteAllBytes((Join-Path $zip.DirectoryName 'update.json'),$bytes)
    [IO.File]::WriteAllText((Join-Path $zip.DirectoryName 'update.json.sig'),[Convert]::ToBase64String($signature))
    $indexPath = Join-Path $zip.DirectoryName 'channels.payload'
    $index = [IO.File]::ReadAllBytes($indexPath)
    $indexSignature = $ec.SignData($index)
    if (!$ec.VerifyData($index, $indexSignature)) {throw 'Channel signature failed'}
    $envelope = @{payload=[Text.Encoding]::UTF8.GetString($index); signature=[Convert]::ToBase64String($indexSignature)} | ConvertTo-Json -Compress
    [IO.File]::WriteAllText((Join-Path $zip.DirectoryName 'channels.json'), $envelope)
} finally {
    if ($ec) { $ec.Dispose() }
    $key.Dispose()
}
