"""업종별 '매출 대비 인건비' 평균표를 만든다 → site/assets/industry-labor.json

인건비 분석기(절세 도구)가 이 파일을 읽어 「세부 업종 평균과 비교」를 보여준다.
자료: 통계청 「서비스업조사」 시도/산업별 총괄(전국, 산업 세세분류).
     서비스업조사에 없는 제조업·건설업·운수업은 「광업·제조업조사」「건설업조사」「운수업조사」를
     더한다(API로만, 급여액을 노동비용조사 비율로 인건비 환산 → 아래 EXTRA).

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


# ───────── 서비스업조사에 없는 업종: 제조업·건설업·운수업 (KOSIS Open API로만) ─────────
# 세 조사는 '인건비'가 아니라 '급여액'(상여·수당 포함, 퇴직급여·4대보험·복리후생 제외)만 공표한다.
# 서비스업조사의 인건비와 맞추려고, 고용노동부 「2025 회계연도 기업체노동비용조사」 업종별
# (직접노동비용 + 법정노동비용 + 퇴직급여 + 법정외 복지비용) ÷ 직접노동비용 으로 환산한다(1인당 월평균, 천원).
LCS = {"C": (5961.3, 567.5, 657.8, 408.7), "F": (5022.7, 647.4, 615.1, 208.2), "H": (4511.3, 426.0, 462.2, 272.4)}
UPLIFT = {k: round(sum(v) / v[0], 3) for k, v in LCS.items()}
EXTRA = [
    {   # 광업·제조업조사 시도(시군구)/산업분류별 주요지표(10명 이상): 사업체수·종사자수·급여액·출하액
        "top": "C", "name": "제조업", "src": "광업·제조업조사", "tblId": "DT_1FS1101",
        "items": {"T01": "firms", "T02": "workers", "T03": "payroll", "T04": "sales"},
        "objL1": "00", "objL2": "ALL", "ind": "C2", "avg": "C", "sub": 2, "leaf": 5, "rng": (10, 34),
        "note": "10명 이상 사업체만 조사 · 매출은 출하액",
    },
    {   # 건설업조사 산업세분류별/조직형태별 총괄(조직형태 '계'): 기업체수·종사자수·급여액·매출액
        "top": "F", "name": "건설업", "src": "건설업조사", "tblId": "DT_1G160001",
        "items": {"T1": "firms", "T2": "workers", "T3": "payroll", "T4": "sales"},
        "objL1": "ALL", "objL2": "0", "ind": "C1", "avg": "F", "sub": 2, "leaf": 4, "rng": (41, 42),
        "note": "",
    },
    {   # 운수업조사 시도별/산업별 총괄(전국): 기업체수·종사자수·급여액·매출액
        "top": "H", "name": "운수 및 창고업", "src": "운수업조사", "tblId": "DT_1I303001",
        "items": {"T1": "firms", "T2": "workers", "T3": "payroll", "T5": "sales"},
        "objL1": "00", "objL2": "ALL", "ind": "C2", "avg": "00", "sub": 2, "leaf": 5, "rng": (49, 52),
        "note": "",
    },
]


def kosis(key, tbl, items, objL1, objL2):
    q = {
        "method": "getList", "apiKey": key, "format": "json", "jsonVD": "Y",
        "orgId": "101", "tblId": tbl, "prdSe": "Y", "newEstPrdCnt": "1",
        "itmId": " ".join(items) + " ", "objL1": objL1, "objL2": objL2,
    }
    url = "https://kosis.kr/openapi/Param/statisticsParameterData.do?" + urllib.parse.urlencode(q)
    with urllib.request.urlopen(url, timeout=90) as r:
        data = json.loads(r.read().decode("utf-8"))
    if isinstance(data, dict):
        raise RuntimeError(f"KOSIS 오류({tbl}): {data}")
    return data


def norm_code(c):
    """'C10111' → '10111', 'C10' → '10', 'C' → 'C', '4111' → '4111'"""
    c = c.strip()
    return c[1:] if len(c) > 1 and c[0].isalpha() and c[1:].isdigit() else c


def extra_group(key, t):
    rows, year = {}, None
    for d in kosis(key, t["tblId"], t["items"], t["objL1"], t["objL2"]):
        code = norm_code(d[t["ind"]])
        year = d["PRD_DE"]
        try:
            v = float(d.get("DT", "").replace(",", ""))
        except ValueError:
            v = None
        rows.setdefault(code, {"name": d[t["ind"] + "_NM"].strip()})[t["items"][d["ITM_ID"]]] = v
    up = UPLIFT[t["top"]]

    def ok(r):
        return all(isinstance(r.get(k), float) and r[k] > 0 for k in ("firms", "workers", "sales", "payroll"))

    def stat(c, r):
        return {
            "c": c, "n": r["name"],
            "f": int(r["firms"]),
            "w": round(r["workers"] / r["firms"], 1),
            "s": round(r["sales"] / r["firms"] / 100, 1),
            "l": round(r["payroll"] * up / r["sales"] * 100, 1),   # 인건비(환산) %
            "p": round(r["payroll"] / r["sales"] * 100, 1),        # 급여액 %
        }

    lo, hi = t["rng"]
    digits = lambda c: len(c) if c.isdigit() and lo <= int(c[:2]) <= hi else 0
    subs = [stat(c, r) for c, r in sorted(rows.items()) if digits(c) == t["sub"] and ok(r)]
    items = [stat(c, r) for c, r in sorted(rows.items())
             if digits(c) == t["leaf"] and ok(r) and r["firms"] >= MIN_FIRMS]
    avg = rows.get(t["avg"])
    if not items or not avg or not ok(avg):
        raise RuntimeError(f"{t['src']} 자료 이상: 세부 {len(items)}개")
    a = stat(t["top"], avg)
    a.pop("c")
    a["n"] = t["name"]
    return {
        "c": t["top"], "n": t["name"], "avg": a, "subs": subs, "items": items,
        "basis": "payroll", "uplift": up, "year": int(year),
        "src": f"통계청 「{t['src']}」 {year}년 (KOSIS {t['tblId']}, 전국)", "note": t["note"],
    }


def main():
    key = os.environ.get("KOSIS_API_KEY", "").strip()
    rows, year, via = from_api(key) if key else from_local()
    out = build(rows, year, via)
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    for t in EXTRA:
        try:
            if not key:
                raise RuntimeError("KOSIS_API_KEY 없음")
            g = extra_group(key, t)
            print(f"  + {g['src']} · 세부 {len(g['items'])}개 · 인건비 환산 ×{g['uplift']}")
        except Exception as e:  # 하나가 실패해도 나머지는 살리고, 예전 자료가 있으면 그대로 둔다
            g = next((x for x in (old or {}).get("groups", []) if x["c"] == t["top"]), None)
            print(f"  ! {t['src']} 갱신 실패({e}) → {'기존 자료 유지' if g else '건너뜀'}")
        if g:
            out["groups"].append(g)
    n = sum(len(g["items"]) for g in out["groups"])
    if n < 100:
        sys.exit(f"업종이 {n}개뿐이라 저장하지 않습니다(자료 이상).")
    if old and old.get("year", 0) > out["year"]:
        sys.exit("받은 자료가 기존 파일보다 오래되어 저장하지 않습니다.")
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{out['source']} · 세부 업종 {n}개 · {via} → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
