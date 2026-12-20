# Creates the "Personal Finance" shortcut on the Desktop and in the Start menu.
# Run once:  powershell -ExecutionPolicy Bypass -File .\create-shortcut.ps1
$repo = Split-Path -Parent $MyInvocation.MyCommand.Path
$ws = New-Object -ComObject WScript.Shell
$targets = @(
    [Environment]::GetFolderPath('Desktop'),
    (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs')
)
foreach ($folder in $targets) {
    $lnk = $ws.CreateShortcut((Join-Path $folder 'Personal Finance.lnk'))
    $lnk.TargetPath = Join-Path $env:WINDIR 'System32\wscript.exe'
    $lnk.Arguments = '"' + (Join-Path $repo 'launch-hidden.vbs') + '"'
    $lnk.WorkingDirectory = $repo
    $lnk.WindowStyle = 7
    $lnk.IconLocation = (Join-Path $repo 'assets\icon.ico') + ',0'
    $lnk.Description = 'Personal Finance'
    $lnk.Save()
    Write-Host "Created: $folder\Personal Finance.lnk"
}
