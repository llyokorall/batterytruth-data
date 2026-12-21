#!/usr/bin/env python3
"""Tìm thêm ảnh máy trên Wikimedia Commons (ảnh giấy phép tự do) cho máy chưa có ảnh.

Chạy:  python commons_photos.py <thư mục data> [số máy tối đa]
Bổ sung cho auto_update.py (bước đó chỉ lấy ảnh đầu bài Wikipedia). Ở đây tìm thẳng trong kho Commons,
chỉ nhận ảnh dọc/vuông, tên tệp có đủ tên máy, không phải ảnh màn hình/logo/hộp/so sánh.
Ghi tác giả + giấy phép vào images.json.
"""
import json, os, re, sys, time, glob, datetime, urllib.request, urllib.parse

d = sys.argv[1] if len(sys.argv) > 1 else "."
MAX = int(sys.argv[2]) if len(sys.argv) > 2 else 40
today = datetime.date.today().isoformat()
UA = {"User-Agent": "BatteryTruthDataBot/1.0 (open data updater)"}
FREE = re.compile(r"^(CC[ -]|CC0|Public domain|PD|GFDL)", re.I)
BAD = re.compile(r"screenshot|logo|unbox|\bbox\b|comparison|\bvs\b|size|lineup|series|family|wallpaper|icon|chart|diagram|camera sample|sample photo|teardown|repair", re.I)


def norm(s): return re.sub(r"[^a-z0-9]", "", s.lower().replace("+", "plus"))
def strip(h): return re.sub(r"<[^>]+>", "", h or "").strip()


def api(params):
    q = urllib.parse.urlencode({**params, "format": "json"})
    for wait in (0, 20, 60):
        time.sleep(wait)
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request("https://commons.wikimedia.org/w/api.php?" + q, headers=UA), timeout=30))
        except Exception as e:
            if "429" not in str(e): raise
    raise RuntimeError("rate limited")


imf = os.path.join(d, "images.json")
imgs = json.load(open(imf, encoding="utf8")) if os.path.exists(imf) else {"schema": 1, "chips": [], "devices": [], "images": {}}
imgs.setdefault("images", {}); imgs.setdefault("none", {})
devs = []
for f in glob.glob(os.path.join(d, "*.json")):
    if os.path.basename(f) in {"index.json", "candidates.json", "images.json"}: continue
    devs += json.load(open(f, encoding="utf8")).get("devices", [])
todo = [x for x in devs if x["id"] not in imgs["images"] and x.get("status") != "rumor"
        and imgs["none"].get(x["id"], "") != "c:" + today[:7]][:MAX]
got = 0
for dv in todo:
    name = dv["name"]; want = norm(name)
    try:
        r = api({"action": "query", "generator": "search", "gsrsearch": f'"{name}"', "gsrnamespace": 6, "gsrlimit": 12,
                 "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 500,
                 "iiextmetadatafilter": "LicenseShortName|Artist"})
    except Exception as e:
        print("dừng:", type(e).__name__, str(e)[:60]); break
    best = None
    for pg in (r.get("query", {}).get("pages", {}) or {}).values():
        info = (pg.get("imageinfo") or [{}])[0]
        title = pg.get("title", "")[5:]
        if info.get("mime") not in ("image/jpeg", "image/png") or BAD.search(title): continue
        if want not in norm(title): continue
        w, h = info.get("width", 1), info.get("height", 1)
        if not (0.45 <= w / h <= 1.1) or min(w, h) < 400: continue  # dọc hoặc vuông
        lic = strip(info.get("extmetadata", {}).get("LicenseShortName", {}).get("value"))
        if not FREE.match(lic): continue
        score = h / w  # ưu tiên ảnh dọc rõ
        if best is None or score > best[0]:
            best = (score, info, lic)
    if best:
        _, info, lic = best
        imgs["images"][dv["id"]] = {"url": info.get("thumburl") or info["url"], "license": lic,
                                    "author": strip(info.get("extmetadata", {}).get("Artist", {}).get("value"))[:80] or "Wikimedia Commons contributor",
                                    "page": info.get("descriptionurl", "https://commons.wikimedia.org"), "file": info.get("descriptionurl", "")}
        imgs["none"].pop(dv["id"], None); got += 1
    else:
        imgs["none"][dv["id"]] = "c:" + today[:7]  # tháng sau thử lại
    time.sleep(4)
print("Commons: thêm", got, "ảnh /", len(todo), "máy đã dò; tổng", len(imgs["images"]))
json.dump(imgs, open(imf, "w", encoding="utf8"), ensure_ascii=False, indent=1)
if got:
    ix = os.path.join(d, "index.json")
    if os.path.exists(ix):
        i = json.load(open(ix)); i["version"] = max(int(i["version"]) + 1, int(today.replace("-", "")))
        json.dump(i, open(ix, "w")); print("phiên bản", i["version"])
