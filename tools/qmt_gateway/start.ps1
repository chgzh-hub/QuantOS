$ErrorActionPreference = "Stop"
$gatewayRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:PYTHONPATH = $gatewayRoot
python -m qmt_gateway
