$ErrorActionPreference = "Stop"

$validator = Join-Path $HOME ".codex\skills\getagent\scripts\validate.py"
if (-not (Test-Path $validator)) {
    throw "GetAgent validator not found. Run: npx -y @bitget-ai/getagent-skill install --client codex"
}

& py -3.14 $validator ".\playbooks\funding-carry-signal"

