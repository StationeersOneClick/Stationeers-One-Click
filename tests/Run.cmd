@echo off
setlocal
if "%~1"=="" (
    echo Usage: Run.cmd "folder containing both official release ZIPs" [source-folder]
    echo Fixtures: BepInEx_win_x64_5.4.23.6.zip and StationeersLaunchPad-client-v1.3.0.zip
    exit /b 2
)
set "FIXTURES=%~f1"
set "SRC=%~dp0..\src"
if not exist "%SRC%\Installation.cs" set "SRC=%~dp0.."
if not "%~2"=="" set "SRC=%~f2"
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
set "OUT=%~dp0bin"
if not exist "%OUT%\" mkdir "%OUT%"
"%CSC%" /nologo /langversion:5 /target:exe /platform:x64 /optimize+ /warnaserror /r:System.Runtime.Serialization.dll,System.Xml.dll,System.IO.Compression.dll,System.IO.Compression.FileSystem.dll /out:"%OUT%\Test.exe" "%SRC%\Discovery.cs" "%SRC%\Downloads.cs" "%SRC%\Installation.cs" "%~dp0Test.cs"
if errorlevel 1 exit /b 1
"%OUT%\Test.exe" "%FIXTURES%"
exit /b %ERRORLEVEL%
