@echo off
setlocal
set "BACKUP_ROOT=C:\bid-dashboard"
set "BACKUP_DEST=C:\Dashboard_Backups"
set "BACKUP_SCRIPT=%~f0"
echo Close all dashboards and stop any running data builds before continuing.
pause
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; try { $lines=Get-Content -LiteralPath $env:BACKUP_SCRIPT; $marker=[Array]::IndexOf($lines,'# POWERSHELL BACKUP'); if($marker -lt 0){throw 'Script marker not found'}; & ([scriptblock]::Create(($lines[($marker+1)..($lines.Count-1)] -join [Environment]::NewLine))) } catch { Write-Host $_ -ForegroundColor Red; exit 1 }"
if errorlevel 1 (
 echo BACKUP FAILED. Do not install the update until backup succeeds.
 pause
 exit /b 1
)
echo Backup completed successfully.
pause
exit /b 0
# POWERSHELL BACKUP
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$root=(Get-Item -LiteralPath $env:BACKUP_ROOT).FullName.TrimEnd('\')
$dest=$env:BACKUP_DEST
$stamp=Get-Date -Format 'yyyy-MM-dd_HHmmss_fff'
$target=Join-Path $dest $stamp
New-Item -ItemType Directory -Path $target -Force | Out-Null
function Get-SafeFiles([string]$folder) {
    foreach($item in Get-ChildItem -LiteralPath $folder -Force) {
        $rel=$item.FullName.Substring($root.Length+1).Replace('\','/')
        if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){continue}
        if($item.PSIsContainer){
            if($item.Name -in @('.venv','__pycache__','.git','.pytest_cache','node_modules')){continue}
            if($rel -match '^data/(amafhh/)?input/(sam|usaspending)(/|$)'){continue}
            if($rel -match '^data/bid_search(/|$)'){continue}
            Get-SafeFiles $item.FullName
        } else {
            if($item.Name -match '\.pyc$|^\.env($|\.)|\.env$|^secrets\.toml$|credential|api[_-]?key|password|\.pem$|\.pfx$'){continue}
            $item
        }
    }
}
function Write-BackupZip([string]$name,[object[]]$files) {
    if($files.Count -eq 0){throw "No files found for $name"}
    $final=Join-Path $target $name
    $temp=$final+'.partial'
    $zip=[IO.Compression.ZipFile]::Open($temp,[IO.Compression.ZipArchiveMode]::Create)
    try {
        foreach($file in $files){
            $rel=$file.FullName.Substring($root.Length+1).Replace('\','/')
            [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip,$file.FullName,$rel,[IO.Compression.CompressionLevel]::Optimal) | Out-Null
        }
    } finally {$zip.Dispose()}
    $check=[IO.Compression.ZipFile]::OpenRead($temp)
    try {
        if($check.Entries.Count -ne $files.Count){throw "Entry count mismatch: $name"}
        foreach($file in $files){
            $rel=$file.FullName.Substring($root.Length+1).Replace('\','/')
            $entry=$check.GetEntry($rel)
            if($null -eq $entry -or $entry.Length -ne $file.Length){throw "Size verification failed: $rel"}
            $stream=$entry.Open(); try {$stream.CopyTo([IO.Stream]::Null)} finally {$stream.Dispose()}
        }
    } finally {$check.Dispose()}
    Move-Item -LiteralPath $temp -Destination $final
    Write-Host ('Verified: '+$final+' ('+$files.Count+' files, '+[math]::Round((Get-Item -LiteralPath $final).Length/1MB,2)+' MB)') -ForegroundColor Green
}
$code=@(foreach($folder in @('core','prep','views','amafhh','competitor_intelligence','.streamlit','tests')) {
    $path=Join-Path $root $folder
    if(Test-Path -LiteralPath $path -PathType Container){Get-SafeFiles $path}
    elseif($folder -notin @('.streamlit','tests')){throw "Required folder missing: $path"}
})
$code+=@(Get-ChildItem -LiteralPath $root -File -Force | Where-Object { $_.Extension -in @('.py','.bat','.cmd','.json','.toml','.ini','.yaml','.yml','.cfg','.txt') -and $_.Name -notmatch 'credential|secret|api[_-]?key|password' })
$dataPath=Join-Path $root 'data'
if(!(Test-Path -LiteralPath $dataPath -PathType Container)){throw 'Data folder not found'}
$data=@(Get-SafeFiles $dataPath)
Write-Host ('Source files: '+$code.Count+'; data files: '+$data.Count)
Write-Host ('Data size before compression: '+[math]::Round(($data | Measure-Object Length -Sum).Sum/1MB,2)+' MB')
Write-BackupZip 'Application_Source.zip' $code
Write-BackupZip 'Processed_Data.zip' $data
Write-Host ('Backup folder: '+$target)
Write-Host 'Restore: close dashboards, extract both ZIPs into C:\bid-dashboard and replace matching files. Remove newly added patch files separately if needed.'
Write-Host 'Keep backups private. Government archives, Search Engine data, and recognized credential files are excluded.'
