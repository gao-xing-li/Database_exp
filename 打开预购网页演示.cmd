@echo off
setlocal
pushd "%~dp0"
set "PYTHONUTF8=1"
".conda-env\python.exe" -c "import runpy,sys;from pathlib import Path;p=next(Path.cwd().glob('*/*/verify_presale_web.py'));sys.path.insert(0,str(p.parent));sys.argv=[str(p),'--interactive'];runpy.run_path(str(p),run_name='__main__')"
if errorlevel 1 pause
popd
