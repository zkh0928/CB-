@echo off
cd /d %~dp0
echo ================================
echo 跨境电商财务系统 - 启动脚本
echo ================================
echo.

REM 检查Python
python --version >nul 2>&1
if errorlevel 1 (
    echo 错误: 未找到Python，请先安装Python 3.10+
    pause
    exit /b 1
)

REM 检查.env文件
if not exist ".env" (
    echo 提示: .env文件不存在，正在从.env.example创建...
    copy .env.example .env >nul
    echo 请编辑.env文件，填入实际的API密钥
    echo.
)

REM 安装依赖
echo 正在检查依赖...
pip install -r ..\requirements.txt --quiet

REM 创建上传目录
if not exist "uploads" mkdir uploads

REM 启动应用
echo.
echo 启动Web应用...
echo 访问地址: http://localhost:5000
echo 默认账号: admin / admin123
echo.
python app.py
