@echo off
REM ===================================================
REM Factory Backend Environment Setup for Windows 2008 R2
REM ===================================================

REM ----------- Step 0: Set project root -----------
SET PROJECT_DIR=%~dp0
cd /d "%PROJECT_DIR%"

echo [INFO] Project directory: %PROJECT_DIR%

REM ----------- Step 1: Remove old virtual environment -----------
if exist .venv (
    echo [INFO] Removing old .venv...
    rmdir /s /q .venv
)

REM Delete all __pycache__ folders
echo [INFO] Removing __pycache__ folders...
for /d /r . %%d in (__pycache__) do (
    if exist "%%d" rmdir /s /q "%%d"
)

REM ----------- Step 2: Create new virtual environment -----------
echo [INFO] Creating new virtual environment...
python -m venv .venv

REM ----------- Step 3: Activate virtual environment -----------
call .venv\Scripts\activate

REM ----------- Step 4: Upgrade pip -----------
echo [INFO] Upgrading pip...
python -m pip install --upgrade pip

REM ----------- Step 5: Install dependencies (fixed versions) -----------
echo [INFO] Installing dependencies...
pip install fastapi==0.95.2 uvicorn==0.22.0 pydantic==1.8.2 websockets==9.1 sqlalchemy==1.4.48 pymysql==1.0.3 passlib==1.7.4 pyjwt==2.7.0

REM ----------- Step 6: Verify typing module -----------
echo [INFO] Verifying typing module...
python -c "import typing; print('[INFO] typing.py:', typing.__file__)"

REM ----------- Step 7: Test minimal Pydantic Optional model -----------
echo [INFO] Testing Pydantic Optional model...
echo "from typing import Optional" > test_optional.py
echo "from pydantic import BaseModel" >> test_optional.py
echo "class Example(BaseModel):" >> test_optional.py
echo "    section: Optional[str] = None" >> test_optional.py
echo "print(Example(section=None))" >> test_optional.py
echo "print(Example(section='Hello'))" >> test_optional.py

python test_optional.py

del test_optional.py

REM ----------- Step 8: Success message -----------
echo [SUCCESS] Environment setup complete.
echo [INFO] Activate your venv with: call .venv\Scripts\activate
echo [INFO] Run your server with: uvicorn main:app --reload

pause
