#!/usr/bin/env bash
# Release sync for harga-pangan state.
#   sync.sh pull
#   sync.sh push [--run-log-only] [--month YYYY-MM]...
# `data` release: six state Parquet files. `raw` release: raw-YYYY-MM.tar.gz.
# Env: SYNC_ROOT (default: repo root), GH_REPO / GH_TOKEN (read by gh).
set -euo pipefail
# command substitutions must not swallow die/errexit (bash clears -e in them by default)
shopt -s inherit_errexit 2>/dev/null || true

ROOT=${SYNC_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}
STATE=$ROOT/data/state
RAW=$ROOT/data/raw
MARK=$RAW/.synced   # mtime = end of last pull/push; push re-tars months with files newer than this
STATE_FILES=(price price_revision run_log spread dim_commodity dim_region)
NOTES="Source: PIHPS Bank Indonesia. Unofficial redistribution; not affiliated. Takedown on request."

die() { echo "sync.sh: $*" >&2; exit 1; }

# Release id for a tag: prints the id, prints nothing on a confirmed 404, dies on anything else
# (auth, network, 5xx, unparsable). Never guess "absent" from error text.
release_id() {
  local out first status
  out=$(gh api -i "repos/{owner}/{repo}/releases/tags/$1" 2>/dev/null) || true
  # Pure bash, no pipe: `printf | head -n1` makes head exit on the first line, and with
  # `set -o pipefail` that SIGPIPE fails the whole script on Linux (it did on the first
  # Actions run; Git Bash on Windows tolerated it).
  first=${out%%$'
'*}        # first line, e.g. "HTTP/2.0 404 Not Found"
  first=${first%$''}        # strip CR
  status=${first#* }          # drop "HTTP/x.y "
  status=${status%% *}        # keep the code
  case $status in
    200) gh api "repos/{owner}/{repo}/releases/tags/$1" --jq .id ;;
    404) return 0 ;;
    *) die "release lookup for tag '$1' failed (HTTP ${status:-none}); refusing to guess" ;;
  esac
}

# All asset names of a release id, paginated (`gh release view --json assets` may cap at 100).
list_assets() { gh api --paginate "repos/{owner}/{repo}/releases/$1/assets?per_page=100" --jq '.[].name'; }

# Id of a release, creating it first only if the lookup confirmed 404.
ensure_release() { # tag title
  local id
  id=$(release_id "$1") || exit 1
  if [ -z "$id" ]; then
    gh release create "$1" --title "$2" --notes "$NOTES" --latest=false >/dev/null
    id=$(release_id "$1") || exit 1
    [ -n "$id" ] || die "created release '$1' but cannot look it up"
  fi
  printf '%s
' "$id"
}

valid_month() { [[ $1 =~ ^[0-9]{4}-[0-9]{2}$ ]]; }

pull() {
  local id names f m rid rnames
  mkdir -p "$STATE" "$RAW"
  # The data release must be seeded (local `sync.sh push`) before CI runs: an empty or partial state
  # would give DQ no baseline and the next push would publish a short dataset.
  id=$(release_id data)
  [ -n "$id" ] || die "release 'data' does not exist; seed it first with a local 'scripts/sync.sh push'"
  names=$(list_assets "$id")
  for f in "${STATE_FILES[@]}"; do
    grep -qxF "$f.parquet" <<<"$names"       || die "release 'data' lacks $f.parquet; seed it first with a local 'scripts/sync.sh push'"
  done
  gh release download data --pattern '*.parquet' --clobber --dir "$STATE"
  m=$(date -u +%Y-%m)
  rid=$(release_id raw)
  if [ -n "$rid" ]; then
    rnames=$(list_assets "$rid")
    if grep -qxF "raw-$m.tar.gz" <<<"$rnames"; then
      gh release download raw --pattern "raw-$m.tar.gz" --clobber --dir "$RAW"
      tar -xzf "$RAW/raw-$m.tar.gz" -C "$RAW"
      rm -f "$RAW/raw-$m.tar.gz"
    else
      echo "pull: no raw-$m.tar.gz yet"
    fi
  else
    echo "pull: no raw release yet"
  fi
  touch "$MARK"
}

push() {
  local only_log=0 months=() d m f tmp have did rid
  while [ $# -gt 0 ]; do
    case $1 in
      --run-log-only) only_log=1 ;;
      --month)
        [ $# -ge 2 ] || die "--month needs YYYY-MM"
        valid_month "$2" || die "--month must match YYYY-MM, got '$2'"
        months+=("$2"); shift ;;
      *) die "unknown push arg: $1" ;;
    esac
    shift
  done

  if [ "$only_log" = 1 ]; then
    # Never creates `data`: a release holding only run_log would look seeded.
    if [ ! -s "$STATE/run_log.parquet" ]; then
      echo "push: no run_log.parquet, nothing to record" >&2
      return 0
    fi
    did=$(release_id data)
    [ -n "$did" ] || die "release 'data' does not exist; run_log not uploaded"
    gh release upload data "$STATE/run_log.parquet" --clobber
    return 0
  fi

  # Guard: never publish an empty dataset. Only a full push passing this may create `data`.
  [ -s "$STATE/price.parquet" ] || die "refusing to push: $STATE/price.parquet missing or empty"
  for f in "${STATE_FILES[@]}"; do
    [ -s "$STATE/$f.parquet" ] || die "refusing to push: $STATE/$f.parquet missing or empty"
  done

  # Changed raw months: explicit --month, else month folders holding a file newer than the marker
  # (no marker = never synced = all months).
  if [ ${#months[@]} -eq 0 ] && [ -d "$RAW" ]; then
    for d in "$RAW"/????-??; do
      [ -d "$d" ] || continue
      valid_month "$(basename "$d")" || continue
      if [ ! -e "$MARK" ] || [ -n "$(find "$d" -type f -newer "$MARK" -print -quit)" ]; then
        months+=("$(basename "$d")")
      fi
    done
  fi

  rid=$(ensure_release raw "raw responses")
  did=$(ensure_release data "data (rolling state)")
  have=$(list_assets "$rid")   # paginated; a failure here aborts before any upload

  tmp=$(mktemp -d)
  trap "rm -rf '$tmp'" EXIT
  # Raw first, state last: a failure midway leaves the published state untouched and a rerun redoes the rest.
  for m in ${months[@]+"${months[@]}"}; do
    [ -d "$RAW/$m" ] || die "no raw folder for month $m"
    # Merge into the remote tarball: this run may hold only part of a month (daily touches last month's
    # folder, monthly touches 13), so a plain re-tar would clobber older files. `have` is the complete
    # paginated listing, so absence here is real; a failed download dies (set -e) instead of clobbering.
    mkdir -p "$tmp/$m.work/$m"
    if grep -qxF "raw-$m.tar.gz" <<<"$have"; then
      mkdir -p "$tmp/dl"
      gh release download raw --pattern "raw-$m.tar.gz" --clobber --dir "$tmp/dl"
      tar -xzf "$tmp/dl/raw-$m.tar.gz" -C "$tmp/$m.work"
    fi
    cp -a "$RAW/$m/." "$tmp/$m.work/$m/"
    find "$tmp/$m.work" -name '.*.tmp' -delete
    tar -czf "$tmp/raw-$m.tar.gz" -C "$tmp/$m.work" "$m"
    gh release upload raw "$tmp/raw-$m.tar.gz" --clobber
  done

  # ponytail: not atomic. Assets are replaced one by one; a mid-upload failure can leave a missing
  # price.parquet or new price next to a stale price_revision/spread (mixed generations). A missing
  # price.parquet or other state file now stops the next `pull` (it requires all six) instead of
  # publishing a short dataset. Upgrade: a versioned release per run plus a pointer asset.
  for f in "${STATE_FILES[@]}"; do
    gh release upload data "$STATE/$f.parquet" --clobber
  done
  mkdir -p "$RAW" && touch "$MARK"
}

cmd=${1:-}; [ $# -eq 0 ] || shift
case $cmd in
  pull) pull "$@" ;;
  push) push "$@" ;;
  *) die "usage: sync.sh pull | push [--run-log-only] [--month YYYY-MM]..." ;;
esac
