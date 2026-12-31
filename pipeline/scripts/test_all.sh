#!/bin/sh
# The whole offline test suite, three parts at once: sh pipeline/scripts/test_all.sh
cd "$(dirname "$0")/.." || exit 1
PY=${PY:-.venv/bin/python}; [ -x "$PY" ] || PY=python3
T=$(mktemp -d); bad=0
for i in 0 1 2; do
  ls tests/test_*.py | awk -v i=$i 'NR%3==i' | xargs "$PY" -m pytest -q -p no:cacheprovider >"$T/$i" 2>&1 & eval "p$i=$!"
done
for i in 0 1 2; do eval "wait \$p$i" || { bad=1; grep -E "^(FAILED|ERROR)|Error" "$T/$i" | head -30; }; tail -1 "$T/$i"; done
rm -r "$T"; exit $bad
