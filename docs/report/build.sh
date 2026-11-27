#!/usr/bin/env sh
# Builds docs/report/PeopleOS_Report.pdf from main.tex (XeLaTeX, two passes), then runs the language check.
#   sh docs/report/build.sh
set -e
cd "$(dirname "$0")"
MIKTEX="$LOCALAPPDATA/Programs/MiKTeX/miktex/bin/x64"
[ -d "$MIKTEX" ] && PATH="$MIKTEX:$PATH"
xelatex -interaction=nonstopmode -halt-on-error main.tex >/dev/null
xelatex -interaction=nonstopmode -halt-on-error main.tex >/dev/null
cp main.pdf PeopleOS_Report.pdf
grep -E "Output written on main.pdf" main.log
echo "Overfull boxes: $(grep -c Overfull main.log || true)"
node check_language.mjs
