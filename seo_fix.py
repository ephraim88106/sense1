#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sense1 SEO 정비 스크립트 (재실행 안전)

하는 일
  1) 모든 *.html 의 <head> 에 SEO 메타를 주입 (canonical / description / og / twitter / GA / JSON-LD)
  2) sitemap.xml 을 실제 파일 목록 기준으로 재생성
  3) robots.txt 의 Sitemap 경로 교정

주의
  - Cloudflare Pages 가 .html 확장자를 자동으로 제거하므로 모든 URL은 **확장자 없는 절대경로**로 만든다.
    (.html 로 두면 308 리다이렉트가 발생해 색인에 불리하다)
  - 주입 블록은 <!-- SEO:BEGIN --> ~ <!-- SEO:END --> 로 감싸므로 재실행하면 깔끔히 교체된다.

사용:  python3 seo_fix.py
"""

import os, re, glob, json, html, datetime
from urllib.parse import quote

ROOT = os.path.dirname(os.path.abspath(__file__))
# 2026-08-03: pages.dev → 커스텀 도메인으로 전환.
# Search Console 실측 — 같은 날 제출한 사이트맵 중 커스텀 도메인만 즉시 "성공"으로
# 읽혔고(sangsang.ephseed.com: 252페이지 발견), pages.dev 는 "가져올 수 없음" 상태로
# 한 번도 크롤링되지 않았다. 사이트맵 파일 자체는 양쪽 다 정상이었다.
# *.pages.dev 는 누구나 무료로 서브도메인을 만드는 공용 호스트라 신뢰도가 0에서 시작한다.
# 기존 pages.dev 주소도 계속 서비스되지만 canonical 이 아래 도메인을 가리키므로
# 구글은 두 주소를 하나로 합쳐 평가한다.
SITE = "https://coffee.ephseed.com"
GA_ID = "G-L6H7ZKF5GE"
SITE_NAME = "KCA 바리스타 포털"
OG_IMAGE = SITE + "/assets/og-default.png"
# 네이버 서치어드바이저 HTML 태그 방식 content 값 (웹마스터도구에서 발급)
# coffee.ephseed.com 용 (2026-08-03 발급).
# 주의: 이 값이 비어 있으면 seo_fix.py 실행 시마다 소유확인 태그를 지워버린다.
NAVER_VERIFY = "0d44ca9b47a5e8f1d584a6f516ad1b3cf4a82faa"
TODAY = datetime.date.today().isoformat()

# 2026-12-03: 운영자(사업자) 표기 — ephseed.com·expectant.ephseed.com 에 이미 공개된 값만 쓴다.
BIZ = {
    "name": "에브라임 시드(Ephraim Seed)",
    "ceo": "김남호",
    "reg": "359-05-03748",
    "addr": "인천광역시 연수구 아카데미로 446",
    "tel": "010-5944-0714",
    "mail": "ephraimseed88@gmail.com",
}

# 2026-12-03: 지식 글 본문은 knowledge-article.html 한 파일이 ?id=N 으로 그린다.
#   정적 canonical(/knowledge-article)은 8단어 빈 템플릿을 정본으로 만들어
#   모든 지식 글을 그 템플릿의 중복으로 처리하게 했다.
#   → 이 파일에는 canonical·og:url 을 정적으로 넣지 않고,
#     페이지 스크립트가 글별 자기 URL 로 넣는다.
DYNAMIC_PAGES = {"knowledge-article.html"}
NO_SITEMAP    = {"knowledge-article.html"}   # 껍데기라 사이트맵에서 뺀다

# robots.txt 에서 차단 중인 문서 + 사이트맵에 넣지 않을 것
EXCLUDE = {"kca.html", "404.html"}
# 검색엔진 소유확인용 파일 — 색인 대상이 아니므로 사이트맵/메타 주입에서 제외
EXCLUDE |= {f for f in os.listdir(ROOT) if re.match(r"^(naver|google)[0-9a-f]{8,}\.html$", f)}

BEGIN, END = "<!-- SEO:BEGIN -->", "<!-- SEO:END -->"


def clean_url(fname):
    """coffee-article-2026-07-25.html -> https://sense1.pages.dev/coffee-article-2026-07-25"""
    if fname == "index.html":
        return SITE + "/"
    # 사이트맵/캐노니컬은 URL 인코딩된 형태여야 한다 (한글 파일명 대응)
    return SITE + "/" + quote(fname[:-len(".html")], safe="-_./~")


def strip_tags(s):
    s = re.sub(r"<script.*?</script>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<style.*?</style>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def head_of(src):
    m = re.search(r"<head[^>]*>(.*?)</head>", src, flags=re.S | re.I)
    return m.group(1) if m else ""


def get_title(src):
    m = re.search(r"<title[^>]*>(.*?)</title>", src, flags=re.S | re.I)
    return strip_tags(m.group(1)) if m else SITE_NAME


def get_description(src):
    """기존 description 이 있으면 존중, 없으면 본문 첫 문단에서 생성"""
    h = head_of(src)
    m = re.search(r'<meta\s+name=["\']description["\']\s+content=["\'](.*?)["\']', h, flags=re.S | re.I)
    if m and m.group(1).strip():
        return strip_tags(m.group(1))[:300]

    body = re.sub(r"<head.*?</head>", " ", src, flags=re.S | re.I)
    for para in re.findall(r"<p[^>]*>(.*?)</p>", body, flags=re.S | re.I):
        t = strip_tags(para)
        if len(t) >= 30:
            return (t[:157] + "…") if len(t) > 158 else t
    # 문단이 없으면 h1/h2 로 대체
    for tag in ("h1", "h2"):
        m = re.search(r"<%s[^>]*>(.*?)</%s>" % (tag, tag), body, flags=re.S | re.I)
        if m:
            t = strip_tags(m.group(1))
            if t:
                return t[:158]
    return get_title(src)[:158]


def lastmod_of(fname):
    m = re.search(r"(\d{4}-\d{2}-\d{2})", fname)
    if m:
        try:
            datetime.date.fromisoformat(m.group(1))
            return m.group(1)
        except ValueError:
            pass
    return TODAY


def is_article(fname):
    return fname.startswith("coffee-article-") or "주식보고서" in fname


def esc(s):
    return html.escape(s, quote=True)



# --- 2026-09-07 색인정리: .noindex 목록 기반 robots 제어 -------------------
def _noindex_set():
    p = os.path.join(ROOT, ".noindex")
    s = set()
    try:
        for line in open(p, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#"):
                s.add(line)
    except Exception:
        pass
    return s

NOINDEX = _noindex_set()

def is_noindex(rel):
    return rel.replace(os.sep, "/") in NOINDEX
# --------------------------------------------------------------------------

def build_block(fname, src):
    title = get_title(src)
    desc = get_description(src)
    url = clean_url(fname)
    h = head_of(src)

    parts = [BEGIN]

    # 2026-08-03: 이 함수의 인자는 fname 인데 rel 을 참조하고 있었다.
    # NAVER_VERIFY 가 빈 문자열이면 단축 평가로 rel 이 평가되지 않아 드러나지 않던
    # 잠복 버그다. 값을 채우는 순간 NameError 로 seo_fix.py 전체가 죽는다.
    if NAVER_VERIFY and fname == "index.html":
        parts.append('<meta name="naver-site-verification" content="%s">' % NAVER_VERIFY)

    # description — 기존에 없을 때만 새로 넣는다
    if not re.search(r'<meta\s+name=["\']description["\']', h, flags=re.I):
        parts.append('<meta name="description" content="%s">' % esc(desc))

    parts += [
        # 2026-09-12: 파비콘. 없으면 구글 검색결과에 회색 기본 아이콘이 뜬다.
        # data: URI 는 안 된다 — 구글 파비콘 크롤러는 크롤 가능한 URL 을 요구한다.
        '<link rel="icon" href="/favicon.ico" sizes="any">',
        '<link rel="icon" href="/favicon-48.png" type="image/png" sizes="48x48">',
        '<link rel="apple-touch-icon" href="/apple-touch-icon.png">',
    ]
    if fname not in DYNAMIC_PAGES:
        parts.append('<link rel="canonical" href="%s">' % url)
    parts += [
        '<meta name="robots" content="%s">' % (
            'noindex,follow' if is_noindex(fname)
            else 'index, follow, max-image-preview:large, max-snippet:-1'),
        '<meta property="og:type" content="%s">' % ("article" if is_article(fname) else "website"),
        '<meta property="og:site_name" content="%s">' % esc(SITE_NAME),
        '<meta property="og:title" content="%s">' % esc(title),
        '<meta property="og:description" content="%s">' % esc(desc),
    ]
    if fname not in DYNAMIC_PAGES:
        parts.append('<meta property="og:url" content="%s">' % url)
    parts += [
        '<meta property="og:locale" content="ko_KR">',
        '<meta property="og:image" content="%s">' % OG_IMAGE,
        '<meta property="og:image:width" content="1200">',
        '<meta property="og:image:height" content="630">',
        '<meta name="twitter:card" content="summary_large_image">',
        '<meta name="twitter:image" content="%s">' % OG_IMAGE,
    ]

    if is_article(fname):
        d = lastmod_of(fname)
        parts += ['<meta property="article:published_time" content="%sT09:00:00+09:00">' % d,
                  '<meta property="article:modified_time" content="%sT09:00:00+09:00">' % d]

    # Google Analytics — 없을 때만
    if GA_ID not in src:
        parts.append(
            '<script async src="https://www.googletagmanager.com/gtag/js?id=%s"></script>'
            '<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}'
            'gtag("js",new Date());gtag("config","%s");</script>' % (GA_ID, GA_ID))

    # 구조화 데이터 — 없을 때만
    if "application/ld+json" not in h:
        org = {"@type": "Organization", "@id": SITE + "/#organization",
               "name": SITE_NAME, "url": SITE + "/"}
        node = {
            "@type": "Article" if is_article(fname) else "WebPage",
            "@id": url + "#page", "url": url,
            "headline" if is_article(fname) else "name": title,
            "description": desc, "inLanguage": "ko-KR",
            "image": OG_IMAGE,
            "isPartOf": {"@id": SITE + "/#website"},
        }
        if is_article(fname):
            d = lastmod_of(fname)
            node.update({"datePublished": d, "dateModified": d,
                         "author": {"@id": SITE + "/#organization"},
                         "publisher": {"@id": SITE + "/#organization"}})
        site = {"@type": "WebSite", "@id": SITE + "/#website", "url": SITE + "/",
                "name": SITE_NAME, "inLanguage": "ko-KR",
                "publisher": {"@id": SITE + "/#organization"}}
        graph = {"@context": "https://schema.org", "@graph": [org, site, node]}
        parts.append('<script type="application/ld+json">%s</script>'
                     % json.dumps(graph, ensure_ascii=False))

    parts.append(END)
    return "\n".join(parts)


def fix_file(path):
    fname = os.path.basename(path)
    with open(path, encoding="utf-8") as f:
        src = f.read()

    if "</head>" not in src.lower():
        return "head없음"

    # 죽은 도메인(kca-portal.com) URL 교정 — 이메일 주소는 건드리지 않는다
    src = src.replace("https://kca-portal.com", SITE).replace("http://kca-portal.com", SITE)

    # 이전 실행 블록 제거 — 앞뒤 공백까지 흡수해야 재실행 시 빈 줄이 쌓이지 않는다
    src = re.sub(r"[ \t]*\n?" + re.escape(BEGIN) + r".*?" + re.escape(END) + r"[ \t]*\n?",
                 "", src, flags=re.S)
    # 우리가 관리하는 태그 중 중복될 수 있는 것 제거 (head 안에서만)
    def clean_head(m):
        h = m.group(0)
        h = re.sub(r'[ \t]*<link[^>]+rel=["\']canonical["\'][^>]*>[ \t]*\n?', "", h, flags=re.I)
        h = re.sub(r'[ \t]*<meta[^>]+property=["\']og:[^"\']*["\'][^>]*>[ \t]*\n?', "", h, flags=re.I)
        h = re.sub(r'[ \t]*<meta[^>]+name=["\']twitter:[^"\']*["\'][^>]*>[ \t]*\n?', "", h, flags=re.I)
        h = re.sub(r"\n{3,}", "\n\n", h)          # 빈 줄 누적 방지
        h = re.sub(r"[ \t\n]*</head>", "\n</head>", h, flags=re.I)
        return h
    src = re.sub(r"<head[^>]*>.*?</head>", clean_head, src, flags=re.S | re.I)

    block = build_block(fname, src)
    src = re.sub(r"[ \t\n]*</head>", "\n" + block + "\n</head>", src, count=1, flags=re.I)

    src = fix_bizfooter(src)

    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    return "ok"


# ── 운영자(사업자) 정보 푸터 ──────────────────────────────────────────
# 2026-12-03: 감사에서 coffee 사이트에 사업자 정보가 없다고 지적됨.
#   seo_fix.py 가 모든 페이지 </body> 직전에 같은 블록을 넣어 새 글에도 자동 적용된다.
FOOT_BEGIN, FOOT_END = "<!-- BIZINFO:BEGIN -->", "<!-- BIZINFO:END -->"


def bizfooter_block():
    return (
        FOOT_BEGIN + "\n"
        '<div style="text-align:center;padding:16px 12px;font-size:12px;line-height:1.7;'
        'color:#666;background:#f1f3f5;border-top:1px solid #e0e0e0;">\n'
        '  <p style="margin:0;">%s · 대표 %s · 사업자등록번호 %s</p>\n'
        '  <p style="margin:2px 0 0;">%s · 전화 %s · 이메일 %s</p>\n'
        '  <p style="margin:2px 0 0;">© 2026 %s All Rights Reserved</p>\n'
        "</div>\n"
        % (BIZ["name"], BIZ["ceo"], BIZ["reg"], BIZ["addr"], BIZ["tel"], BIZ["mail"], BIZ["name"])
    ) + FOOT_END


def fix_bizfooter(src):
    # 재실행 안전: 기존 블록과 그 앞뒤 빈 줄을 함께 지운 뒤 </body> 직전에 다시 넣는다.
    src = re.sub(r"(?:[ \t]*\n)*[ \t]*" + re.escape(FOOT_BEGIN) + r".*?" + re.escape(FOOT_END) + r"[ \t]*\n*",
                 "", src, flags=re.S)
    m = re.search(r"[ \t]*</body>", src, flags=re.I)
    if not m:
        return src
    head = re.sub(r"\n{2,}$", "\n", src[:m.start()])
    return head + "\n" + bizfooter_block() + "\n" + src[m.start():]


def write_sitemap(files):
    # --- 2026-09-07 색인정리: .noindex 목록에 있는 페이지는 sitemap 에서 제외 ---
    files = [_r for _r in files if not is_noindex(_r)]
    # --- 2026-12-03: 내용 없는 껍데기(knowledge-article.html)는 사이트맵에서 제외 ---
    files = [_r for _r in files if _r not in NO_SITEMAP]
    urls = []
    for fname in files:
        pr = "1.0" if fname == "index.html" else ("0.9" if fname in ("knowledge.html", "board.html") else "0.7")
        urls.append(
            "  <url>\n    <loc>%s</loc>\n    <lastmod>%s</lastmod>\n"
            "    <changefreq>weekly</changefreq>\n    <priority>%s</priority>\n  </url>"
            % (clean_url(fname), lastmod_of(fname), pr))
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
           + "\n".join(urls) + "\n</urlset>\n")
    with open(os.path.join(ROOT, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write(xml)
    return len(urls)


def write_robots():
    txt = """User-agent: *
Allow: /

Disallow: /firebase-config.js
Disallow: /questions.js
Disallow: /firebase-debug.log
Disallow: /kca.html
Disallow: /text_kca.txt
Disallow: /.firebase/

# 네이버
User-agent: Yeti
Allow: /

# 다음(카카오)
User-agent: Daum
Allow: /

User-agent: Daumoa
Allow: /

# 구글
User-agent: Googlebot
Allow: /

User-agent: Googlebot-Image
Allow: /

# 빙
User-agent: Bingbot
Allow: /

Sitemap: %s/sitemap.xml
""" % SITE
    with open(os.path.join(ROOT, "robots.txt"), "w", encoding="utf-8") as f:
        f.write(txt)


if __name__ == "__main__":
    files = sorted(os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "*.html")))
    targets = [f for f in files if f not in EXCLUDE]

    stats = {}
    for f in targets:
        r = fix_file(os.path.join(ROOT, f))
        stats[r] = stats.get(r, 0) + 1

    n = write_sitemap(targets)
    write_robots()

    print("메타 주입: %s" % ", ".join("%s %d개" % (k, v) for k, v in stats.items()))
    print("sitemap.xml: %d개 URL (%s 기준)" % (n, SITE))
    print("robots.txt: 갱신 완료")
