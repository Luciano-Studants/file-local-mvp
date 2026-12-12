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
echo "FFmpeg instalado em $(pwd)/ffmpeg"
