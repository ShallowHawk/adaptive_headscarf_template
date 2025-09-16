@echo off
chcp 65001 >nul
title 智能头巾模板设计工具

echo.
echo ========================================
echo   🎨 智能头巾模板设计工具
echo   基于智能图案分析的自适应边框系统
echo ========================================
echo.

echo [1/4] 检查Python环境...
python --version >nul 2>&1
if errorlevel 1 (
    echo ❌ 错误: 未找到Python环境
    echo.
    echo 请先安装Python 3.8或更高版本:
    echo https://www.python.org/downloads/
    echo.
    pause
    exit /b 1
)

for /f "tokens=2" %%i in ('python --version 2^>^&1') do set PYTHON_VER=%%i
echo ✅ Python版本: %PYTHON_VER%

echo.
echo [2/4] 检查依赖包...
python -c "import gradio" >nul 2>&1
if errorlevel 1 (
    echo ⚠️  正在安装依赖包，请稍等...
    echo.
    pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple/
    if errorlevel 1 (
        echo ❌ 依赖安装失败
        echo 请检查网络连接或手动安装: pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple/
        pause
        exit /b 1
    )
    echo ✅ 依赖安装完成
) else (
    echo ✅ 依赖包已安装
)

echo.
echo [3/4] 检查项目文件...
if not exist "src\adaptive_web_interface.py" (
    echo ❌ 错误: 缺少核心文件
    echo 请确保在正确的项目目录中运行此脚本
    pause
    exit /b 1
)
echo ✅ 项目文件完整

echo.
echo [4/4] 启动应用...
echo.
echo 🚀 正在启动Web界面...
echo ⏳ 首次启动可能需要1-2分钟...
echo 📱 启动后会自动打开浏览器窗口
echo.
echo ⚠️  重要提示:
echo    - 请保持此窗口打开
echo    - 关闭此窗口将停止服务
echo    - 按 Ctrl+C 可以安全退出
echo.
echo ==========================================
echo.

python main_adaptive.py

echo.
echo 📱 程序已退出
pause