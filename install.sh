#!/usr/bin/env bash
usage() {
  cat <<'USAGE'
usage: ./install.sh
Applies this bundle to the current machine. From a git checkout only tracked files are installed; otherwise caches
are skipped. Idempotent: unchanged files are skipped, changed files are backed
up to ~/.claude/backups/bundle-<stamp>/ before being replaced. The bundle's own install.sh, export.sh,
README.md and retire.json are copied to ~/.claude/bundle/ verbatim, so their __HOME__ placeholders survive. retire.json is processed first (retired files
and settings entries are backed up and removed). settings.json is MERGED (bundle wins for workflow keys, this
machine keeps env (incl. the per-machine mode, env CLAUDE_MODE) and autoMode, enabledPlugins and extraKnownMarketplaces keep local entries (bundle wins per key), allow/deny lists are unioned, hooks are replaced per event+matcher so a hook
is never registered twice; local-only matchers stay). ~/.claude.json
gets the codex-worker and agy-worker MCP servers, ~/.codex/config.toml gets the codex-worker block appended if missing.
claude/lint/ruff.toml is always installed to ~/.claude/lint/ruff.toml (a changed copy is backed up first). After
the run only the 5 newest ~/.claude/backups/bundle-* directories are kept. When ruff, mypy, vulture or pylint
is not on PATH it is installed with `uv tool install <tool>`, or a warning says what is inactive (lint-guard
for ruff, quality-gate checks for the others).
Run it from a normal terminal, not from inside a Claude Code session.
USAGE
}
set -euo pipefail
case ${1:-} in -h|--help) usage; exit 0 ;; esac
HERE=$(cd "$(dirname "$0")" && pwd)
STAMP=$(date +%Y%m%d-%H%M%S)
BACKUP=$HOME/.claude/backups/bundle-$STAMP
find_codex() {
  local cand env_file="$HOME/.claude/mcp/codex-worker/.env" env_bin=""
  if [ -f "$env_file" ]; then
    env_bin=$(sed -n 's/^CODEX_BIN=//p' "$env_file" | head -n 1)
  fi
  for cand in "${CODEX_BIN:-}" "$(command -v codex || true)" "$env_bin" \
    "$HOME/.local/bin/codex" "$HOME/.npm-global/bin/codex"; do
    if [ -n "$cand" ] && [ -x "$cand" ]; then
      printf '%s\n' "$cand"
      return 0
    fi
  done
  return 0
}
CODEX_BIN=$(find_codex)
AGY_BIN=$(command -v agy || true)
AGY_BIN_MISSING=0
if [ -z "$AGY_BIN" ]; then AGY_BIN=$HOME/.local/bin/agy; AGY_BIN_MISSING=1; fi
AGY_PYTHON_OK=1
python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' || AGY_PYTHON_OK=0
CLAUDE_JSON_BACKED_UP=0
[ -n "$CODEX_BIN" ] || { echo "codex CLI not found (PATH, ~/.claude/mcp/codex-worker/.env, ~/.local/bin, ~/.npm-global/bin) - install it (https://chatgpt.com/codex/install.sh) or run with CODEX_BIN=/path/to/codex"; exit 1; }
command -v python3 >/dev/null || { echo "python3 is required"; exit 1; }
BACKUPS_KEPT=5
CHANGED=0

sed_escape() { printf '%s' "$1" | sed -e 's/[\\&#]/\\&/g'; }
render() {
  sed -e "s#__CODEX_BIN__#$(sed_escape "$CODEX_BIN")#g" -e "s#__AGY_BIN__#$(sed_escape "$AGY_BIN")#g" \
    -e "s#__HOME__#$(sed_escape "$HOME")#g" "$1"
}
backup() {
  [ -e "$1" ] || return 0
  mkdir -p "$BACKUP/$(dirname "${1#"$HOME"/}")"
  cp -a "$1" "$BACKUP/${1#"$HOME"/}"
}
install_file() {
  local src=$1 dst=$2 mode=${3:-644} tmp
  tmp=$(mktemp)
  render "$src" > "$tmp"
  if [ -e "$dst" ] && cmp -s "$tmp" "$dst"; then rm -f "$tmp"; return 0; fi
  backup "$dst"
  mkdir -p "$(dirname "$dst")"
  mv "$tmp" "$dst"
  chmod "$mode" "$dst"
  echo "updated: $dst"
  CHANGED=$((CHANGED + 1))
}

install_raw() {
  local src=$1 dst=$2 mode=${3:-644}
  if [ -e "$dst" ] && cmp -s "$src" "$dst"; then return 0; fi
  backup "$dst"
  mkdir -p "$(dirname "$dst")"
  cp "$src" "$dst"
  chmod "$mode" "$dst"
  echo "updated: $dst"
  CHANGED=$((CHANGED + 1))
}

list_bundle_files() {
  local dir=$1 prefix rel p
  unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR
  if prefix=$(git -C "$HERE" rev-parse --show-prefix 2>/dev/null) && [ -z "$prefix" ]; then
    rel=${dir#"$HERE"/}
    while IFS= read -r -d '' p; do
      [ -f "$HERE/$p" ] && [ ! -L "$HERE/$p" ] || continue
      printf '%s\0' "$HERE/$p"
    done < <(git -C "$HERE" ls-files -z -- "$rel")
  else
    find "$dir" \( -name __pycache__ -o -name .pytest_cache -o -name .mypy_cache -o -name .hypothesis -o -name .ruff_cache \) -prune -o -type f ! -name '*.pyc' -print0
  fi
}

mkdir -p "$HOME/.claude/backups" "$HOME/.codex"
install_file "$HERE/claude/CLAUDE.md" "$HOME/.claude/CLAUDE.md"
install_file "$HERE/claude/statusline-command.sh" "$HOME/.claude/statusline-command.sh" 755
for d in agents skills prompts templates; do
  [ -d "$HERE/claude/$d" ] || continue
  while IFS= read -r -d '' f; do install_file "$f" "$HOME/.claude/$d/${f#"$HERE"/claude/$d/}"; done < <(list_bundle_files "$HERE/claude/$d")
done
for d in bin hooks; do
  [ -d "$HERE/claude/$d" ] || continue
  while IFS= read -r -d '' f; do install_file "$f" "$HOME/.claude/$d/${f#"$HERE"/claude/$d/}" 755; done < <(list_bundle_files "$HERE/claude/$d")
done
[ ! -f "$HERE/claude/lint/ruff.toml" ] || install_file "$HERE/claude/lint/ruff.toml" "$HOME/.claude/lint/ruff.toml"
install_file "$HERE/claude/mcp/codex-worker/codex_worker.py" "$HOME/.claude/mcp/codex-worker/codex_worker.py" 755
[ ! -f "$HERE/claude/mcp/codex-worker/codex_worker_test.py" ] || install_file "$HERE/claude/mcp/codex-worker/codex_worker_test.py" "$HOME/.claude/mcp/codex-worker/codex_worker_test.py"
[ ! -f "$HERE/claude/mcp/codex-worker/test_codex_worker.py" ] || install_file "$HERE/claude/mcp/codex-worker/test_codex_worker.py" "$HOME/.claude/mcp/codex-worker/test_codex_worker.py"
install_file "$HERE/claude/mcp/codex-worker/requirements.txt" "$HOME/.claude/mcp/codex-worker/requirements.txt"
printf 'CODEX_BIN=%s\n' "$CODEX_BIN" > "$HOME/.claude/mcp/codex-worker/.env"
AGY_SRC=$HERE/claude/mcp/agy-worker
AGY_DST=$HOME/.claude/mcp/agy-worker
if [ -d "$AGY_SRC" ]; then
  while IFS= read -r -d '' f; do
    name=${f#"$AGY_SRC"/}
    case "$name" in */*) continue ;; esac
    [ "$name" != allowed-remotes.txt ] || continue
    install_file "$f" "$AGY_DST/$name" "$([ "$name" = agy_worker.py ] && echo 755 || echo 644)"
  done < <(list_bundle_files "$AGY_SRC")
  if [ ! -e "$AGY_DST/allowed-remotes.txt" ]; then
    install_file "$AGY_SRC/allowed-remotes.txt" "$AGY_DST/allowed-remotes.txt"
  elif ! cmp -s "$AGY_SRC/allowed-remotes.txt" "$AGY_DST/allowed-remotes.txt"; then
    echo "note: $AGY_DST/allowed-remotes.txt differs from the bundle's, keeping this machine's allowlist"
  fi
fi
install_file "$HERE/codex/AGENTS.md" "$HOME/.codex/AGENTS.md"
for f in export.sh install.sh README.md retire.json; do
  [ -f "$HERE/$f" ] || continue
  install_raw "$HERE/$f" "$HOME/.claude/bundle/$f" "$([ "${f##*.}" = sh ] && echo 755 || echo 644)"
done

RETIRE=$HERE/retire.json
if [ -f "$RETIRE" ]; then
  python3 - "$RETIRE" "$HOME/.claude" "$BACKUP" "$HOME/.claude/settings.json" <<'PY'
import json, os, shutil, sys

spec = json.load(open(sys.argv[1]))
claude_dir, backup, settings_path = sys.argv[2], sys.argv[3], sys.argv[4]
home = os.path.dirname(claude_dir)


def keep_path(path):
    dest = os.path.join(backup, os.path.relpath(path, home))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    return dest


def keep_copy(path):
    dest = keep_path(path)
    if os.path.isdir(path):
        shutil.copytree(path, dest, dirs_exist_ok=True)
    else:
        shutil.copy2(path, dest)


for relative in spec.get("files", []):
    path = os.path.join(claude_dir, relative)
    if not os.path.exists(path):
        continue
    keep_copy(path)
    if os.path.isdir(path):
        shutil.rmtree(path)
    else:
        os.remove(path)
    print(f"retired: {path}")

if not os.path.exists(settings_path):
    raise SystemExit(0)
settings = json.load(open(settings_path))
dropped = []
for dotted, names in spec.get("settings", {}).items():
    names = [name.replace("__HOME__", home) for name in names]
    node = settings
    for part in dotted.split("."):
        node = node.get(part) if isinstance(node, dict) else None
        if node is None:
            break
    if isinstance(node, dict):
        for name in names:
            if node.pop(name, None) is not None:
                dropped.append(f"{dotted}.{name}")
    elif isinstance(node, list):
        for name in names:
            while name in node:
                node.remove(name)
                dropped.append(f"{dotted}[{name}]")
if dropped:
    shutil.copy2(settings_path, keep_path(settings_path) + ".pre-retire")
    json.dump(settings, open(settings_path, "w"), indent=2, ensure_ascii=False)
    open(settings_path, "a").write("\n")
    print("retired settings entries: " + ", ".join(dropped))
PY
fi

build_venv() {
  local server=$1 venv marker req
  shift
  venv=$HOME/.claude/mcp/$server/.venv
  marker=$(mktemp)
  cat "$@" > "$marker"
  local args=()
  for req in "$@"; do args+=(-r "$req"); done
  if [ ! -x "$venv/bin/python" ] || ! cmp -s "$marker" "$venv/.installed-requirements" 2>/dev/null; then
    echo "building venv: $venv"
    if python3 -m venv "$venv" 2>/dev/null && "$venv/bin/pip" install -q "${args[@]}"; then :
    elif command -v uv >/dev/null; then uv venv -q "$venv" && uv pip install -q --python "$venv/bin/python" "${args[@]}"
    else echo "could not build the venv (python3 -m venv failed and uv is missing)"; exit 1; fi
    cp "$marker" "$venv/.installed-requirements"
  fi
  rm -f "$marker"
  "$venv/bin/python" -c "import mcp" || { echo "venv is missing the mcp package"; exit 1; }
}
CODEX_MCP_DIR=$HOME/.claude/mcp/codex-worker
build_venv codex-worker "$CODEX_MCP_DIR/requirements.txt"
if [ -d "$AGY_SRC" ] && [ "$AGY_PYTHON_OK" = 0 ]; then
  echo "WARNING: python3 is older than 3.12, skipping agy-worker (venv and registration)"
elif [ -d "$AGY_SRC" ]; then
  build_venv agy-worker "$AGY_DST/requirements.txt" "$AGY_DST/requirements-dev.txt"
fi

warn_agy_prerequisites() {
  local tool missing=()
  if [ "$AGY_BIN_MISSING" = 1 ]; then
    echo "WARNING: agy is not on PATH, falling back to $AGY_BIN in the registration"
    echo "  install: curl -fsSL https://antigravity.google/cli/install.sh | bash, then run agy once to sign in"
  fi
  for tool in bwrap xdg-dbus-proxy; do
    [ -e "/usr/bin/$tool" ] || echo "WARNING: /usr/bin/$tool not found, the agy-worker sandbox cannot start (apt install bubblewrap xdg-dbus-proxy)"
  done
  for tool in pdfinfo pdfseparate pdfunite; do command -v "$tool" >/dev/null || missing+=("$tool"); done
  if [ "${#missing[@]}" != 0 ]; then
    echo "WARNING: pdfinfo, pdfseparate or pdfunite not found, the PDF tools of agy-worker are off (apt install poppler-utils)"
  fi
}
[ ! -d "$AGY_SRC" ] || warn_agy_prerequisites

ensure_tool() {
  local tool=$1 consequence=$2
  if ! command -v "$tool" >/dev/null && command -v uv >/dev/null; then uv tool install "$tool" || true; fi
  if command -v "$tool" >/dev/null; then return 0; fi
  echo "WARNING: $tool is not installed, $consequence (uv tool install $tool)"
  if command -v uv >/dev/null; then echo "uv tool bin directory (add it to PATH): $(uv tool dir --bin)"; fi
}
ensure_tool ruff "lint-guard is inactive"
for tool in mypy vulture pylint; do ensure_tool "$tool" "quality-gate skips its checks"; done

SETTINGS=$HOME/.claude/settings.json
RENDERED_SETTINGS=$(mktemp)
render "$HERE/claude/settings.json" > "$RENDERED_SETTINGS"
python3 - "$SETTINGS" "$RENDERED_SETTINGS" "$BACKUP" <<'PY'
import json, os, shutil, sys
bundle = json.load(open(sys.argv[2]))
path = sys.argv[1]
local = json.load(open(path)) if os.path.exists(path) else {}
merged = dict(local)
for key, value in bundle.items():
    if key == "env":
        merged["env"] = {**value, **local.get("env", {})}
    elif key == "permissions":
        perms = dict(local.get("permissions", {}))
        for lst in ("allow", "deny", "ask"):
            if lst in value or lst in perms:
                perms[lst] = list(dict.fromkeys(list(perms.get(lst, [])) + list(value.get(lst, []))))
        for other in value:
            if other not in ("allow", "deny", "ask"):
                perms[other] = value[other]
        merged["permissions"] = perms
    elif key == "hooks":
        hooks = {k: list(v) for k, v in local.get("hooks", {}).items()}
        for event, entries in value.items():
            taken = {e.get("matcher") for e in entries if isinstance(e, dict)}
            local_only = [e for e in hooks.get(event, [])
                          if not isinstance(e, dict) or e.get("matcher") not in taken]
            hooks[event] = list(entries) + local_only
        merged["hooks"] = hooks
    elif key in ("enabledPlugins", "extraKnownMarketplaces") and isinstance(value, dict):
        current = local.get(key)
        merged[key] = {**(current if isinstance(current, dict) else {}), **value}
    elif key == "autoMode":
        merged.setdefault("autoMode", value)
    else:
        merged[key] = value
if merged == local:
    print("settings.json: unchanged")
else:
    if os.path.exists(path):
        os.makedirs(os.path.join(sys.argv[3], ".claude"), exist_ok=True)
        shutil.copy2(path, os.path.join(sys.argv[3], ".claude", "settings.json"))
    json.dump(merged, open(path, "w"), indent=2, ensure_ascii=False)
    open(path, "a").write("\n")
    changed = sorted(k for k in set(merged) | set(local) if merged.get(k) != local.get(k))
    print("settings.json: merged, changed keys: " + ", ".join(changed))
PY
rm -f "$RENDERED_SETTINGS"

warn_missing_hook_interpreters() {
  [ -f "$SETTINGS" ] || return 0
  python3 - "$SETTINGS" <<'PY'
import json, os, sys

seen = set()
for entries in json.load(open(sys.argv[1])).get("hooks", {}).values():
    for entry in entries:
        for hook in entry.get("hooks", []):
            words = hook.get("command", "").split()
            if not words or not words[0].startswith("/") or os.path.exists(words[0]) or words[0] in seen:
                continue
            seen.add(words[0])
            script = next((os.path.basename(w) for w in words if w.endswith(".py")), hook["command"])
            print(f"WARNING: hook interpreter {words[0]} does not exist ({script}), that hook will not run")
PY
}
warn_missing_hook_interpreters

canonical_json() { python3 -c 'import json,sys; print(json.dumps(json.loads(sys.argv[1]),sort_keys=True))' "$1"; }
backup_claude_json_once() {
  [ "$CLAUDE_JSON_BACKED_UP" = 0 ] || return 0
  backup "$HOME/.claude.json"
  CLAUDE_JSON_BACKED_UP=1
}
RENDERED_MCP=$(mktemp)
render "$HERE/claude/mcp-servers.json" > "$RENDERED_MCP"
while IFS= read -r server; do
  if [ "$server" = agy-worker ] && [ "$AGY_PYTHON_OK" = 0 ]; then continue; fi
  MCP_JSON=$(python3 -c 'import json,sys; print(json.dumps(json.load(open(sys.argv[1]))["mcpServers"][sys.argv[2]]))' "$RENDERED_MCP" "$server")
  CURRENT=$(python3 -c 'import json,os,sys; p=os.path.expanduser("~/.claude.json"); d=json.load(open(p)) if os.path.exists(p) else {}; print(json.dumps(d.get("mcpServers",{}).get(sys.argv[1])))' "$server")
  if [ "$(canonical_json "$MCP_JSON")" = "$(canonical_json "$CURRENT")" ]; then
    echo "~/.claude.json: $server already registered"
    continue
  fi
  backup_claude_json_once
  if command -v claude >/dev/null; then
    claude mcp remove "$server" -s user >/dev/null 2>&1 || true
    claude mcp add-json "$server" "$MCP_JSON" -s user
  else
    python3 - "$server" "$MCP_JSON" <<'PY'
import json, os, sys
p = os.path.expanduser("~/.claude.json")
d = json.load(open(p)) if os.path.exists(p) else {}
d.setdefault("mcpServers", {})[sys.argv[1]] = json.loads(sys.argv[2])
json.dump(d, open(p, "w"), indent=2)
print(f"~/.claude.json: {sys.argv[1]} registered (python merge; claude CLI not on PATH)")
PY
  fi
done < <(python3 -c 'import json,sys; print("\n".join(json.load(open(sys.argv[1]))["mcpServers"]))' "$RENDERED_MCP")
rm -f "$RENDERED_MCP"

CODEX_CFG=$HOME/.codex/config.toml
if [ -e "$CODEX_CFG" ] && grep -q '^\[mcp_servers.codex-worker\]' "$CODEX_CFG"; then
  if grep -q "$HOME/.claude/mcp/codex-worker/codex_worker.py" "$CODEX_CFG"; then echo "~/.codex/config.toml: codex-worker block present"
  else echo "~/.codex/config.toml: codex-worker block present but with different paths - review it by hand"; fi
else
  backup "$CODEX_CFG"
  render "$HERE/codex/config.fragment.toml" >> "$CODEX_CFG"
  echo "updated: $CODEX_CFG (codex-worker block appended)"
fi
python3 -c "import tomllib,sys; tomllib.load(open(sys.argv[1],'rb'))" "$CODEX_CFG" && echo "~/.codex/config.toml: valid TOML"

while IFS= read -r stale; do
  rm -rf "$stale"
  echo "rotated backup: $stale"
done < <(find "$HOME/.claude/backups" -mindepth 1 -maxdepth 1 -type d -name 'bundle-*' | sort -r | tail -n +$((BACKUPS_KEPT + 1)))

if python3 -c "import json,sys; sys.exit(0 if json.load(open(sys.argv[1])).get('env', {}).get('CLAUDE_MODE', '').strip().lower() == 'personal' else 1)" "$HOME/.claude/settings.json"; then
  echo "mode: personal (CLAUDE_MODE in ~/.claude/settings.json env)"
else
  echo "mode: work (default; set env CLAUDE_MODE=personal on a private machine)"
fi

echo
echo "done. files changed: $CHANGED$( [ -d "$BACKUP" ] && echo "; backups in $BACKUP" )"
echo "next:"
echo "  - restart Claude Code (agents, hooks and MCP servers load at session start)"
echo "  - claude mcp list            -> codex-worker and agy-worker must show Connected"
echo '  - for t in codex-gate context-guard git-guard git-policy mode-notice payload-probe read-guard repo-facts; do python3 ~/.claude/hooks/$t-test.py || break; done'
echo '  - cd ~/.claude/mcp/agy-worker && .venv/bin/python -m pytest -q'
echo '  - cd ~/.claude/mcp/codex-worker && ../agy-worker/.venv/bin/python -m pytest -q test_codex_worker.py'
echo "  - ~/.claude/bin/repo-facts            -> toolchain facts of the current repo (also the SessionStart hook)"
echo "  - claude login / codex login if this machine is fresh; set autoMode.environment for this machine's repos"
