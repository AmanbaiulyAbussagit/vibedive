#!/bin/sh
# Installs VibeDive: ./install.sh asks for the language, ./install.sh en or ./install.sh ru does not.
dir="$(dirname "$(readlink -f "$0")")"
want="$1"
if [ -z "$want" ] && [ -t 0 ]; then
    printf 'Choose a language:\n  1  English\n  2  Русский (Russian)\n1 or 2, Enter for English: '
    read -r want || { echo; exit 130; }
fi
case "$want" in
''|1|en|EN|[Ee]nglish) exec "$dir/src/bin/vibedive" install en ;;
2|ru|RU|[Rr]ussian|[Рр]усский) exec "$dir/src/bin/vibedive" install ru ;;
*) echo "✗ Unknown language “$want”. Try: install.sh en | ru" >&2; exit 2 ;;
esac
