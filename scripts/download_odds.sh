#!/usr/bin/env bash
# Kapanis oranlari (football-data.co.uk) - egitim icin
set -euo pipefail
cd "$(dirname "$0")/.."; mkdir -p data/fd
for s in 2324 2425; do for l in E0 SP1 D1 I1 F1; do curl -fsSL --retry 3 -o "data/fd/${s}_$l.csv" "https://www.football-data.co.uk/mmz4281/$s/$l.csv"; done; done
