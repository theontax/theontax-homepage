"""업종별 '매출 대비 인건비' 평균표를 만든다 → site/assets/industry-labor.json

인건비 분석기(절세 도구)가 이 파일을 읽어 「세부 업종 평균과 비교」를 보여준다.
자료: 통계청 「서비스업조사」 시도/산업별 총괄(전국, 산업 세세분류).

두 가지 방법으로 실행된다.
1) KOSIS 공식 Open API (GitHub Actions에서 1월·7월에 자동 실행)
   환경변수 KOSIS_API_KEY 가 있으면 API로 최신 연도를 받는다.
2) 로컬 원본 파일 (키가 없을 때)
   절세도구/_공통/KOSIS_서비스업조사_*.txt (코드|업종|사업체수|종사자수|매출액|인건비|급여총액, 백만원)

새 조사판이 나오면 통계표 ID(TABLES)만 바꾸면 된다.
"""
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "site" / "assets" / "industry-labor.json"
LOCAL = sorted((ROOT / "절세도구" / "_공통").glob("KOSIS_서비스업조사_*.txt"))

# 서비스업조사(11차, 2023~) 시도/산업별 총괄
TABLES = [{"orgId": "101", "tblId": "DT_3KB9001", "name": "서비스업조사"}]
ITEMS = {"T01": "firms", "T02": "workers", "T03": "sales", "T052": "labor", "T0521": "payroll"}
TOP = {  # 대분류(서비스업조사 범위)
    "E": "수도·하수·폐기물 처리, 원료 재생업", "G": "도매 및 소매업", "I": "숙박 및 음식점업",
    "J": "정보통신업", "L": "부동산업", "M": "전문, 과학 및 기술 서비스업",
    "N": "사업시설 관리, 사업 지원 및 임대 서비스업", "P": "교육 서비스업",
    "Q": "보건업 및 사회복지 서비스업", "R": "예술, 스포츠 및 여가관련 서비스업",
    "S": "협회 및 단체, 수리 및 기타 개인 서비스업",
}
TOP_OF = [  # 세세분류 앞 두 자리 → 대분류
    (36, 39, "E"), (45, 47, "G"), (55, 56, "I"), (58, 63, "J"), (68, 68, "L"), (70, 73, "M"),
    (74, 76, "N"), (85, 85, "P"), (86, 87, "Q"), (90, 91, "R"), (94, 96, "S"),
]
MIN_FIRMS = 30  # 사업체가 너무 적은 업종은 평균이 흔들려 뺀다


def top_of(code):
    d = int(code[:2])
    return next((t for a, b, t in TOP_OF if a <= d <= b), None)


def from_api(key):
    rows, year = {}, None
    for t in TABLES:
        q = {
            "method": "getList", "apiKey": key, "format": "json", "jsonVD": "Y",
            "orgId": t["orgId"], "tblId": t["tblId"], "prdSe": "Y", "newEstPrdCnt": "1",
            "itmId": " ".join(ITEMS) + " ", "objL1": "00", "objL2": "ALL",
        }
        url = "https://kosis.kr/openapi/Param/statisticsParameterData.do?" + urllib.parse.urlencode(q)
        with urllib.request.urlopen(url, timeout=60) as r:
            data = json.loads(r.read().decode("utf-8"))
        if isinstance(data, dict):
            sys.exit(f"KOSIS 오류: {data}")
        for d in data:
            code, name = d["C2"], d["C2_NM"]
            if not (len(code) == 5 and code.isdigit()) and not (len(code) == 1):
                continue
            year = d["PRD_DE"]
            v = d.get("DT", "")
            try:
                v = float(v.replace(",", ""))
            except ValueError:
                v = None
            rows.setdefault(code, {"name": name})[ITEMS[d["ITM_ID"]]] = v
    return rows, year, "KOSIS Open API"


def from_local():
    if not LOCAL:
        sys.exit("KOSIS_API_KEY도 없고 로컬 원본 파일도 없습니다.")
    src = LOCAL[-1]
    year = src.stem.rsplit("_", 1)[-1]
    rows = {}
    for line in src.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        code, name, *nums = line.split("|")
        try:
            firms, workers, sales, labor, payroll = (float(x) for x in nums)
        except ValueError:
            continue
        rows[code] = dict(name=name, firms=firms, workers=workers, sales=sales, labor=labor, payroll=payroll)
    return rows, year, f"로컬 원본({src.name})"


def build(rows, year, via):
    def stat(r):
        return {
            "n": r["name"].strip(),
            "f": int(r["firms"]),                                # 사업체수
            "w": round(r["workers"] / r["firms"], 1),            # 사업체당 종사자
            "s": round(r["sales"] / r["firms"] / 100, 1),        # 사업체당 매출(억원)
            "l": round(r["labor"] / r["sales"] * 100, 1),        # 매출 대비 인건비 %
            "p": round(r["payroll"] / r["sales"] * 100, 1),      # 매출 대비 급여총액 %
        }

    ok = lambda r: all(isinstance(r.get(k), float) and r[k] > 0 for k in ("firms", "workers", "sales", "labor", "payroll"))
    groups = []
    for t, tname in TOP.items():
        items = [
            dict(c=c, **stat(r)) for c, r in sorted(rows.items())
            if len(c) == 5 and top_of(c) == t and ok(r) and r["firms"] >= MIN_FIRMS
        ]
        if not items:
            continue
        g = {"c": t, "n": tname, "items": items}
        if t in rows and ok(rows[t]):
            g["avg"] = stat(rows[t])
        groups.append(g)
    return {
        "source": f"통계청 「서비스업조사」 {year}년 (KOSIS {TABLES[0]['tblId']}, 전국)",
        "year": int(year),
        "updated": date.today().isoformat(),
        "via": via,
        "groups": groups,
    }


def main():
    key = os.environ.get("KOSIS_API_KEY", "").strip()
    rows, year, via = from_api(key) if key else from_local()
    out = build(rows, year, via)
    n = sum(len(g["items"]) for g in out["groups"])
    if n < 100:
        sys.exit(f"업종이 {n}개뿐이라 저장하지 않습니다(자료 이상).")
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    if old and old.get("year", 0) > out["year"]:
        sys.exit("받은 자료가 기존 파일보다 오래되어 저장하지 않습니다.")
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{out['source']} · 세부 업종 {n}개 · {via} → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
