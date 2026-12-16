"""
네이버 블로그(절세매니아) 최신 글 10개를 홈페이지에 반영한다.

  python update_blog.py

- RSS에서 최신 글을 읽어 site/assets/blog/ 에 썸네일을 저장하고
- site/assets/posts.js 를 새로 만든다 (index.html이 이 파일을 읽어 슬라이드를 그림).
- index.html 의 <!-- POSTS:START --> ~ <!-- POSTS:END --> 사이에도 같은 글 링크를 HTML로 직접 써 넣는다.
  (스크립트를 실행하지 않는 검색엔진·AI도 글 링크를 읽을 수 있게. 화면에서는 스크립트가 같은 내용으로 다시 그림)
"""
import html
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

BLOG_ID = "leetax_"
COUNT = 10
ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "site" / "assets" / "blog"
OUT_JS = ROOT / "site" / "assets" / "posts.js"
INDEX = ROOT / "site" / "index.html"
MARK = re.compile(r"<!-- POSTS:START -->.*?<!-- POSTS:END -->", re.S)
UA = {"User-Agent": "Mozilla/5.0 (TheonHomepage blog sync)"}


def get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return r.read()


def write_static_links(posts: list) -> None:
    """index.html 슬라이드 자리에 글 링크를 HTML로 써 넣는다 (화면 모양은 스크립트가 그리는 것과 같음)."""
    e = lambda s: html.escape(s, quote=True)
    short = lambda t: re.sub(r"\s*\(.*\)\s*$", "", t)  # 화면 스크립트와 같게 괄호 속 부제는 뺌
    cards = "".join(
        f'\n        <a class="post" href="{e(p["link"])}" target="_blank" rel="noopener" title="{e(p["title"])}">'
        f'<div class="thumb"><img src="{e(p["thumb"])}" alt="" loading="lazy"></div>'
        f'<span class="cat">{e(p["category"])}</span>'
        f'<h3>{e(short(p["title"]))}</h3>'
        f'<time>{e(p["date"])}</time></a>'
        for p in posts
    )
    page = INDEX.read_text(encoding="utf-8")
    if not MARK.search(page):
        print("index.html 에 POSTS 표시가 없어 HTML 링크는 건너뜀")
        return
    new = MARK.sub(lambda _: f"<!-- POSTS:START -->{cards}\n      <!-- POSTS:END -->", page, count=1)
    if new != page:
        INDEX.write_text(new, encoding="utf-8")


def main() -> None:
    root = ET.fromstring(get(f"https://rss.blog.naver.com/{BLOG_ID}.xml"))
    items = root.findall("./channel/item")[:COUNT]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("*.png"):
        old.unlink()

    posts = []
    for i, it in enumerate(items, 1):
        link = it.findtext("link", "").split("?")[0]
        desc = it.findtext("description", "")
        m = re.search(r'<img[^>]+src="([^"]+)"', desc)
        thumb = ""
        if m:
            name = f"post-{i:02d}.png"
            (OUT_DIR / name).write_bytes(get(m.group(1)))
            thumb = f"assets/blog/{name}"
        posts.append({
            "title": it.findtext("title", "").strip(),
            "link": link,
            "category": it.findtext("category", "").strip(),
            "date": parsedate_to_datetime(it.findtext("pubDate")).strftime("%Y.%m.%d"),
            "thumb": thumb,
        })

    OUT_JS.write_text(
        "// update_blog.py 가 자동으로 만든 파일입니다. 직접 수정하지 마세요.\n"
        f"window.BLOG_POSTS = {json.dumps(posts, ensure_ascii=False, indent=2)};\n",
        encoding="utf-8",
    )
    write_static_links(posts)
    print(f"블로그 글 {len(posts)}개 반영 완료")
    for p in posts:
        print(f"  {p['date']}  {p['title']}")


if __name__ == "__main__":
    main()
