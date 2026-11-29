"""앱 아이콘 생성 — GitHub Actions에서 실행
입찰시스템: 미색 바탕 + 검정 '디엘에스' + 밑줄 + '입찰시스템' + 주황 점
설계공모(docs/compe): 짙은 청록 바탕 + 미색 '디엘에스' + 밑줄 + '설계공모' + 주황 점"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).parent / "docs"
S = 1024
BG, INK, ACCENT = (246, 244, 240), (17, 17, 17), (232, 93, 40)
TEAL = (31, 78, 90)
NOTO = "/usr/share/fonts/opentype/noto/NotoSansCJK-{}.ttc"   # apt: fonts-noto-cjk


def font(weight, size):
    return ImageFont.truetype(NOTO.format(weight), size, index=1)   # index 1 = 한국어(KR)


def ctext(d, y, text, f, spacing=0, fill=INK):
    w = sum(d.textlength(c, font=f) for c in text) + spacing * (len(text) - 1)
    x = (S - w) / 2
    for c in text:
        d.text((x, y), c, font=f, fill=fill)
        x += d.textlength(c, font=f) + spacing


def draw(sub="입찰시스템", bg=BG, ink=INK):
    im = Image.new("RGB", (S, S), bg)
    d = ImageDraw.Draw(im)
    ctext(d, 300, "디엘에스", font("Bold", 230), -6, ink)
    d.line([(312, 640), (712, 640)], fill=ink, width=8)
    ctext(d, 680, sub, font("Regular", 96), 10, ink)
    d.ellipse([(760, 190), (820, 250)], fill=ACCENT)
    return im


def main():
    for out, im in [(OUT, draw()), (OUT / "compe", draw("설계공모", TEAL, BG))]:
        out.mkdir(parents=True, exist_ok=True)
        for name, size in [("icon-512.png", 512), ("icon-192.png", 192), ("apple-touch-icon.png", 180), ("favicon.png", 48)]:
            im.resize((size, size), Image.LANCZOS).save(out / name, optimize=True)
    print("아이콘 생성 완료")


if __name__ == "__main__":
    main()
