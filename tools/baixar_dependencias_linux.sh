#!/usr/bin/env bash
# Baixa o FFmpeg LGPL (BtbN/FFmpeg-Builds, linux64-lgpl-shared) para a pasta «ffmpeg/», confere o SHA-256 publicado e recusa build GPL/nonfree.
# Uso: tools/baixar_dependencias_linux.sh   (nada vai para o Git: /ffmpeg/ está no .gitignore)
set -euo pipefail
cd "$(dirname "$0")/.."
base='https://github.com/BtbN/FFmpeg-Builds/releases/download/latest'
name='ffmpeg-master-latest-linux64-lgpl-shared.tar.xz'
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
curl -fsSL -o "$tmp/$name" "$base/$name"
curl -fsSL -o "$tmp/checksums.sha256" "$base/checksums.sha256"
expected="$(grep " $name\$" "$tmp/checksums.sha256" | awk '{print $1}' | head -1)"
actual="$(sha256sum "$tmp/$name" | awk '{print $1}')"
[ -n "$expected" ] || { echo "Sem checksum publicado para $name" >&2; exit 1; }
[ "$expected" = "$actual" ] || { echo "SHA-256 não confere (esperado $expected, obtido $actual). Nada foi instalado." >&2; exit 1; }
mkdir "$tmp/x"; tar -xJf "$tmp/$name" -C "$tmp/x"
src="$(find "$tmp/x" -maxdepth 1 -mindepth 1 -type d | head -1)"
banner="$("$src/bin/ffmpeg" -hide_banner -version)"
if echo "$banner" | grep -Eq -- '--enable-(gpl|nonfree)'; then echo 'Este FFmpeg é GPL/nonfree; só aceito LGPL. Nada foi instalado.' >&2; exit 1; fi
rm -rf ffmpeg; mkdir ffmpeg
cp -a "$src/bin" "$src/lib" ffmpeg/
rm -f ffmpeg/bin/ffplay
cp -a "$src"/LICENSE* "$src"/COPYING* "$src"/README* ffmpeg/ 2>/dev/null || true
printf 'url: %s/%s\nsha256: %s\ndata: %s\n%s\n' "$base" "$name" "$actual" "$(date -Is)" "$(echo "$banner" | head -1)" > ffmpeg/ORIGEM.txt
# Para a release (LGPL): guarda o build exato e o código-fonte correspondente (commit ou tag lido da linha de versão) em ffmpeg-origem/.
rm -rf ffmpeg-origem; mkdir ffmpeg-origem
cp "$tmp/$name" "ffmpeg-origem/ffmpeg-build-${actual:0:12}.tar.xz"
first="$(echo "$banner" | head -1)"
ref="$(echo "$first" | grep -oE -- '-g[0-9a-f]{7,40}' | head -1 | cut -c3- || true)"
if [ -z "$ref" ]; then ver="$(echo "$first" | grep -oE 'ffmpeg version n?[0-9]+\.[0-9]+(\.[0-9]+)?' | grep -oE '[0-9]+\.[0-9]+(\.[0-9]+)?' || true)"; [ -n "$ver" ] && ref="refs/tags/n$ver"; fi
if [ -n "$ref" ]; then
  safe="$(echo "$ref" | tr '/' '_')"
  curl -fsSL -o "ffmpeg-origem/ffmpeg-fonte-$safe.tar.gz" "https://github.com/FFmpeg/FFmpeg/archive/$ref.tar.gz"
else
  echo "AVISO: não consegui ler o commit/versão do FFmpeg em «$first»; o código-fonte NÃO foi baixado."
fi
printf 'build: %s\nzip original: %s\nfonte: https://github.com/FFmpeg/FFmpeg/archive/%s.tar.gz\n%s\n' "$first" "$actual" "$ref" "$(echo "$banner" | grep '^configuration:' | head -1)" > ffmpeg-origem/ffmpeg-LEIA-ME.txt
echo "FFmpeg instalado em $(pwd)/ffmpeg (origem e fonte em ffmpeg-origem/)"
