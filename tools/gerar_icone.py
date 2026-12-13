"""Gera o ícone do Arquivo Local (assets/icone/): .ico do Windows e PNGs, a partir de um desenho feito em código.

Uso:  python tools/gerar_icone.py          (reescreve os arquivos de assets/icone/)

O desenho é original: uma chapa laranja (a cor de destaque do app) com uma pilha de folhas (arquivos), a de cima com a
ponta dobrada, e o ponto escuro do nome «arquivo.local». Cada tamanho do .ico é desenhado do zero (os pequenos perdem
detalhes e ganham traço mais grosso), em vez de só reduzir a imagem grande, para continuar legível a 16 px.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
DESTINO = ROOT / 'assets' / 'icone'
TAMANHOS_ICO = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
SUPER = 8                       # supersampling: desenha 8× maior e reduz (bordas suaves)
LARANJA_TOPO = (255, 126, 46)
LARANJA_BASE = (226, 68, 0)
TINTA = (29, 34, 36)
BRANCO = (255, 255, 255)
DOBRA = (255, 214, 184)


def _gradiente(tamanho: int) -> Image.Image:
    faixa = Image.new('RGB', (1, tamanho))
    for y in range(tamanho):
        t = y / max(1, tamanho - 1)
        faixa.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(LARANJA_TOPO, LARANJA_BASE)))
    return faixa.resize((tamanho, tamanho))


def desenhar(tamanho: int) -> Image.Image:
    """Ícone quadrado RGBA com `tamanho` px de lado."""
    n = tamanho * SUPER
    pequeno = tamanho <= 32
    # chapa arredondada com degradê
    chapa = Image.new('L', (n, n), 0)
    ImageDraw.Draw(chapa).rounded_rectangle((0, 0, n - 1, n - 1), radius=round(n * 0.225), fill=255)
    imagem = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    imagem.paste(_gradiente(n), (0, 0), chapa)
    d = ImageDraw.Draw(imagem)

    def p(x: float, y: float) -> tuple[float, float]:
        return (x * n, y * n)

    raio = 0.045 * n
    # folha de trás (só nos tamanhos médios e grandes): sugere uma pilha de arquivos
    if not pequeno:
        atras = Image.new('RGBA', (n, n), (0, 0, 0, 0))
        ImageDraw.Draw(atras).rounded_rectangle((*p(0.20, 0.12), *p(0.66, 0.78)), radius=raio, fill=(255, 255, 255, 140))
        imagem = Image.alpha_composite(imagem, atras)      # mistura de verdade (ImageDraw sobrescreveria o canal alfa)
        d = ImageDraw.Draw(imagem)
    # folha da frente, com a ponta superior direita dobrada
    esquerda, topo, direita, base = 0.27, 0.17, 0.74, 0.84
    dobra = 0.17
    folha = Image.new('L', (n, n), 0)
    fd = ImageDraw.Draw(folha)
    fd.rounded_rectangle((*p(esquerda, topo), *p(direita, base)), radius=raio, fill=255)
    corte = Image.new('L', (n, n), 0)
    ImageDraw.Draw(corte).polygon([p(direita - dobra, topo - 0.01), p(direita + 0.01, topo - 0.01), p(direita + 0.01, topo + dobra)], fill=255)
    folha = ImageChops.subtract(folha, corte)
    imagem.paste(Image.new('RGBA', (n, n), BRANCO + (255,)), (0, 0), folha)
    d.polygon([p(direita - dobra, topo), p(direita - dobra, topo + dobra), p(direita, topo + dobra)], fill=DOBRA + (255,))
    # linhas de texto na folha (somem nos tamanhos pequenos)
    if not pequeno:
        espessura = 0.032 * n
        for i, fim in enumerate((0.60, 0.60, 0.50)):
            y = (0.43 + i * 0.105) * n
            d.rounded_rectangle((0.34 * n, y, fim * n, y + espessura), radius=espessura / 2, fill=LARANJA_BASE + (255,))
    # o ponto de «arquivo.local»: escuro, com anel branco para separar do resto
    cx, cy = (0.715, 0.755) if not pequeno else (0.70, 0.72)
    r = 0.105 if not pequeno else 0.15
    anel = 0.03 if not pequeno else 0.04
    d.ellipse((*p(cx - r - anel, cy - r - anel), *p(cx + r + anel, cy + r + anel)), fill=BRANCO + (255,))
    d.ellipse((*p(cx - r, cy - r), *p(cx + r, cy + r)), fill=TINTA + (255,))
    return imagem.resize((tamanho, tamanho), Image.LANCZOS)


def main() -> int:
    DESTINO.mkdir(parents=True, exist_ok=True)
    por_tamanho = {t: desenhar(t) for t in TAMANHOS_ICO}
    grande = por_tamanho[256]
    # o .ico leva uma imagem própria para cada tamanho (Pillow usa as anexadas quando o tamanho coincide)
    grande.save(DESTINO / 'arquivo-local.ico', format='ICO', sizes=[(t, t) for t in TAMANHOS_ICO],
                append_images=[por_tamanho[t] for t in TAMANHOS_ICO if t != 256])
    desenhar(512).save(DESTINO / 'arquivo-local-512.png')
    grande.save(DESTINO / 'arquivo-local-256.png')
    por_tamanho[64].save(DESTINO / 'arquivo-local-64.png')
    por_tamanho[32].save(DESTINO / 'arquivo-local-32.png')
    por_tamanho[16].save(DESTINO / 'arquivo-local-16.png')
    print(f'Ícones gravados em {DESTINO}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
