# UsageDesk: keeps only the 5-hour and 7-day limits that Claude Code passes to its
# status line, then runs the status line that was configured before (previous.json).
$ErrorActionPreference = 'Stop'
$buffer = New-Object IO.MemoryStream
[Console]::OpenStandardInput().CopyTo($buffer)
$bytes = $buffer.ToArray()

# A failed write must never break the status line. The next message writes again.
try {
    $limits = ([Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json).rate_limits
    if ($limits) {
        $now = [long]([DateTime]::UtcNow - [DateTime]'1970-01-01').TotalSeconds
        $target = Join-Path $PSScriptRoot 'usage.json'
        # Usage only grows within one window. An idle session may repeat older numbers.
        if ([IO.File]::Exists($target)) {
            $old = [IO.File]::ReadAllText($target) | ConvertFrom-Json
            foreach ($key in 'five_hour', 'seven_day') {
                if ($old.$key -and $limits.$key -and $old.$key.resets_at -eq $limits.$key.resets_at -and
                    $old.$key.used_percentage -gt $limits.$key.used_percentage) { $limits.$key = $old.$key }
            }
        }
        $text = @{ received_at = $now; five_hour = $limits.five_hour; seven_day = $limits.seven_day } |
            ConvertTo-Json -Depth 4 -Compress
        $temp = Join-Path $PSScriptRoot "usage.$PID.tmp"
        try {
            [IO.File]::WriteAllText($temp, $text)
            if ([IO.File]::Exists($target)) { [IO.File]::Replace($temp, $target, [NullString]::Value) }
            else { [IO.File]::Move($temp, $target) }
        }
        finally { [IO.File]::Delete($temp) }
    }
}
catch { }

$saved = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'previous.json')) | ConvertFrom-Json
if (-not $saved.command) { exit 0 }
# Hand the command over in a variable so that it needs no second round of quoting.
$env:USAGEDESK_PREVIOUS = $saved.command
$start = New-Object Diagnostics.ProcessStartInfo
if ($env:MSYSTEM) {
    $start.FileName = (Get-Command bash.exe).Source
    $start.Arguments = '-c "eval \"$USAGEDESK_PREVIOUS\""'
}
else {
    $start.FileName = 'powershell.exe'
    $start.Arguments = '-NoProfile -Command "Invoke-Expression $env:USAGEDESK_PREVIOUS"'
}
$start.UseShellExecute = $false
$start.RedirectStandardInput = $true
try { [Console]::InputEncoding = New-Object Text.UTF8Encoding $false } catch { }
$process = [Diagnostics.Process]::Start($start)
try {
    $process.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
    $process.StandardInput.Close()
}
catch [IO.IOException] { }  # The previous status line may exit without reading.
$process.WaitForExit()
exit $process.ExitCode
