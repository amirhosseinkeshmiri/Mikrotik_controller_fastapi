$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true') {throw 'CI only'}
$installer = (Get-Item release/*Setup.exe).FullName
$dir = "$env:LOCALAPPDATA\Programs\HotSpotManagerV2"
$exe = "$dir\HotSpotManager.exe"
$data = "$env:LOCALAPPDATA\HotSpotManagerV2"
if ((Test-Path $data) -or (Test-Path $dir)) { throw 'Expected a clean runner' }
function Run-Checked($file,$arguments) {
  $proc = Start-Process $file -ArgumentList $arguments -PassThru -Wait
  if ($proc.ExitCode -ne 0) {throw "Exit $($proc.ExitCode) for $file"}
}
function Test-Launch($mode) {
  $app = Start-Process $exe -PassThru
  for ($i=0;$i -lt 100;$i++) {
    Start-Sleep -Milliseconds 250
    $app.Refresh()
    if ($app.HasExited) {throw 'Early exit'}
    if ($app.MainWindowTitle -like '*2.0.0-rc.2*') {break}
  }
  if ($app.MainWindowTitle -notlike '*2.0.0-rc.2*') {throw 'Missing main window'}
  if (!$app.CloseMainWindow() -or !$app.WaitForExit(20000) -or $app.ExitCode -ne 0) {throw 'Close failed'}
  python verify_rc.py $mode
  if ($LASTEXITCODE) {throw 'Data check failed'}
}
Run-Checked $installer '/S'
if ((Get-Item $exe).VersionInfo.ProductVersion -ne '2.0.0-rc.2') {throw 'ProductVersion'}
if (!(Test-Path "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\MikroTik HotSpot Manager.lnk")) {throw 'Missing shortcut'}
Run-Checked $exe '--smoke'
Test-Launch clean
Move-Item $data "$data.clean"
python verify_rc.py seed
if ($LASTEXITCODE) {throw 'Seed failed'}
Run-Checked $installer '/S'
Test-Launch preserved
Run-Checked $installer '/S'
Test-Launch preserved
Run-Checked "$dir\Uninstall.exe" '/S'
if (Test-Path $exe) {throw 'Uninstall failed'}
python verify_rc.py preserved
if ($LASTEXITCODE) {throw 'Uninstall lost data'}
Run-Checked $installer '/S'
Test-Launch preserved
$hash = (Get-FileHash $installer -Algorithm SHA256).Hash.ToLower()
"$hash  $(Split-Path $installer -Leaf)" | Set-Content release/SHA256SUMS -Encoding ascii
