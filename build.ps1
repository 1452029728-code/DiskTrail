param([Parameter(Mandatory)][string]$PythonZip)
$ErrorActionPreference='Stop'
$dest=Join-Path $PSScriptRoot 'dist\DiskManager-V14'
if(Test-Path $dest){throw '请在空白构建目录中运行，避免混入本地索引。'}
$app=New-Item -ItemType Directory -Path "$dest\app" -Force
$runtime=Join-Path $dest 'runtime'
$site=python -B -c "import PIL,pathlib;print(pathlib.Path(PIL.__file__).parent.parent)"
Expand-Archive -LiteralPath $PythonZip -DestinationPath $runtime
@('python313.zip','.','..\app') | Set-Content "$runtime\python313._pth" -Encoding ascii
foreach($lib in 'PIL','psutil'){
 $sub=New-Item -ItemType Directory "$runtime\$lib"
 Get-ChildItem "$site\$lib" -File | Where-Object Extension -in '.py','.pyd','.dll','.i','.dat','.typed' | Copy-Item -Destination $sub
}
Copy-Item "$site\pillow-*.dist-info\licenses\LICENSE" "$runtime\Pillow-LICENSE.txt"
Copy-Item "$site\psutil-*.dist-info\LICENSE" "$runtime\psutil-LICENSE.txt"
foreach($name in 'catalog.py','actions.py','reveal.py','worker.py','server.py','ui.html','style.css','ui.js','icons.js','drive.svg','mark.svg'){Copy-Item "$PSScriptRoot\app\$name" $app}
Copy-Item "$PSScriptRoot\使用说明.txt" $dest
$csc="$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& $csc /nologo /optimize+ /target:winexe "/win32icon:$PSScriptRoot\mark.ico" /r:System.Windows.Forms.dll "/out:$dest\DiskManager.exe" "$PSScriptRoot\Launcher.cs"
if($LASTEXITCODE){throw 'launcher'}
& $csc /nologo /optimize+ /target:exe /r:System.Drawing.dll "/out:$dest\app\thumb.exe" "$PSScriptRoot\Thumbnail.cs"
if($LASTEXITCODE){throw 'thumb'}
& "$runtime\python.exe" -B -c "import sqlite3,psutil,PIL.Image,ctypes,http.server;print('Runtime OK')"
if($LASTEXITCODE){throw 'runtime'}
[IO.Compression.ZipFile]::CreateFromDirectory($dest,"$PSScriptRoot\dist\DiskManager-Windows-x64-V14.zip",[IO.Compression.CompressionLevel]::Optimal,$true)
