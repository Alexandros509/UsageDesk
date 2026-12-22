# Disposable Windows integration tests. No release signing key or real account data is used.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$base = Join-Path (Get-Location) ('.test-data\upgrade-' + [guid]::NewGuid().ToString('N'))
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$null = New-Item -ItemType Directory -Path $base
Add-Type -AssemblyName System.IO.Compression.FileSystem
$key = [Security.Cryptography.ECDsaCng]::new(256)
$key.HashAlgorithm = [Security.Cryptography.CngAlgorithm]::Sha256
$public = [Convert]::ToBase64String($key.Key.Export([Security.Cryptography.CngKeyBlobFormat]::EccPublicBlob))
$src = (Get-Content packaging/UsageDeskUpdater.cs -Raw) -replace 'const string PublicKey = "[^"]+";', ('const string PublicKey = "' + $public + '";')
[IO.File]::WriteAllText("$base\Updater.cs",$src)
& $compiler /nologo /target:winexe /reference:System.IO.Compression.dll "/out:$base\UsageDeskUpdater.exe" "$base\Updater.cs"
if ($LASTEXITCODE) {throw 'Compiler failed'}
$program = @'
using System;
using System.IO;
using System.Threading;
class Program {
    static int Main(string[] args) {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        if (args.Length == 0) {
            for (int i=0; i<600; i++) {
                if (File.Exists(Path.Combine(root,"close"))) return 0;
                Thread.Sleep(100);
            }
            return 2;
        }
        if (File.Exists(Path.Combine(root,"broken"))) return 3;
        var name=Environment.GetEnvironmentVariable("USAGEDESK_READY_EVENT");
        if (!String.IsNullOrEmpty(name)) {
            EventWaitHandle.OpenExisting(name).Set();
            Thread.Sleep(2200);
        } else File.WriteAllText(Path.Combine(root,"relaunched"),"yes");
        return 0;
    }
}
'@
[IO.File]::WriteAllText("$base\Fixture.cs",$program)
& $compiler /nologo /target:winexe "/out:$base\UsageDesk.exe" "$base\Fixture.cs"
if ($LASTEXITCODE) {throw 'Fixture compilation failed'}
function Start-FixtureProcess($file, $arguments) {
    $info = [Diagnostics.ProcessStartInfo]::new($file, $arguments)
    $info.WorkingDirectory = $base
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    return [Diagnostics.Process]::Start($info)
}
$channel = [Text.Encoding]::UTF8.GetBytes('{"schema":1,"stable":null}')
[IO.File]::WriteAllBytes("$base\channels.payload",$channel)
[IO.File]::WriteAllText("$base\channels.payload.sig",[Convert]::ToBase64String($key.SignData($channel)))
$verify = Start-FixtureProcess "$base\UsageDeskUpdater.exe" 'channels'
if (!$verify.WaitForExit(10000) -or $verify.ExitCode -ne 0) {throw 'Signed index rejected'}
[IO.File]::AppendAllText("$base\channels.payload",' ')
$verify = Start-FixtureProcess "$base\UsageDeskUpdater.exe" 'channels'
if (!$verify.WaitForExit(10000) -or $verify.ExitCode -eq 0) {throw 'Modified index accepted'}
Write-Output "channels and channel-tamper passed"
foreach ($test in 'success','rollback','tamper','bad-signature','traversal') {
    $folder = "$base\$test"
    $work = "$folder\work"
    $data = "$folder\sample settings"
    $old = "$folder\current"
    $new = "$folder\zip\UsageDesk"
    foreach ($dir in $work,"$data\updates","$old\_internal","$new\_internal") {
        $null = New-Item -ItemType Directory -Path $dir
    }
    foreach ($dir in $new,$old) {
        Copy-Item -LiteralPath "$base\UsageDesk.exe","$base\UsageDeskUpdater.exe" -Destination $dir
        [IO.File]::WriteAllText("$dir\_internal\data","fixture")
    }
    Copy-Item -LiteralPath "$base\UsageDeskUpdater.exe" -Destination $work
    [IO.File]::WriteAllText("$data\display.ini","fixture")
    [IO.File]::WriteAllText("$old\old","before")
    if ($test -eq 'rollback') { [IO.File]::WriteAllText("$new\broken","fail") }
    $archive = "$work\package.zip"
    [IO.Compression.ZipFile]::CreateFromDirectory("$folder\zip",$archive)
    if ($test -eq 'traversal') {
        Add-Type -AssemblyName System.IO.Compression
        $zip = [IO.Compression.ZipFile]::Open($archive,[IO.Compression.ZipArchiveMode]::Update)
        $null = $zip.CreateEntry('UsageDesk/../escape')
        $zip.Dispose()
    }
    $hash = (Get-FileHash $archive -Algorithm SHA256).Hash.ToLowerInvariant()
    $json = '{"product":"UsageDesk-windows-x64","version":"1.2.3","size":' + (Get-Item $archive).Length + ',"sha256":"' + $hash + '"}'
    $bytes = [Text.Encoding]::UTF8.GetBytes($json)
    $signature = $key.SignData($bytes)
    if ($test -eq 'bad-signature') { $signature[0] = $signature[0] -bxor 1 }
    [IO.File]::WriteAllBytes("$work\update.json",$bytes)
    [IO.File]::WriteAllText("$work\update.json.sig",[Convert]::ToBase64String($signature))
    if ($test -eq 'tamper') { [IO.File]::AppendAllText($archive,"tamper") }
    $parent = Start-FixtureProcess "$old\UsageDesk.exe" ''
    try {
        $helper = Start-FixtureProcess "$work\UsageDeskUpdater.exe" ('apply 1.2.3 ' + $parent.Id + ' "' + $data + '"')
        for ($i=0; $i -lt 200 -and !$helper.HasExited -and !(Test-Path "$work\prepared"); $i++) { Start-Sleep -Milliseconds 50 }
        if ($test -in 'tamper','bad-signature','traversal') {
            if (!$helper.HasExited -or $helper.ExitCode -eq 0 -or (Test-Path "$work\prepared") -or (Test-Path "$folder\escape")) {throw "Accepted $test"}
        } else {
            if (!(Test-Path "$work\prepared")) {throw ("Staging failed " + (Get-Content "$work\error.txt"))}
            [IO.File]::WriteAllText("$work\approved","yes")
            [IO.File]::WriteAllText("$old\close","yes")
            if (!$helper.WaitForExit(30000)) {throw 'Timeout'}
            if ((Get-Content "$data\updates\previous-settings\display.ini") -ne 'fixture') {throw 'Missing settings backup'}
            if ($test -eq 'success') {
                if ($helper.ExitCode -or !(Test-Path "$old.previous\old") -or (Test-Path "$old\old")) {throw 'Install failed'}
            } else {
                for ($i=0; $i -lt 60 -and !(Test-Path "$old\relaunched"); $i++) { Start-Sleep -Milliseconds 50 }
                if (!$helper.ExitCode -or !(Test-Path "$old\old") -or !(Test-Path "$old\relaunched")) {throw 'Rollback failed'}
            }
        }
        Write-Output "$test passed"
    } finally {
        if (!$parent.HasExited) { [IO.File]::WriteAllText("$old\close","yes") }
    }
}
$key.Dispose()
