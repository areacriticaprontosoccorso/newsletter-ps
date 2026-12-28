#!/usr/bin/env bash
# Installa ffmpeg e ffprobe sul runner (file identico in EM, POCUS e NIV).
# Prima i pacchetti di Ubuntu, con un tempo massimo; se il server e' lento o non risponde (28/12/2026:
# oltre 10 minuti, EM usci' senza podcast) scarica la versione gia' pronta di BtbN da GitHub e ne
# controlla l'impronta SHA-256.
set -u
DEST="${FFMPEG_DEST:-/usr/local/bin}"
BASE="https://github.com/BtbN/FFmpeg-Builds/releases/download/latest"

pronto() { ffmpeg -version >/dev/null 2>&1 && ffprobe -version >/dev/null 2>&1; }

da_ubuntu() {
  sudo timeout -k 10 60 apt-get update || echo "apt-get update non completato, provo comunque"
  # A tempo solo lo scaricamento: interrompere l'installazione lascerebbe i pacchetti a meta'.
  sudo timeout -k 10 120 apt-get install -y --download-only ffmpeg \
    && sudo apt-get install -y --no-download ffmpeg
}

da_github() {
  local dir nome
  dir="$(mktemp -d)" || return 1
  curl -fsSL --retry 2 --max-time 60 -o "$dir/impronte" "$BASE/checksums.sha256" || return 1
  nome="$(awk '{print $2}' "$dir/impronte" | grep -E '^ffmpeg-n[0-9.]+-latest-linux64-gpl-[0-9.]+\.tar\.xz$' | sort -V | head -1)"
  [ -n "$nome" ] || { echo "nessun pacchetto adatto su GitHub"; return 1; }
  curl -fsSL --retry 2 --max-time 180 -o "$dir/$nome" "$BASE/$nome" || return 1
  (cd "$dir" && grep -F "  $nome" impronte | sha256sum -c -) || return 1
  tar -xJf "$dir/$nome" -C "$dir" --strip-components=2 --wildcards '*/bin/ffmpeg' '*/bin/ffprobe' || return 1
  if [ -w "$DEST" ]; then install -m 755 "$dir/ffmpeg" "$dir/ffprobe" "$DEST/"
  else sudo install -m 755 "$dir/ffmpeg" "$dir/ffprobe" "$DEST/"; fi
  rm -rf "$dir"
  hash -r
}

if ! pronto; then
  da_ubuntu
  if ! pronto; then
    echo "ffmpeg: pacchetti di Ubuntu non disponibili in tempo, uso la versione pronta da GitHub"
    da_github
  fi
fi
if pronto; then ffmpeg -version | head -1; else echo "::warning::ffmpeg non installato: niente podcast e niente Reel"; exit 1; fi
