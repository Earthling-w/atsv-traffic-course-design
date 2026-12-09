@echo off
setlocal enabledelayedexpansion
REM init_git_v106.cmd - ExecutionPolicy-free local Git baseline & tag script (v1.06)
REM 1) Never touches global git config (repo-local identity only if unset)
REM 2) Restricts staging strictly to source/config/skill/template/test/preset paths
REM 3) Verifies clean tree before tagging; rolls back staged index on commit failure
REM
REM Changes vs init_git_v105.cmd:
REM   a) init_git_v105.cmd and init_git_v106.cmd added to the single-file staging list.
REM   b) commit message and tag bumped to v1.06.
REM   c) No new controlled directory: every v1.06 artifact lands inside core/,
REM      presets/, knowledge/, or tests/, already staged as whole trees.
REM
REM NOTE: this file must stay pure ASCII. cmd.exe parses batch files using the OEM
REM code page, so a non-ASCII path in a FOR list gets mangled into garbage and
REM "if exist" silently evaluates false. Non-ASCII root docs are added via a git
REM glob instead, which git expands itself without going through cmd encoding.

if not exist ".git" (
    git init || exit /b 1
    echo [OK] Initialized local Git repository.
)

for /f "delims=" %%i in ('git config --local user.name 2^>nul') do set "LOCAL_NAME=%%i"
if "%LOCAL_NAME%"=="" (
    git config --local user.name "ATSV Local"
    echo [INFO] Set repo-local git user.name = ATSV Local
)

for /f "delims=" %%i in ('git config --local user.email 2^>nul') do set "LOCAL_EMAIL=%%i"
if "%LOCAL_EMAIL%"=="" (
    git config --local user.email "atsv@localhost"
    echo [INFO] Set repo-local git user.email = atsv@localhost
)

REM Stage ONLY controlled source paths (explicitly excluding output/, runs/, archives)
for %%P in (.gitignore config core adapters presets scripts skills knowledge prompts templates tests) do (
    if exist "%%P" git add -- "%%P"
)
for %%P in (atsv.py verify_atsv_v102.py run_atsv.cmd run_atsv.ps1 init_git_v102.cmd init_git_v103.cmd init_git_v104.cmd init_git_v105.cmd init_git_v106.cmd) do (
    if exist "%%P" git add -- "%%P"
)
for %%P in (02_frank_wolfe_bpr_ue_solver.py 03_build_week2_transcad_report.py) do (
    if exist "%%P" git add -- "%%P"
)
REM Non-ASCII doc names: let git expand the glob, never pass them through cmd.
REM Use :(glob) so "*" does NOT cross "/" -- plain "*.md" is recursive in git and
REM would drag in .staging_*/vendor_imported archives.
if exist ".git" git add -- ":(glob)*.md"
if exist "verified_data" git add -- "verified_data"

git diff --cached --quiet
if %errorlevel%==0 (
    echo [INFO] No staged changes to commit.
) else (
    git commit -m "feat(atsv): v1.06 automatic pre-action guard loop + unified presets catalog + four-software real-data tools"
    if errorlevel 1 (
        echo [FAIL] git commit failed; rolling back staged index...
        git reset HEAD
        exit /b 1
    )
)

REM Verify tracked working tree is clean before tagging
git diff --quiet
if errorlevel 1 (
    echo [WARN] Unstaged tracked modifications exist; skipping tag to avoid partial state.
    exit /b 2
)

git tag -f v1.06 || exit /b 1
echo [PASS] Tagged v1.06 cleanly.
git log -1 --oneline
endlocal
