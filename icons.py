"""앱 아이콘 생성 (디엘에스건축사사무소 입찰시스템) — GitHub Actions에서 실행"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).parent / "docs"
S = 1024
TOP, BOT = (20, 44, 82), (22, 112, 118)       # 남색 → 청록
ACCENT = (242, 140, 56)                        # 앱 강조색(주황)
FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "C:/Windows/Fonts/segoeuib.ttf", "/System/Library/Fonts/Helvetica.ttc"]


def font(size):
    for f in FONTS:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def draw():
    im = Image.new("RGB", (S, S))
    px = im.load()
    for y in range(S):                         # 대각선 그라데이션
        for x in range(S):
            t = (x * 0.35 + y * 0.65) / S
            px[x, y] = tuple(int(a + (b - a) * t) for a, b in zip(TOP, BOT))
    d = ImageDraw.Draw(im, "RGBA")
    for i in range(0, S, 64):                  # 은은한 도면 격자
        d.line([(i, 0), (i, S)], fill=(255, 255, 255, 14), width=2)
        d.line([(0, i), (S, i)], fill=(255, 255, 255, 14), width=2)
    # 건물 입면(박공지붕 + 기둥 + 창)
    w = 18
    roof = [(262, 470), (512, 250), (762, 470)]
    d.line(roof, fill="white", width=w, joint="curve")
    d.line([(312, 432), (312, 600)], fill="white", width=w)
    d.line([(712, 432), (712, 600)], fill="white", width=w)
    d.line([(232, 600), (792, 600)], fill="white", width=w)
    d.rectangle([(470, 470), (554, 600)], outline="white", width=12)
    d.line([(392, 470), (392, 520)], fill=(255, 255, 255, 170), width=10)
    d.line([(632, 470), (632, 520)], fill=(255, 255, 255, 170), width=10)
    # 강조 점(새 공고 알림)
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([(706, 214), (818, 326)], fill=ACCENT + (150,))
    im.paste(glow.filter(ImageFilter.GaussianBlur(18)), (0, 0), glow.filter(ImageFilter.GaussianBlur(18)))
    d.ellipse([(724, 232), (800, 308)], fill=ACCENT)
    # DLS 워드마크
    f = font(200)
    text = "DLS"
    tw = d.textlength(text, font=f) + 2 * 28
    x = (S - tw) / 2
    for ch in text:
        d.text((x, 650), ch, font=f, fill="white")
        x += d.textlength(ch, font=f) + 28
    d.line([(392, 900), (632, 900)], fill=ACCENT, width=10)
    return im


def main():
    im = draw()
    OUT.mkdir(exist_ok=True)
    for name, size in [("icon-512.png", 512), ("icon-192.png", 192), ("apple-touch-icon.png", 180), ("favicon.png", 48)]:
        im.resize((size, size), Image.LANCZOS).save(OUT / name, optimize=True)
    print("아이콘 생성 완료")


if __name__ == "__main__":
    main()
