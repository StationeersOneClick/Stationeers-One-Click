@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" (
    echo The Windows .NET Framework x64 compiler could not be found.
    popd
    exit /b 1
)
if not exist "bin\" mkdir "bin"
"%CSC%" /nologo /langversion:5 /platform:x64 /target:winexe /optimize+ /warnaserror /win32manifest:app.manifest /win32icon:StationeersSetup.ico /r:System.Runtime.Serialization.dll,System.Xml.dll,System.IO.Compression.dll,System.IO.Compression.FileSystem.dll,System.Windows.Forms.dll,System.Drawing.dll /out:bin\Stationeers-Setup.exe Discovery.cs Downloads.cs Installation.cs Artwork.cs Wizard.cs View.cs
set "RESULT=%ERRORLEVEL%"
if "%RESULT%"=="0" echo Built bin\Stationeers-Setup.exe
popd
exit /b %RESULT%
