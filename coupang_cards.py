#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
coupang_cards.py — 커피 아티클 본문에 쿠팡 파트너스 상품 카드 자동 주입 (재실행 안전 · 멱등)

왜 이 파일이 생겼나 (2026-12-01)
--------------------------------
sense1(coffee.ephseed.com) 아티클 213편에는 쿠팡 링크가 하나도 없었다.
홈 등 주요 7개 페이지에는 위젯이 있지만, 검색으로 들어오는 독자가 읽는
아티클 본문 안에는 수익 연결점이 비어 있었다. 그래서 글 주제에 맞는
상품 카드를 본문 하단(관련 글 카드 바로 위)에 넣는다.

사용법
------
    python3 coupang_cards.py --check      # 무엇이 어떤 카드로 붙는지 표만 출력 (파일 수정 없음)
    python3 coupang_cards.py --dry-run    # 삽입 예정 내용까지 미리보기 (파일 수정 없음)
    python3 coupang_cards.py              # 색인된 글(sitemap 수록)에만 카드 삽입
    python3 coupang_cards.py --all        # 색인 여부와 관계없이 전체 아티클
    python3 coupang_cards.py --files a.html b.html
    python3 coupang_cards.py --force      # 이미 카드가 있는 글도 다시 계산해 교체

update_knowledge.py 가 새 글 발행 때 자동으로 호출한다(내부 링크 뒤 단계).

규칙
----
- 멱등: <!-- COUPANG-CARD:BEGIN --> ~ <!-- COUPANG-CARD:END --> 마커가 있는 글은 건드리지 않는다.
- 삽입 위치: <!-- RELATED:BEGIN --> 바로 앞. 본문 정리 박스 다음, 관련 글 카드 위.
  internal_links.py 가 관련 글 블록을 다시 만들어도 카드는 그 위에 남는다.
- 매칭은 knowledge-data.js 의 category 가 아니라 **제목·본문 키워드**로 한다.
  (category 가 실제 내용과 어긋난 글이 있어서)
- H그룹(트렌드·시장·커피 상식)은 신뢰도 보호를 위해 카드를 넣지 않는다.
- 가격은 카드에 넣지 않는다. 변동 시 오표기 위험이 커서 상품ID·링크만 둔다.
- 상품 데이터(이미지 URL·파트너스 링크)는 coupang-products.json 에서만 읽는다.
  API Secret Key 는 이 저장소에 두지 않는다.
"""

import os
import sys
import re
import json
import glob
import html as htmllib
import argparse

ROOT = os.path.dirname(os.path.abspath(__file__))
PRODUCTS_PATH = os.path.join(ROOT, "coupang-products.json")
SITEMAP_PATH = os.path.join(ROOT, "sitemap.xml")
SITE = "https://coffee.ephseed.com"

BEGIN = "<!-- COUPANG-CARD:BEGIN -->"
END = "<!-- COUPANG-CARD:END -->"
RELATED_BEGIN = "<!-- RELATED:BEGIN -->"

# 카드를 넣지 않는 주제 그룹 (트렌드·시장·커피 상식)
SKIP_GROUP = "H"

# ── 주제 그룹 판별 ───────────────────────────────────────────────
# (그룹, [(키워드, 가중치), ...])  점수 = 제목*3 + 본문*1, 최고점 그룹 채택
GROUP_RULES = [
    ("H", [  # 트렌드·시장·커피 상식 — 카드 없음
        ("소비량", 6), ("소비 순위", 5), ("1인당", 4), ("시장", 5),
        ("글로벌", 5), ("전 세계", 4), ("세계", 2), ("트렌드", 4),
        ("커핑 하는법", 8), ("커핑하는법", 8), ("채점표", 5), ("스푼", 2),
        ("플레이버 휠", 8), ("카페인 함량", 6), ("업계", 2), ("소비자", 2),
        ("2026년", 3), ("2025년", 3), ("통계", 2), ("전망", 2),
    ]),
    ("F", [  # 바리스타 자격증
        ("자격증", 5), ("필기", 4), ("실기", 4), ("1급", 4), ("2급", 4),
        ("SCA", 2), ("합격", 3), ("배점", 2), ("응시", 3), ("시험", 2),
    ]),
    ("G", [  # 카페 창업·운영
        ("창업", 4), ("원가", 3), ("폐업", 4), ("마진", 3), ("인건비", 3),
        ("메뉴판", 3), ("가격 심리", 4), ("휴게음식점", 5), ("일반음식점", 5),
        ("위생교육", 5), ("영업신고", 4), ("사업자", 2), ("세무", 3),
        ("운영", 2), ("매출", 2), ("수익 구조", 4),
    ]),
    ("E", [  # 라떼아트·우유 스티밍
        ("라떼아트", 6), ("스티밍", 6), ("스팀", 5), ("마이크로폼", 6),
        ("피처", 5), ("우유 거품", 5), ("로제타", 6), ("튤립", 5),
        ("하트", 2), ("우유", 4), ("오트", 4), ("락토프리", 5),
        ("거품", 3), ("라떼 재료", 6),
    ]),
    ("D", [  # 에스프레소 음료·카페 메뉴
        ("카페라떼", 6), ("카푸치노", 6), ("플랫화이트", 7), ("마키아토", 7),
        ("코르타도", 7), ("롱블랙", 7), ("아인슈페너", 7), ("아포가토", 7),
        ("리스트레토", 7), ("리스트레또", 7), ("룽고", 7), ("비엔나커피", 5),
        ("아이스 라떼", 9), ("아이스 아메리카노", 9), ("음료", 1),
    ]),
    ("A", [  # 품종·가공·산지·등급
        ("게이샤", 5), ("아라비카", 4), ("로부스타", 4), ("품종", 4),
        ("내추럴", 4), ("워시드", 4), ("허니 프로세스", 5), ("무산소", 4),
        ("가공", 3), ("산지", 4), ("테루아르", 5), ("고도", 3), ("해발", 3),
        ("등급", 4), ("예가체프", 5), ("케냐", 4), ("과테말라", 4),
        ("수프리모", 5), ("만델링", 5), ("산토스", 4), ("블루마운틴", 5),
        ("피베리", 5), ("결점두", 4), ("싱글 오리진", 1), ("커핑", 2),
        ("에티오피아", 3), ("콜롬비아", 2), ("브라질", 2),
    ]),
    ("B", [  # 로스팅·원두 과학
        ("로스팅", 4), ("배전도", 4), ("배전", 3), ("약배전", 4), ("강배전", 4),
        ("디가싱", 5), ("디개싱", 5), ("숙성", 3), ("산미", 4), ("블렌드", 3),
        ("원두 보관", 5), ("보관", 4), ("디카페인", 5), ("카페인", 2),
        ("크랙", 3), ("마이야르", 3), ("DTR", 3), ("원두", 1),
    ]),
    ("C", [  # 추출 기법·장비
        ("핸드드립", 5), ("푸어오버", 5), ("드리퍼", 5), ("드립포트", 5),
        ("드립백", 5), ("케멕스", 5), ("클레버", 5), ("사이폰", 5),
        ("사이펀", 5), ("모카포트", 5), ("에어로프레스", 5), ("프렌치프레스", 5),
        ("에스프레소", 2), ("샷", 2), ("비율", 3), ("TDS", 4), ("수율", 3),
        ("분쇄", 3), ("그라인더", 4), ("핸드밀", 5), ("탬핑", 5), ("탬퍼", 5),
        ("도징", 5), ("WDT", 4), ("채널링", 4), ("바스켓", 3), ("크레마", 3),
        ("프리인퓨전", 4), ("물 경도", 4), ("경도", 2), ("추출", 2),
        ("머신", 3), ("석회", 4), ("디스케일링", 5), ("예열", 3), ("압력", 2),
        ("포터필터", 3), ("종이필터", 4), ("여과지", 4),
    ]),
]

# ── 그룹 안에서 상품 고르기 ──────────────────────────────────────
# (상품키, [키워드...]) 위에서부터 먼저 맞는 것 채택, 없으면 default
GROUP_DEFAULT = {
    "A": "bean_geisha",
    "B": "bean_blend",
    "C": "dripper_set",
    "D": "cup",
    "E": "pitcher",
    "F": "book_exam",
    "G": "book_startup",
}
PRODUCT_SCORES = {
    "A": {"bean_geisha": {"산지": 2, "게이샤": 3, "품종": 2}},
    "B": {
        "decaf": {"디카페인": 8, "카페인": 4},
        "keeper": {"보관": 6, "디가싱": 8, "디개싱": 8, "숙성": 4, "크랙": 4, "밀폐": 4},
        "bean_blend": {"블렌드": 6, "배전": 5, "산미": 5, "원두": 2, "아메리카노": 4, "로스팅": 2},
    },
    "C": {
        "handmill": {"그라인더": 7, "핸드밀": 7, "코니컬": 7, "플랫버": 7, "분쇄도": 3, "분쇄": 4},
        "temper": {"탬핑": 8, "탬퍼": 8, "템퍼": 8, "템핑": 8, "도징": 8, "WDT": 8, "채널링": 6,
                   "바스켓": 6, "포터필터": 4},
        "scale": {"TDS": 8, "수율": 6, "비율": 6, "샷": 5, "저울": 8, "크레마": 4,
                  "추출 변수": 6, "경도": 4, "물": 2},
        "dripper_set": {"드리퍼": 7, "드립백": 8, "케멕스": 8, "클레버": 8, "사이폰": 8,
                        "사이펀": 8, "모카포트": 8, "에어로프레스": 8, "드립포트": 8,
                        "핸드드립": 5, "예열": 3, "석회": 4, "머신": 3, "여과지": 3, "물": 1},
    },
    "D": {"cup": {"잔": 2}},
    "E": {"pitcher": {"피처": 3, "우유": 1}},
    "F": {"book_exam": {"필기": 2}},
    "G": {"book_startup": {"창업": 2}},
}

# 검토 후 수동 지정 — 파일명: (그룹, 상품키 또는 None, 사유)
# 키워드 점수로는 경계선에 걸리는 글만 손으로 고정한다. 사유를 남길 것.
MANUAL = {
    # 주제상 가장 가까운 상품으로 손수 지정 (키워드 점수가 두 상품 사이에서 갈리는 글)
    "coffee-article-2026-11-03.html": "scale",   # 「샷 시간 몇 초가 적당」 — 주제는 샷 시간·비율, 분쇄도는 조절 수단
    "coffee-article-2026-11-23.html": "temper",  # 「가압 바스켓 뜻」 — 바스켓·크레마는 에스프레소 도구 쪽
}
MANUAL_GROUP = {
    # 승인된 분류(B) 유지 — "싱글오리진 블렌드", "콜드브루 보관기간"은
    # 제목 키워드만으로는 A·C와 경합한다(산지·추출 용어가 본문에 많음).
    "coffee-article-2026-11-02.html": "B",  # 싱글오리진 블렌드 뭐가 다를까
    "coffee-article-2026-11-14.html": "B",  # 콜드브루 보관기간
    "coffee-article-2026-11-29.html": "D",  # 아이스 라떼 비율 — 제목의 "아이스 라떼"가 음료
}

CARD_CSS = """.cp-card-wrap{margin:36px 0 0;padding:0}
.cp-card{display:flex;gap:16px;align-items:center;background:#fff;border:1px solid #e8d8c8;border-left:4px solid #c8860a;border-radius:10px;padding:14px 16px;text-decoration:none;color:inherit;transition:box-shadow .2s,transform .2s}
.cp-card:hover{box-shadow:0 6px 20px rgba(107,58,42,.13);transform:translateY(-2px)}
.cp-card .cp-img{width:96px;height:96px;object-fit:cover;border-radius:8px;background:#f4ece4;flex:0 0 96px}
.cp-body{display:block;min-width:0}
.cp-label{display:block;font-size:10.5px;font-weight:900;letter-spacing:.06em;color:#c8860a;margin-bottom:4px}
.cp-name{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-size:14.5px;font-weight:700;line-height:1.4;color:#2c1810;margin-bottom:5px}
.cp-desc{display:block;font-size:12.5px;color:#6b5a50;line-height:1.55;margin-bottom:7px}
.cp-cta{display:inline-block;font-size:12px;font-weight:900;color:#fff;background:#2c1810;padding:4px 12px;border-radius:20px}
.cp-disc{margin:8px 0 0;font-size:11px;line-height:1.5;color:#a08070}
@media (max-width:520px){.cp-card{flex-direction:column;align-items:flex-start}.cp-card .cp-img{width:72px;height:72px}}
"""


def load_products():
    with open(PRODUCTS_PATH, encoding="utf-8") as f:
        return json.load(f)


def article_text(path):
    """제목과 본문 텍스트를 뽑는다 (태그·스크립트 제거)."""
    with open(path, encoding="utf-8") as f:
        src = f.read()
    m = re.search(r"<h1[^>]*>(.*?)</h1>", src, re.S | re.I)
    h1 = strip_tags(m.group(1)) if m else ""
    m = re.search(r"<title>(.*?)</title>", src, re.S | re.I)
    title = strip_tags(m.group(1)).split("|")[0].strip() if m else ""
    body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", src, flags=re.S | re.I)
    body = strip_tags(body)
    head = (title + " " + h1).strip()
    return head, body


def strip_tags(s):
    s = re.sub(r"<[^>]+>", " ", s)
    return htmllib.unescape(re.sub(r"\s+", " ", s)).strip()


# 제목에 이 표현이 있으면 트렌드·시장·상식 기사(H)로 본다 — 카드 제외
TITLE_H = re.compile(r"트렌드|시장|글로벌|전 세계|소비량|플레이버 휠|카페인 함량 비교|커핑 하는법|커핑하는법|정체")


def pick_group(head, body):
    best, best_score = None, 0
    if TITLE_H.search(head):
        return "H", 0
    for grp, rules in GROUP_RULES:
        score = 0
        for kw, w in rules:
            if kw in head:
                score += w * 3
            if kw in body:
                score += w
        if score > best_score:
            best, best_score = grp, score
    return best, best_score


def score_products(grp, text, base=1):
    """그룹 안 상품별 점수. 근거 키워드도 함께 돌려준다."""
    out = {}
    for key, kws in PRODUCT_SCORES.get(grp, {}).items():
        s, hits = 0, []
        for kw, w in kws.items():
            if kw in text:
                s += w * base
                hits.append(kw)
        if s:
            out[key] = (s, "/".join(hits))
    return out


def pick_product(grp, filename, head, body):
    if filename in MANUAL:
        return MANUAL[filename], "수동 지정"
    # 제목에서 잡히면 제목 우선, 없으면 본문까지
    for text, base, where in ((head, 3, "제목"), (head + " " + body, 1, "본문")):
        scored = score_products(grp, text, base=base)
        if scored:
            key = max(scored, key=lambda k: scored[k][0])
            return key, "%s:%s" % (where, scored[key][1])
    return GROUP_DEFAULT.get(grp), "기본값"


def build_block(prod, data):
    name = htmllib.escape(prod["name"], quote=True)
    url = htmllib.escape(prod["url"], quote=True)
    img = htmllib.escape(prod["img"], quote=True)
    label = htmllib.escape(prod["label"])
    desc = htmllib.escape(prod["desc"])
    disclosure = data["disclosure"] + " " + data["note_price"]
    return (
        f"{BEGIN}\n"
        f"<style>\n{CARD_CSS}</style>\n"
        f'<div class="cp-card-wrap">\n'
        f'  <a class="cp-card" href="{url}" target="_blank" rel="nofollow sponsored noopener">\n'
        f'    <img class="cp-img" src="{img}" alt="{name}" width="96" height="96" loading="lazy">\n'
        f'    <span class="cp-body">\n'
        f'      <span class="cp-label">{label}</span>\n'
        f'      <span class="cp-name">{name}</span>\n'
        f'      <span class="cp-desc">{desc}</span>\n'
        f'      <span class="cp-cta">쿠팡에서 보기 &rarr;</span>\n'
        f'    </span>\n'
        f'  </a>\n'
        f'  <p class="cp-disc">{disclosure}</p>\n'
        f'</div>\n'
        f"{END}\n"
    )


def indexed_files():
    """sitemap.xml 에 실린 커피 아티클 = 색인 대상."""
    if not os.path.exists(SITEMAP_PATH):
        return set()
    with open(SITEMAP_PATH, encoding="utf-8") as f:
        sm = f.read()
    return {os.path.basename(u.split("/")[-1]) + ".html"
            for u in re.findall(r"<loc>([^<]+)</loc>", sm)
            if "coffee-article-" in u}


def inject(src, block):
    """삽입 위치를 찾아 카드 블록을 넣는다. (반환: 새 문서, 사용한 앵커 / None, None)"""
    if BEGIN in src:
        return None, None
    for anchor in (RELATED_BEGIN, '<div class="tags"', "</div><!-- /article-body -->", "</body>"):
        i = src.find(anchor)
        if i != -1:
            return src[:i] + block + "\n" + src[i:], anchor
    return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="표만 출력 (수정 없음)")
    ap.add_argument("--dry-run", action="store_true", help="삽입 예정 미리보기 (수정 없음)")
    ap.add_argument("--all", action="store_true", help="색인 여부와 관계없이 전체 아티클")
    ap.add_argument("--files", nargs="*", default=None, help="지정한 파일만")
    ap.add_argument("--force", action="store_true", help="카드가 있어도 교체")
    args = ap.parse_args()

    data = load_products()
    products = data["products"]

    if args.files:
        paths = [os.path.join(ROOT, f) if not os.path.isabs(f) else f for f in args.files]
    else:
        paths = sorted(glob.glob(os.path.join(ROOT, "coffee-article-*.html")))

    idx = indexed_files()
    rows, inserted, skipped, errors = [], 0, 0, []

    for path in paths:
        fname = os.path.basename(path)
        if not args.all and not args.files and fname not in idx:
            continue
        head, body = article_text(path)
        grp, score = pick_group(head, body)
        if fname in MANUAL_GROUP:
            grp, score = MANUAL_GROUP[fname], score
        key, why = pick_product(grp, fname, head, body) if grp else (None, "no-group")

        if grp == SKIP_GROUP:
            rows.append((fname, grp, score, "-", "H그룹 제외"))
            skipped += 1
            continue
        if not key or key not in products:
            rows.append((fname, grp or "-", score, "-", "상품 없음"))
            skipped += 1
            continue

        rows.append((fname, grp, score, key, why))
        prod = products[key]
        block = build_block(prod, data)

        with open(path, encoding="utf-8") as f:
            src = f.read()

        if BEGIN in src:
            if not args.force:
                skipped += 1
                continue
            src = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END) + r"\n?", "", src, flags=re.S)

        new, anchor = inject(src, block)
        if new is None:
            errors.append((fname, "앵커 없음"))
            continue

        # 삽입 후 자체 점검: 카드 1개, div 균형, 링크 파트너스 ID
        if new.count(BEGIN) != 1 or new.count(END) != 1:
            errors.append((fname, "마커 개수 이상"))
            continue
        if new.count("<div") - new.count("</div>") != src.count("<div") - src.count("</div>"):
            errors.append((fname, "div 균형 깨짐"))
            continue
        if "lptag=AF4166987" not in new:
            errors.append((fname, "파트너스 링크 없음"))
            continue

        if args.check or args.dry_run:
            inserted += 1
            continue

        with open(path, "w", encoding="utf-8") as f:
            f.write(new)
        inserted += 1

    print("파일                                그룹 점수 상품              근거")
    print("-" * 92)
    for fname, grp, score, key, why in rows:
        print(f"{fname:<35} {grp:<4} {score:>4}  {key:<17} {why}")

    if args.dry_run and rows:
        fname, grp, score, key, why = rows[0]
        print("\n[미리보기] %s → %s\n" % (fname, key))
        print(build_block(products[key], data))

    print("\n대상: %d편 / 카드 %s: %d편 / 건너뜀: %d편 / 오류: %d편"
          % (len(rows), "예정" if (args.check or args.dry_run) else "삽입", inserted, skipped, len(errors)))
    for fname, msg in errors:
        print("  [ERR] %s — %s" % (fname, msg))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
