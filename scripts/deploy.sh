#!/usr/bin/env bash
# Bouwt en importeert de solution CogasComplianceMVP met de Power Platform CLI (pac).
# Getest ontwerp voor macOS (bash/zsh) met pac 2.x en python3. Zie docs/02-deploy-mac.md.
#
# Gebruik:
#   scripts/deploy.sh --env https://ORG.crm4.dynamics.com --site https://TENANT.sharepoint.com/sites/CogasCompliance \
#                     --mail naam@bedrijf.nl [--prompt-id GUID] [--lang 1043] [--version 1.0.0.2] [--no-import]
set -euo pipefail
cd "$(dirname "$0")/.."

ENV_URL=""; SITE=""; MAIL=""; PROMPT=""; LANG_CODE="1033"; VERSION="1.0.0.1"; DO_IMPORT=1
while [[ $# -gt 0 ]]; do
  case "$1" in
    --env) ENV_URL="$2"; shift 2;;
    --site) SITE="$2"; shift 2;;
    --mail) MAIL="$2"; shift 2;;
    --prompt-id) PROMPT="$2"; shift 2;;
    --lang) LANG_CODE="$2"; shift 2;;
    --version) VERSION="$2"; shift 2;;
    --no-import) DO_IMPORT=0; shift;;
    *) echo "Onbekende optie: $1"; exit 2;;
  esac
done
[[ -n "$SITE" && -n "$MAIL" ]] || { echo "--site en --mail zijn verplicht"; exit 2; }

XLSX=$(ls input/*.xlsx 2>/dev/null | head -1 || true)
if [[ -n "$XLSX" ]]; then
  echo "==> Seed uit $XLSX"
  python3 scripts/extract_seed.py "$XLSX"
else
  echo "==> Geen Excel in input/: lijsten worden zonder startregister aangemaakt"
fi

ARGS=(--site "$SITE" --mail "$MAIL" --lang "$LANG_CODE" --version "$VERSION")
[[ -n "$PROMPT" ]] && ARGS+=(--prompt-id "$PROMPT")
echo "==> Solution genereren"
python3 scripts/generate_solution.py "${ARGS[@]}"
python3 scripts/validate.py

echo "==> pac solution pack"
ZIP=build/CogasComplianceMVP_pac.zip
if pac solution pack --folder build/solution --zipfile "$ZIP" --packagetype Unmanaged; then
  echo "    pakket: $ZIP"
else
  echo "    pac pack faalde; gebruik de door Python gebouwde zip als terugval"
  ZIP=build/CogasComplianceMVP_unmanaged.zip
fi

if [[ $DO_IMPORT -eq 1 ]]; then
  [[ -n "$ENV_URL" ]] || { echo "--env is verplicht voor import (of gebruik --no-import)"; exit 2; }
  echo "==> Import naar $ENV_URL"
  if [[ -f deployment/settings.json ]]; then
    pac solution import --environment "$ENV_URL" --path "$ZIP" --settings-file deployment/settings.json --publish-changes
  else
    pac solution import --environment "$ENV_URL" --path "$ZIP" --publish-changes
  fi
  echo "==> Klaar. Volgende stap: koppel de connection references en zet de flows aan (docs/02-deploy-mac.md, stap 6)."
fi
