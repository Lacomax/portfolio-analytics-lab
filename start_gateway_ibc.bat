@echo off
REM Start IB Gateway via IBC for automated trading
REM ================================================
REM Prerequisites:
REM   1. IB Gateway installed (C:\Jts)
REM   2. IBC installed (C:\IBC)
REM   3. Config file at %USERPROFILE%\Documents\IBC\config.ini
REM      (copy from ibc\config.ini.template and fill credentials)
REM
REM Usage:
REM   start_gateway_ibc.bat              Start Gateway
REM   start_gateway_ibc.bat --paper      Start in paper mode (default)
REM   start_gateway_ibc.bat --live       Start in live mode

set TWS_MAJOR_VRSN=1019
set IBC_PATH=C:\IBC
set TWS_PATH=C:\Jts
set CONFIG=%USERPROFILE%\Documents\IBC\config.ini

if not exist "%IBC_PATH%\StartGateway.bat" (
    echo ERROR: IBC not found at %IBC_PATH%
    echo Download from https://github.com/IbcAlpha/IBC
    exit /b 1
)

if not exist "%CONFIG%" (
    echo ERROR: Config not found at %CONFIG%
    echo Copy ibc\config.ini.template to %CONFIG% and fill credentials.
    exit /b 1
)

echo Starting IB Gateway via IBC...
"%IBC_PATH%\StartGateway.bat" /INLINE
