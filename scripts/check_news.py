#!/usr/bin/env python3
"""檢查 data/ 下的新聞資料,只用 Python 標準函式庫。

用法:
    python scripts/check_news.py            # 只檢查格式(離線)
    python scripts/check_news.py --online   # 另外檢查每個連結能否開啟

有錯誤時結束碼為 1,GitHub Actions 會因此標示失敗。
"""
import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CATS = {"auto", "ai", "mkt"}
PRECISIONS = {"day", "month", "unknown"}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,60}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
# 看起來像列表頁、分類頁的網址:點進去不一定找得到那則新聞
LIST_PAGE_RE = re.compile(r"(/(topic|topics|tag|tags|category|categories|page)/)|(/P\d+/?$)", re.I)

errors, warnings = [], []


def err(where, msg):
    errors.append(f"{where}: {msg}")


def warn(where, msg):
    warnings.append(f"{where}: {msg}")


def load_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        err(str(path.relative_to(ROOT)), "檔案不存在")
    except json.JSONDecodeError as e:
        err(str(path.relative_to(ROOT)), f"JSON 格式錯誤:第 {e.lineno} 行第 {e.colno} 欄,{e.msg}")
    return None


def nonempty_str(v):
    return isinstance(v, str) and v.strip() != ""


def valid_date(s):
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def check_item(where, it, edition_date, seen_ids, urls):
    if not isinstance(it, dict):
        err(where, "每一則必須是物件")
        return
    iid = it.get("id")
    if not (isinstance(iid, str) and ID_RE.match(iid)):
        err(where, f"id 必須是 3 到 61 字、只含小寫英文、數字與連字號:{iid!r}")
    elif iid in seen_ids:
        err(where, f"id 重複:{iid}")
    else:
        seen_ids.add(iid)
    where = f"{where} ({iid})"

    if it.get("cat") not in CATS:
        err(where, f"cat 必須是 auto、ai、mkt 其中之一:{it.get('cat')!r}")
    for key in ("kind", "title", "summary"):
        if not nonempty_str(it.get(key)):
            err(where, f"{key} 不可空白")
    if not isinstance(it.get("must_read"), bool):
        err(where, "must_read 必須是 true 或 false")

    date, prec = it.get("date"), it.get("date_precision")
    if prec not in PRECISIONS:
        err(where, f"date_precision 必須是 day、month、unknown 其中之一:{prec!r}")
    elif prec == "unknown":
        if date is not None:
            err(where, "date_precision 為 unknown 時,date 必須是 null")
    elif prec == "day":
        if not (isinstance(date, str) and DATE_RE.match(date) and valid_date(date)):
            err(where, f"date_precision 為 day 時,date 需為 YYYY-MM-DD:{date!r}")
        elif date > edition_date:
            err(where, f"發布日 {date} 晚於期數日期 {edition_date}")
    elif prec == "month":
        if not (isinstance(date, str) and MONTH_RE.match(date) and 1 <= int(date[5:]) <= 12):
            err(where, f"date_precision 為 month 時,date 需為 YYYY-MM:{date!r}")
        elif date > edition_date[:7]:
            err(where, f"發布月份 {date} 晚於期數月份 {edition_date[:7]}")

    an = it.get("analysis")
    if not isinstance(an, dict):
        err(where, "缺少 analysis")
    else:
        if an.get("by") != "claude":
            err(where, "analysis.by 目前必須是 claude,用來標明這是整理者的判斷")
        for key in ("understand", "why"):
            if not nonempty_str(an.get(key)):
                err(where, f"analysis.{key} 不可空白")

    tags = it.get("tags")
    if not (isinstance(tags, list) and tags and all(nonempty_str(t) for t in tags)):
        err(where, "tags 必須是至少一個、非空白的字串陣列")
    elif len(set(tags)) != len(tags):
        warn(where, "tags 有重複")

    srcs = it.get("sources")
    if not (isinstance(srcs, list) and srcs):
        err(where, "sources 至少要有一筆")
        return
    for s in srcs:
        if not isinstance(s, dict) or not nonempty_str(s.get("name")):
            err(where, "每個來源都需要 name")
            continue
        url = s.get("url")
        if not (isinstance(url, str) and url.startswith("https://") and urlparse(url).netloc):
            err(where, f"來源網址必須以 https:// 開頭:{url!r}")
            continue
        if LIST_PAGE_RE.search(urlparse(url).path):
            if s.get("list_page") is True:
                warn(where, f"來源是列表頁,請確認名稱有提示讀者:{url}")
            else:
                err(where, f"網址像是列表頁或分類頁,請改成單篇文章網址(或明確加上 \"list_page\": true):{url}")
        if s.get("link_unverifiable") is True:
            warn(where, f"來源已標記為無法自動檢查(網站擋機器人等),請人工開一次確認:{url}")
            continue
        urls.setdefault(url, []).append(where)


def check_edition(entry, urls):
    rel = entry["file"]
    path = ROOT / rel
    data = load_json(path)
    if data is None:
        return
    where = rel
    if data.get("schema_version") != 1:
        err(where, f"schema_version 必須是 1:{data.get('schema_version')!r}")
    ed = data.get("edition")
    if not isinstance(ed, dict):
        err(where, "缺少 edition")
        return
    if ed.get("date") != entry["date"]:
        err(where, f"edition.date {ed.get('date')!r} 與 index.json 的 {entry['date']!r} 不一致")
    if not isinstance(ed.get("issue"), int) or ed["issue"] < 1:
        err(where, "edition.issue 必須是 1 以上的整數")
    ga = ed.get("generated_at")
    try:
        parsed = datetime.fromisoformat(ga)
        if parsed.tzinfo is None:
            err(where, "generated_at 需要帶時區,例如 2026-12-19T16:00:00+08:00")
    except (TypeError, ValueError):
        err(where, f"generated_at 不是有效的 ISO 時間:{ga!r}")

    items = data.get("items")
    if not isinstance(items, list) or not items:
        err(where, "items 必須是至少一則的陣列")
        return
    seen = set()
    for n, it in enumerate(items):
        check_item(f"{where}#{n + 1}", it, entry["date"], seen, urls)
    must = sum(1 for it in items if isinstance(it, dict) and it.get("must_read") is True)
    if must == 0:
        warn(where, "沒有任何必看")
    if must > 5:
        warn(where, f"必看有 {must} 則,建議不超過 5 則")
    if entry.get("count") != len(items):
        err(where, f"index.json 記的 count={entry.get('count')},實際有 {len(items)} 則")
    if entry.get("must_read") != must:
        err(where, f"index.json 記的 must_read={entry.get('must_read')},實際有 {must} 則")


def check_online(urls):
    def probe(url):
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (news-link-check)"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return url, r.status, None
        except urllib.error.HTTPError as e:
            return url, e.code, None
        except Exception as e:  # 連線失敗、DNS、逾時
            return url, None, str(e)

    with ThreadPoolExecutor(max_workers=6) as pool:
        for url, status, problem in pool.map(probe, list(urls)):
            where = "; ".join(urls[url][:2])
            if problem:
                err(where, f"無法連線:{url}({problem})")
            elif status in (404, 410):
                err(where, f"連結已失效(HTTP {status}):{url}")
            elif status is not None and status >= 400:
                # 許多網站會擋機器人(403、429),不代表連結壞掉,只提醒
                warn(where, f"HTTP {status},可能是網站擋機器人,請人工開一次確認:{url}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--online", action="store_true", help="另外檢查連結能否開啟")
    args = ap.parse_args()

    index = load_json(DATA / "index.json")
    urls = {}
    if index is not None:
        if index.get("schema_version") != 1:
            err("data/index.json", "schema_version 必須是 1")
        eds = index.get("editions")
        if not isinstance(eds, list) or not eds:
            err("data/index.json", "editions 必須是至少一期的陣列")
            eds = []
        dates = set()
        for e in eds:
            if not (isinstance(e, dict) and isinstance(e.get("date"), str) and DATE_RE.match(e["date"]) and valid_date(e["date"])):
                err("data/index.json", f"期數日期格式錯誤:{e!r}")
                continue
            if e["date"] in dates:
                err("data/index.json", f"期數重複:{e['date']}")
            dates.add(e["date"])
            if e.get("file") != f"data/{e['date']}.json":
                err("data/index.json", f"file 應為 data/{e['date']}.json:{e.get('file')!r}")
                continue
            check_edition(e, urls)
        listed = {f"data/{d}.json" for d in dates}
        for p in sorted(DATA.glob("????-??-??.json")):
            rel = str(p.relative_to(ROOT)).replace("\\", "/")
            if rel not in listed:
                warn(rel, "這個檔案沒有列在 data/index.json,網站不會顯示它")

    if args.online and urls:
        check_online(urls)

    for w in warnings:
        print(f"[警告] {w}")
    for e in errors:
        print(f"[錯誤] {e}")
    n_urls = len(urls)
    print(f"\n檢查完成:{len(errors)} 個錯誤,{len(warnings)} 個警告;"
          f"{'已' if args.online else '未'}檢查連結(共 {n_urls} 個不同網址)。")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
