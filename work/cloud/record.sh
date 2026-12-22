set -eu
[ "$GITHUB_REPOSITORY" = Skyfreemaan/zemlemer ]
[ "$GITHUB_REF" = refs/heads/main ]
for f in index.html revision.json alerts.ics alerts.xml checks.json; do
  test -f "outputs/github-pages/$f"
  test ! -L "outputs/github-pages/$f"
  cp "outputs/github-pages/$f" "$f"
done
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
if [ -f outputs/github-pages/lot/market-cache.json ]; then
  mkdir -p lot
  cp outputs/github-pages/lot/market-cache.json lot/market-cache.json
fi
git add -- index.html revision.json alerts.ics alerts.xml checks.json lot/market-cache.json
if ! git diff --cached --quiet; then
  git commit --only -m "Обновление участков $(date +%F)" -- index.html revision.json alerts.ics alerts.xml checks.json lot/market-cache.json
  git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push https://github.com/Skyfreemaan/zemlemer.git HEAD:refs/heads/main
fi
