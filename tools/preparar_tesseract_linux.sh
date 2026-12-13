#!/usr/bin/env bash
# Copia o Tesseract (instalado pelo apt) para a pasta «tesseract/» com as bibliotecas de que ele precisa, para o AppImage.
# Layout: tesseract/tesseract + tesseract/lib/*.so, com RPATH relativo ($ORIGIN) — roda sem o Tesseract do sistema.
# Os dados de idioma (eng/por) vêm de tessdata/ do repositório. Precisa de: apt install tesseract-ocr patchelf
set -euo pipefail
cd "$(dirname "$0")/.."
exe="$(command -v tesseract)" || { echo 'tesseract não encontrado (apt install tesseract-ocr).' >&2; exit 1; }
command -v patchelf >/dev/null || { echo 'patchelf não encontrado (apt install patchelf).' >&2; exit 1; }
rm -rf tesseract; mkdir -p tesseract/lib
cp -L "$exe" tesseract/tesseract
# Bibliotecas do sistema que NÃO se copiam (vêm da glibc da máquina de quem usa).
skip='^(linux-vdso|ld-linux|libc\.|libm\.|libdl\.|libpthread\.|librt\.|libutil\.|libresolv\.|libnsl\.)'
ldd tesseract/tesseract | awk '/=> \//{print $3}' | while read -r lib; do
  name="$(basename "$lib")"
  echo "$name" | grep -Eq "$skip" && continue
  cp -L "$lib" "tesseract/lib/$name"
done
patchelf --set-rpath '$ORIGIN/lib' tesseract/tesseract
for lib in tesseract/lib/*.so*; do patchelf --set-rpath '$ORIGIN' "$lib"; done
# Conferência: nenhuma dependência pode ficar «not found» e nada pode vir de /usr/lib (só a glibc).
abs="$(pwd)/tesseract"
missing="$(ldd "$abs/tesseract" | grep 'not found' || true)"
[ -z "$missing" ] || { echo "Dependências faltando:"; echo "$missing" >&2; exit 1; }
outside="$(ldd "$abs/tesseract" | awk '/=> \//{print $3}' | grep -v "^$abs/lib/" | grep -Ev "/(libc|libm|libdl|libpthread|librt|libutil|libresolv|libnsl)\." || true)"
[ -z "$outside" ] || { echo "Ainda usa bibliotecas de fora do pacote:"; echo "$outside" >&2; exit 1; }
tesseract/tesseract --version | head -1
printf 'origem: apt (%s)\ndata: %s\n' "$(dpkg -s tesseract-ocr 2>/dev/null | awk '/^Version/{print $2}')" "$(date -Is)" > tesseract/ORIGEM.txt
# Licenças: o texto «copyright» de cada pacote do apt de onde veio o programa ou uma biblioteca copiada (obrigação de quem redistribui).
mkdir -p tesseract/licenses
for file in "$exe" tesseract/lib/*.so*; do
  src="$file"; [ "$file" = "$exe" ] || src="$(find /usr/lib /lib -name "$(basename "$file")" 2>/dev/null | head -1 || true)"
  [ -n "$src" ] || continue
  pkg="$(dpkg -S "$(readlink -f "$src")" 2>/dev/null | head -1 | cut -d: -f1 || true)"
  [ -n "$pkg" ] || continue
  [ -f "tesseract/licenses/$pkg.copyright" ] || cp -L "/usr/share/doc/$pkg/copyright" "tesseract/licenses/$pkg.copyright" 2>/dev/null || true
done
echo "$(ls tesseract/licenses | wc -l) textos de licença copiados."
du -sh tesseract
