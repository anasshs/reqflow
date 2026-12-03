"""Icône de QA Intelligent pour l'installeur et les raccourcis (connecteur/installeur/qa-intelligent.ico).

La marque de l'interface (carré arrondi, dégradé 135° du bleu #2563eb au violet #7c3aed, .qf-logo-marque) avec « QA »
en blanc, lisible jusqu'en 16 px. Aussi une image pour l'assistant d'installation (WizardSmallImageFile, bmp 55×55).

    python connecteur/installeur/icone.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ICI = Path(__file__).resolve().parent
BLEU, VIOLET = (0x25, 0x63, 0xEB), (0x7C, 0x3A, 0xED)
POLICE = Path("C:/Windows/Fonts/segoeuib.ttf")


def marque(cote: int, texte: bool = True) -> Image.Image:
    g = 4 * cote  # dessiné en grand puis réduit : bords lisses
    grad = Image.new("RGB", (g, g))
    px = grad.load()
    for y in range(g):
        for x in range(g):
            t = (x + y) / (2 * (g - 1))  # 135° : du coin haut gauche au coin bas droit
            px[x, y] = tuple(round(a + (b - a) * t) for a, b in zip(BLEU, VIOLET))
    masque = Image.new("L", (g, g), 0)
    ImageDraw.Draw(masque).rounded_rectangle((0, 0, g - 1, g - 1), radius=round(g * 6 / 22), fill=255)
    img = Image.new("RGBA", (g, g), (0, 0, 0, 0))
    img.paste(grad, (0, 0), masque)
    if texte:
        d = ImageDraw.Draw(img)
        f = ImageFont.truetype(str(POLICE), round(g * 0.46)) if POLICE.exists() else ImageFont.load_default()
        b = d.textbbox((0, 0), "QA", font=f)
        d.text(((g - (b[2] - b[0])) / 2 - b[0], (g - (b[3] - b[1])) / 2 - b[1]), "QA", font=f, fill="white")
    return img.resize((cote, cote), Image.LANCZOS)


def main() -> None:
    grande = marque(256)
    grande.save(ICI / "qa-intelligent.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    grande.save(ICI / "qa-intelligent.png")
    fond = Image.new("RGB", (55, 55), "white")
    petite = marque(55)
    fond.paste(petite, (0, 0), petite)
    fond.save(ICI / "assistant-petit.bmp")
    print("Icônes écrites dans", ICI)


if __name__ == "__main__":
    main()
