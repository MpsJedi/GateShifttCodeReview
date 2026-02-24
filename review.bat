@echo off
echo ====================================
echo   Claude Code Reviewer
echo ====================================
echo.

if "%~1"=="" (
    echo Usage: review.bat ^<MR_URL^>
    echo.
    echo Example:
    echo   review.bat https://gitlab.com/group/project/-/merge_requests/123
    echo.
    pause
    exit /b 1
)

python reviewer.py %*
pause
