@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=D:\Users\admin\AppData\Local\Programs\Python\Python313\python.exe"
if not exist "%PY%" set "PY=python"
echo 全量导入（关闭窗口或按 Ctrl+C 即中断，下次重新运行会自动续跑）
echo 推荐直接用界面 http://127.0.0.1:8777 的开始/暂停/停止按钮
echo.
"%PY%" ingest.py
echo.
echo 结束。按任意键关闭。
pause >nul
