param([string]$Destination=(Join-Path $PSScriptRoot 'GettyBatch-1.0.exe'))
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem
Add-Type -AssemblyName System.IO.Compression
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (!(Test-Path -LiteralPath $compiler)) { throw 'Requires 64-bit .NET Framework 4.8 on Windows' }
if (!(Test-Path -LiteralPath (Join-Path $PSScriptRoot 'runtime.zip'))) {
    throw 'Missing runtime.zip. See BUILD.md to prepare the local runtime before compiling.'
}
$dest=[System.IO.Path]::GetFullPath($Destination)
if (Test-Path -LiteralPath $dest) {throw "Choose a new destination. File exists: $dest"}
$dir=Join-Path ([IO.Path]::GetTempPath()) ('GettyBuild-'+[Guid]::NewGuid().ToString('N'))
[void](New-Item -ItemType Directory -Path $dir)
try {
    $payload=Join-Path $dir 'content.zip'
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'runtime.zip') -Destination $payload
    $zip=[System.IO.Compression.ZipFile]::Open($payload,[System.IO.Compression.ZipArchiveMode]::Update)
    try {
        foreach ($name in 'app.py','inverse.py','matte.npz','fusion.py','restore.py','pairing.py','legacy.py','worker.py') {
            [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip,(Join-Path $PSScriptRoot $name),$name)
        }
    } finally {$zip.Dispose()}
    $hash=(Get-FileHash -LiteralPath $payload -Algorithm SHA256).Hash
    $source=[IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Launcher.cs')).Replace('PAYLOAD_COUNT',[string](Get-Item $payload).Length).Replace('PAYLOAD_HASH',$hash)
    $cs=Join-Path $dir 'Launcher.cs'
    [IO.File]::WriteAllText($cs,$source,[Text.Encoding]::UTF8)
    $exe=Join-Path $dir 'GettyBatch.exe'
    $wpf=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\WPF'
    $xaml=Join-Path $PSScriptRoot 'Window.xaml'
    $folders=Join-Path $PSScriptRoot 'Folders.cs'
    $desktop=Join-Path $PSScriptRoot 'Desktop.cs'
    $icon=Join-Path $PSScriptRoot "app.ico"
    & $compiler "/win32icon:$icon" /nologo /codepage:65001 /platform:x64 /target:winexe /optimize+ "/out:$exe" "/res:$xaml,Window.xaml" /r:System.IO.Compression.dll /r:System.Web.Extensions.dll /r:System.Windows.Forms.dll /r:System.Xaml.dll "/r:$wpf\WindowsBase.dll" "/r:$wpf\PresentationCore.dll" "/r:$wpf\PresentationFramework.dll" $cs $desktop $folders
    if ($LASTEXITCODE -ne 0) {throw 'Compile failed'}
    $stream=[IO.File]::Open($exe,[IO.FileMode]::Append)
    try {
        $inputStream=[IO.File]::OpenRead($payload)
        try {$inputStream.CopyTo($stream)} finally {$inputStream.Dispose()}
    } finally {$stream.Dispose()}
    [IO.File]::Copy($exe,$dest,$false)
    Get-FileHash -LiteralPath $dest -Algorithm SHA256
} finally {
    if ((Split-Path $dir -Parent) -eq ([IO.Path]::GetTempPath()).TrimEnd('\') -and (Split-Path $dir -Leaf) -match '^GettyBuild-[0-9a-f]{32}$') {
        Remove-Item -LiteralPath $dir -Recurse -Force
    }
}
