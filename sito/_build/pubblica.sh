#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Comando di build di Cloudflare Pages per il sito di AURA (aura.statocritico.it).
# Impostazioni del progetto Pages: root = radice del repository, Build command = sh sito/_build/pubblica.sh,
# Build output directory = dist.
# Copia in dist/ solo i file pubblicabili: le pagine sono già generate e incluse nel commit
# (python3 sito/_build/genera.py), qui non si esegue Python. Esclusi: _build/, *.md (tranne
# AURA_PER_AGENTI.md, il file per gli assistenti AI), README.
set -e
cd "$(dirname "$0")/../.."
rm -rf dist
mkdir -p dist
for f in sito/*.html sito/cerca.json sito/_headers; do cp "$f" dist/; done
for d in manuale per guida formazione assets; do cp -R "sito/$d" dist/; done
# nessun file di lavoro tra quelli pubblicati
find dist -name '*.md' -delete
# file per gli assistenti AI (generati da genera.py): unico .md pubblicato, più llms.txt
cp sito/AURA_PER_AGENTI.md sito/llms.txt dist/
# le scene di esempio del mockup (scene/esempio.json) non sono usate dalle pagine
rm -rf dist/assets/img/esempio
test -f dist/index.html && test -f dist/404.html && test -f dist/assets/style.css
test -s dist/AURA_PER_AGENTI.md && test -s dist/llms.txt
echo "Pubblicabili: $(find dist -type f | wc -l) file in dist/"
