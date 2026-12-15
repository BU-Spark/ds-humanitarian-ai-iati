#!/usr/bin/env bash
# Release after a weekly re-pin pull request is merged (DATA-8, 2026-12-03). Run on George's computer, where fa26/.env
# holds the database and model credentials; nothing is stored in GitHub. Stops at the first failing step.
#   1. pull the merged branch    2. load the pinned dataset into Neo4j (two-phase LoadMeta; the site answers 503 until
#   step 6 finishes)    3. rebuild the KB and the suggestions against that graph    4. deploy gate (check --strict)
#   5. commit and push the suggestions    6. deploy with the Railway CLI
# Usage (from the repository root): bash fa26/scripts/release.sh <branch>
set -euo pipefail
branch="${1:?usage: bash fa26/scripts/release.sh <branch>}"
cd "$(git rev-parse --show-toplevel)"
git switch "$branch" && git pull --ff-only
python fa26/retrieval/load_neo4j.py --reset
python fa26/scripts/build_dataset.py build
python fa26/scripts/build_dataset.py check --strict
git add fa26/web/suggestions.json
git diff --cached --quiet || { git commit -q -m "Suggestions rebuilt for the re-pinned dataset" && git push; }
cd fa26 && npx -y @railway/cli up --service ds-humanitarian-ai-iati
echo "released $(git rev-parse --short HEAD)"
