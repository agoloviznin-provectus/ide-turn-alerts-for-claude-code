#!/bin/bash
# Builds the zip for a team plugin library from the committed HEAD, without changing the repo.
# It adds the owners from a local file that is not in git (.library-owners.json, a JSON list of
# {"name", "email"}) to metadata.owners in .claude-plugin/plugin.json, and, when .library-install.md
# exists, puts its text in the README in place of the GitHub install step; .library-update.md does the
# same for the GitHub update and remove steps. It leaves out the GitHub marketplace.json and scripts/.
#   scripts/library-zip.sh <out.zip>
# Prints the zip's SHA-256 and size in bytes.
set -euo pipefail
ARG="${1:?usage: scripts/library-zip.sh <out.zip>}"
OUT="$(cd "$(dirname "$ARG")" && pwd)/$(basename "$ARG")"
cd "$(dirname "$0")/.."
[ -f .library-owners.json ] || { echo "missing .library-owners.json" >&2; exit 1; }
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
git archive HEAD | tar -x -C "$WORK"
python3 - "$WORK" <<'PY'
import json, os, sys
work = sys.argv[1]
owners = json.load(open(".library-owners.json"))
if len(owners) < 2 or not all(o.get("name") and o.get("email") for o in owners):
    sys.exit("need at least 2 owners, each with name and email")
p = os.path.join(work, ".claude-plugin", "plugin.json")
m = json.load(open(p))
m.setdefault("metadata", {})["owners"] = owners
open(p, "w").write(json.dumps(m, indent=2) + "\n")
if os.path.exists(".library-install.md"):
    r = os.path.join(work, "README.md")
    s = open(r).read()
    start = s.index("1. Install the plugin")
    end = s.index("2. Run the setup command")
    s = s[:start] + open(".library-install.md").read().strip() + "\n\n" + s[end:]
    if os.path.exists(".library-update.md"):
        start = s.index("## Update or remove\n") + len("## Update or remove\n")
        end = s.index("Removing the plugin leaves")
        s = s[:start] + "\n" + open(".library-update.md").read().strip() + "\n\n" + s[end:]
    open(r, "w").write(s)
# the library has its own marketplace, and the zip script is author tooling
os.remove(os.path.join(work, ".claude-plugin", "marketplace.json"))
import shutil
shutil.rmtree(os.path.join(work, "scripts"))
PY
rm -f "$OUT"
(cd "$WORK" && zip -qr -X "$OUT" .)
shasum -a 256 "$OUT" | cut -d' ' -f1
stat -f %z "$OUT" 2>/dev/null || stat -c %s "$OUT"
