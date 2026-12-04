@echo off
rem DSH Web Bridge - silent launcher (put in Startup folder for auto start)
rem Uses pythonw so no console window; log goes to %LOCALAPPDATA%\DshWebBridge\bridge.log
setlocal
set "PYW=<HOME>\.workbuddy\binaries\python\versions\3.14.3\pythonw.exe"
set "SCRIPT=<HOME>\.workbuddy\skills\dsh-web-bridge\scripts\dsh_web_bridge.py"
set "LOGDIR=%LOCALAPPDATA%\DshWebBridge"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"

rem Skip if the port is already listening (avoid duplicate instances)
netstat -ano | findstr /C:"127.0.0.1:54200" | findstr /C:"LISTENING" >nul 2>&1
if not errorlevel 1 (
  echo [%date% %time%] already listening on 54200, skip>> "%LOGDIR%\bridge.log"
  exit /b 0
)

start "" /b "%PYW%" "%SCRIPT%" >> "%LOGDIR%\bridge.log" 2>&1
echo [%date% %time%] bridge started>> "%LOGDIR%\bridge.log"
exit /b 0
