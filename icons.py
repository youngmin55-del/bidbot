"""앱 아이콘 생성 (디엘에스건축사사무소 입찰시스템) — GitHub Actions에서 실행
시안 A: 미색 바탕 + 검정 '디엘에스' + 밑줄 + '입찰시스템' + 주황 점"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).parent / "docs"
S = 1024
BG, INK, ACCENT = (246, 244, 240), (17, 17, 17), (232, 93, 40)
NOTO = "/usr/share/fonts/opentype/noto/NotoSansCJK-{}.ttc"   # apt: fonts-noto-cjk


def font(weight, size):
    return ImageFont.truetype(NOTO.format(weight), size, index=1)   # index 1 = 한국어(KR)


def ctext(d, y, text, f, spacing=0):
    w = sum(d.textlength(c, font=f) for c in text) + spacing * (len(text) - 1)
    x = (S - w) / 2
    for c in text:
        d.text((x, y), c, font=f, fill=INK)
        x += d.textlength(c, font=f) + spacing


def draw():
    im = Image.new("RGB", (S, S), BG)
    d = ImageDraw.Draw(im)
    ctext(d, 300, "디엘에스", font("Bold", 230), -6)
    d.line([(312, 640), (712, 640)], fill=INK, width=8)
    ctext(d, 680, "입찰시스템", font("Regular", 96), 10)
    d.ellipse([(760, 190), (820, 250)], fill=ACCENT)
    return im


def main():
    im = draw()
    OUT.mkdir(exist_ok=True)
    for name, size in [("icon-512.png", 512), ("icon-192.png", 192), ("apple-touch-icon.png", 180), ("favicon.png", 48)]:
        im.resize((size, size), Image.LANCZOS).save(OUT / name, optimize=True)
    print("아이콘 생성 완료")


if __name__ == "__main__":
    main()
