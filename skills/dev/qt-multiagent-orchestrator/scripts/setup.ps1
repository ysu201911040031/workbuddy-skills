# Qt 多 Agent 环境准备（PowerShell 7 / 5.1 均可）
# 用法：pwsh -File setup.ps1  或  powershell -ExecutionPolicy Bypass -File setup.ps1
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here

Write-Host "[1/3] 建虚拟环境（uv）"
if (-not (Test-Path .venv)) { uv venv .venv --python 3.11 }
$py = Join-Path $here ".venv\Scripts\python.exe"

Write-Host "[2/3] 装依赖：deepagents + langchain-openai"
uv pip install --python $py deepagents langchain-openai

Write-Host "[3/3] 自检"
Write-Host "提示：先设置模型 Key（当前对话模型 = 火山方舟 DeepSeek V4.1 Flash）"
Write-Host '  $env:ARK_API_KEY="你的方舟Key"'
Write-Host '  $env:ARK_MODEL="deepseek-v4-1-flash-261017"'
Write-Host '  $env:ARK_BASE_URL="https://ark.cn-beijing.volces.com/api/v3"'
& $py check_env.py --key-from-dsh
