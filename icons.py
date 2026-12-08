"""앱 아이콘 생성 — GitHub Actions에서 실행 (fonts-noto-cjk 필요)
입찰시스템: 차분한 블루그레이 바탕 + 미색 공고문 일러스트 + 테라코타 도장 + '입찰'
설계공모(docs/compe): 모카 무스 바탕 + 미색 삼각자·연필 일러스트 + '공모'"""
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).parent / "docs"
S = 2048                          # 2배로 그린 뒤 줄여서 선을 부드럽게
CREAM = (240, 238, 233)           # PANTONE 11-4201 Cloud Dancer
SLATE = (78, 100, 117)            # 입찰: 차분한 블루그레이
SLATE_D = (62, 80, 94)
CLAY = (176, 106, 82)
MOCHA = (164, 120, 100)           # PANTONE 17-1230 Mocha Mousse
MOCHA_D = (140, 94, 78)
SAGE = (91, 111, 106)
NOTO = "/usr/share/fonts/opentype/noto/NotoSansCJK-{}.ttc"


def font(weight, size):
    return ImageFont.truetype(NOTO.format(weight), size, index=1)


def k(v):
    return int(v * S / 1024)


def label(d, text, fill):
    f = font("Bold", k(132))
    w = d.textlength(text, font=f)
    d.text(((S - w) / 2, k(770)), text, font=f, fill=fill)


def bid_icon():
    im = Image.new("RGB", (S, S), SLATE)
    d = ImageDraw.Draw(im)
    x0, y0, x1, y1, f = k(298), k(150), k(706), k(690), k(110)
    d.rounded_rectangle([x0 + k(20), y0 + k(20), x1 + k(20), y1 + k(20)], k(40), fill=SLATE_D)   # 그림자
    d.rounded_rectangle([x0, y0, x1, y1], k(40), fill=CREAM)                                      # 공고문
    d.polygon([(x1 - f, y0 - 2), (x1 + 2, y0 - 2), (x1 + 2, y0 + f)], fill=SLATE)                  # 접힌 모서리
    d.polygon([(x1 - f, y0), (x1 - f, y0 + f), (x1, y0 + f)], fill=(214, 209, 200))
    for i, w in enumerate([250, 300, 220, 160]):                                                  # 글줄
        y = k(290 + i * 74)
        d.rounded_rectangle([x0 + k(60), y, x0 + k(60 + w), y + k(26)], k(13), fill=(176, 186, 194))
    cx, cy, r = k(650), k(610), k(118)                                                            # 도장
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=CLAY)
    d.line([(cx - k(52), cy + k(2)), (cx - k(12), cy + k(42)), (cx + k(56), cy - k(40))], fill=CREAM, width=k(26), joint="curve")
    label(d, "입찰", CREAM)
    return im


def compe_icon():
    im = Image.new("RGB", (S, S), MOCHA)
    d = ImageDraw.Draw(im)
    A, B, C = (k(250), k(690)), (k(250), k(170)), (k(770), k(690))                                # 삼각자
    d.polygon([(a + k(18), b + k(18)) for a, b in (A, B, C)], fill=MOCHA_D)
    d.polygon([A, B, C], fill=CREAM)
    d.polygon([(k(338), k(602)), (k(338), k(410)), (k(530), k(602))], fill=MOCHA)
    for i in range(5):                                                                             # 눈금
        y = k(270 + i * 80)
        d.line([(k(250), y), (k(295), y)], fill=(214, 200, 188), width=k(14))
    ang = math.radians(-50)                                                                       # 연필
    ux, uy = math.cos(ang), math.sin(ang)
    px, py = -uy, ux
    ox, oy = k(470), k(700)
    L, W, T = k(440), k(44), k(90)

    def pt(a, b):
        return (ox + ux * a + px * b, oy + uy * a + py * b)
    d.polygon([pt(T, -W), pt(L, -W), pt(L, W), pt(T, W)], fill=SAGE)
    d.polygon([pt(L, -W), pt(L + k(56), -W), pt(L + k(56), W), pt(L, W)], fill=CLAY)
    d.polygon([pt(0, 0), pt(T, -W), pt(T, W)], fill=(232, 214, 190))
    d.polygon([pt(0, 0), pt(k(34), -k(17)), pt(k(34), k(17))], fill=(46, 43, 40))
    label(d, "공모", CREAM)
    return im


def main():
    for out, im in [(OUT, bid_icon()), (OUT / "compe", compe_icon())]:
        out.mkdir(parents=True, exist_ok=True)
        for name, size in [("icon-512.png", 512), ("icon-192.png", 192), ("apple-touch-icon.png", 180), ("favicon.png", 48)]:
            im.resize((size, size), Image.LANCZOS).save(out / name, optimize=True)
    print("아이콘 생성 완료")


if __name__ == "__main__":
    main()
