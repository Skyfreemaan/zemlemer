set -eu
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
case "$MODE" in
  check) python3 work/cloud/check_evidence.py; exit;;
  auto|scan|publish) ;;
  *) exit 2;;
esac
task=$(python3 work/cloud/agent.py plan)
echo "Operation: $task"
if [ "$task" = skip ]; then exit 0; fi
if [ "$task" = scan ]; then
  python3 -m venv "$RUNNER_TEMP/zemlemer"
  . "$RUNNER_TEMP/zemlemer/bin/activate"
  python3 -m pip --disable-pip-version-check install --only-binary=:all: --quiet -r work/cloud/requirements.txt
  python3 -m unittest discover -s work/cloud -p 'test_*.py'
  python3 work/cloud/agent.py scan
  echo 'record=yes' >> "$GITHUB_OUTPUT"
elif [ "$task" = publish ]; then
  python3 work/cloud/agent.py publish
else exit 2; fi
echo 'ready=yes' >> "$GITHUB_OUTPUT"
