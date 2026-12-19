# Crea el acceso directo "Finanzas Personales" en el Escritorio y en el menu Inicio.
# Ejecutar una vez:  powershell -ExecutionPolicy Bypass -File .\crear-acceso-directo.ps1
$repo = Split-Path -Parent $MyInvocation.MyCommand.Path
$ws = New-Object -ComObject WScript.Shell
$destinos = @(
    [Environment]::GetFolderPath('Desktop'),
    (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs')
)
foreach ($carpeta in $destinos) {
    $lnk = $ws.CreateShortcut((Join-Path $carpeta 'Finanzas Personales.lnk'))
    $lnk.TargetPath = Join-Path $env:WINDIR 'System32\wscript.exe'
    $lnk.Arguments = '"' + (Join-Path $repo 'iniciar-oculto.vbs') + '"'
    $lnk.WorkingDirectory = $repo
    $lnk.WindowStyle = 7
    $lnk.IconLocation = (Join-Path $repo 'assets\icono.ico') + ',0'
    $lnk.Description = 'Finanzas Personales'
    $lnk.Save()
    Write-Host "Creado: $carpeta\Finanzas Personales.lnk"
}
