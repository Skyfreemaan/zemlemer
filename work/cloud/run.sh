set -eu
[ "$MODE" = check ] || { echo 'Site update is being prepared'; exit 1; }
python3 work/cloud/check.py
