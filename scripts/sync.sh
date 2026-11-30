#!/usr/bin/env bash
# Release sync for harga-pangan state.
#   sync.sh pull
#   sync.sh push [--run-log-only] [--month YYYY-MM]...
# `data` release: six state Parquet files. `raw` release: raw-YYYY-MM.tar.gz.
# Env: SYNC_ROOT (default: repo root), GH_REPO / GH_TOKEN (read by gh).
set -euo pipefail

ROOT=${SYNC_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}
STATE=$ROOT/data/state
RAW=$ROOT/data/raw
MARK=$RAW/.synced   # mtime = end of last pull/push; push re-tars months with files newer than this
STATE_FILES=(price price_revision run_log spread dim_commodity dim_region)
NOTES="Source: PIHPS Bank Indonesia. Unofficial redistribution; not affiliated. Takedown on request."

die() { echo "sync.sh: $*" >&2; exit 1; }

# Asset names of a release, one per line. A missing release yields nothing; any other gh error is fatal.
assets() {
  local out
  if ! out=$(gh release view "$1" --json assets -q '.assets[].name' 2>&1); then
    case $out in
      *"release not found"*|*"not found"*) return 0 ;;
      *) die "gh release view $1: $out" ;;
    esac
  fi
  [ -z "$out" ] || printf '%s\n' "$out"
}

ensure_release() { # tag title
  gh release view "$1" >/dev/null 2>&1 \
    || gh release create "$1" --title "$2" --notes "$NOTES" --latest=false
}

pull() {
  local names m
  mkdir -p "$STATE" "$RAW"
  names=$(assets data)
  if [ -n "$names" ]; then
    gh release download data --pattern '*' --clobber --dir "$STATE"
  else
    echo "pull: no data assets yet (first run)"
  fi
  m=$(date -u +%Y-%m)
  if assets raw | grep -qxF "raw-$m.tar.gz"; then
    gh release download raw --pattern "raw-$m.tar.gz" --clobber --dir "$RAW"
    tar -xzf "$RAW/raw-$m.tar.gz" -C "$RAW"
    rm -f "$RAW/raw-$m.tar.gz"
  else
    echo "pull: no raw-$m.tar.gz yet"
  fi
  touch "$MARK"
}

push() {
  local only_log=0 months=() d m f tmp have
  while [ $# -gt 0 ]; do
    case $1 in
      --run-log-only) only_log=1 ;;
      --month) [ $# -ge 2 ] || die "--month needs YYYY-MM"; months+=("$2"); shift ;;
      *) die "unknown push arg: $1" ;;
    esac
    shift
  done

  if [ "$only_log" = 1 ]; then
    if [ ! -s "$STATE/run_log.parquet" ]; then
      echo "push: no run_log.parquet, nothing to record" >&2
      return 0
    fi
    ensure_release data "data (rolling state)"
    gh release upload data "$STATE/run_log.parquet" --clobber
    return 0
  fi

  # Guard: never publish an empty dataset.
  [ -s "$STATE/price.parquet" ] || die "refusing to push: $STATE/price.parquet missing or empty"
  for f in "${STATE_FILES[@]}"; do
    [ -s "$STATE/$f.parquet" ] || die "refusing to push: $STATE/$f.parquet missing or empty"
  done

  # Changed raw months: explicit --month, else month folders holding a file newer than the marker
  # (no marker = never synced = all months).
  if [ ${#months[@]} -eq 0 ] && [ -d "$RAW" ]; then
    for d in "$RAW"/????-??; do
      [ -d "$d" ] || continue
      if [ ! -e "$MARK" ] || [ -n "$(find "$d" -type f -newer "$MARK" -print -quit)" ]; then
        months+=("$(basename "$d")")
      fi
    done
  fi

  ensure_release raw "raw responses"
  ensure_release data "data (rolling state)"

  tmp=$(mktemp -d)
  trap "rm -rf '$tmp'" EXIT
  have=$(assets raw)
  # Raw first, state last: a failure midway leaves the published state untouched and a rerun redoes the rest.
  for m in ${months[@]+"${months[@]}"}; do
    [ -d "$RAW/$m" ] || die "no raw folder for month $m"
    # Merge into the remote tarball: this run may hold only part of a month (daily touches last month's
    # folder, monthly touches 13), so a plain re-tar would clobber older files.
    mkdir -p "$tmp/$m.work/$m"
    if printf '%s\n' "$have" | grep -qxF "raw-$m.tar.gz"; then
      mkdir -p "$tmp/dl"
      gh release download raw --pattern "raw-$m.tar.gz" --clobber --dir "$tmp/dl"
      tar -xzf "$tmp/dl/raw-$m.tar.gz" -C "$tmp/$m.work"
    fi
    cp -a "$RAW/$m/." "$tmp/$m.work/$m/"
    find "$tmp/$m.work" -name '.*.tmp' -delete
    tar -czf "$tmp/raw-$m.tar.gz" -C "$tmp/$m.work" "$m"
    gh release upload raw "$tmp/raw-$m.tar.gz" --clobber
  done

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
