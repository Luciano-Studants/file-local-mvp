#!/usr/bin/env bash
# Baixa o LibreOffice (pacotes .deb oficiais da Document Foundation, x86_64), confere o SHA-256 publicado, extrai SEM instalar para «libreoffice/»
# e poda o que o app não usa (idiomas além de en-US/pt-BR, dicionários, ajuda, integração com a área de trabalho). Precisa de: curl, dpkg-deb.
# Versão: variável LO_VERSION ou, se vazia, a estável mais recente da listagem oficial. Nada vai para o Git (/libreoffice/ no .gitignore).
set -euo pipefail
cd "$(dirname "$0")/.."
base='https://download.documentfoundation.org/libreoffice/stable/'
pin() { python3 -c "import json,sys; d=json.load(open('tools/dependencias.json')).get('libreoffice_linux') or {}; print(d.get(sys.argv[1], ''))" "$1" 2>/dev/null || true; }
version="${LO_VERSION:-$(pin version)}"
if [ -z "$version" ]; then
  version="$(curl -fsSL "$base" | grep -oE 'href="[0-9]+\.[0-9]+\.[0-9]+/"' | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | sort -V | tail -1)"
fi
[ -n "$version" ] || { echo 'Não consegui descobrir a versão estável do LibreOffice (defina LO_VERSION).' >&2; exit 1; }
name="LibreOffice_${version}_Linux_x86-64_deb.tar.gz"
url="${base}${version}/deb/x86_64/${name}"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
echo "Baixando $url ..."
if ! curl -fsSL -o "$tmp/$name" "$url"; then      # versões antigas saem de «stable» e vão para o arquivo da Document Foundation
  url="https://downloadarchive.documentfoundation.org/libreoffice/old/${version}/deb/x86_64/${name}"
  echo "Não achei em «stable»; tentando $url ..."
  curl -fsSL -o "$tmp/$name" "$url"
fi
actual="$(sha256sum "$tmp/$name" | awk '{print $1}')"
expected="${LO_SHA256:-$(pin sha256)}"
if [ -z "$expected" ]; then expected="$(curl -fsSL "$url.sha256" | awk '{print $1}' | head -1 | tr 'A-F' 'a-f')"; fi
[ -n "$expected" ] || { echo "Sem checksum publicado. SHA-256 do arquivo baixado: $actual" >&2; exit 1; }
echo "LibreOffice $version: SHA-256 $actual (para fixar, copie para tools/dependencias.json em libreoffice_linux)"
[ "$expected" = "$actual" ] || { echo "SHA-256 não confere (esperado $expected, obtido $actual). Nada foi instalado." >&2; exit 1; }
mkdir "$tmp/t" "$tmp/x"; tar -xzf "$tmp/$name" -C "$tmp/t"
# Só os pacotes que o app usa (lista de permissões): núcleo, Writer, Calc, Impress, Draw, filtros, imagens, fontes, URE e os idiomas en-US/pt-BR.
count=0
for deb in "$tmp"/t/*/DEBS/*.deb; do
  pkg="$(basename "$deb")"
  case "$pkg" in
    *-core*|*-writer*|*-calc*|*-impress*|*-draw*|*-graphicfilter*|*-images*|*-ooofonts*|*-ure*|*-en-us*|*-pt-br*|libreoffice[0-9]*_*|*-pdfimport*|*-extension-pdf-import*)
      case "$pkg" in *-dict-*|*-help*|*-desktop-integration*|*-gnome-integration*|*-kde-integration*|*-debian-menus*) continue;; esac
      dpkg-deb -x "$deb" "$tmp/x"; count=$((count+1));;
  esac
done
echo "$count pacotes extraídos."
soffice="$(find "$tmp/x" -path '*/program/soffice' -type f | head -1)"
[ -n "$soffice" ] || { echo 'program/soffice não está nos pacotes extraídos.' >&2; exit 1; }
src="$(dirname "$(dirname "$soffice")")"
rm -rf libreoffice; mv "$src" libreoffice
rm -rf libreoffice/help libreoffice/share/gallery
printf 'url: %s\nsha256: %s\nversao: %s\ndata: %s\nlicença: MPL-2.0 (código-fonte em https://www.libreoffice.org/download/download-libreoffice/)\n' "$url" "$actual" "$version" "$(date -Is)" > libreoffice/ORIGEM.txt
echo "LibreOffice $version extraído em $(pwd)/libreoffice"; du -sh libreoffice; du -sh libreoffice/* | sort -rh | head -8
