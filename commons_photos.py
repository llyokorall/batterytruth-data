#!/usr/bin/env python3
"""Tìm thêm ảnh máy trên Wikimedia Commons (ảnh giấy phép tự do) cho máy chưa có ảnh.

Chạy:  python commons_photos.py <thư mục data> [số máy tối đa]
Bổ sung cho auto_update.py (bước đó chỉ lấy ảnh đầu bài Wikipedia). Ở đây tìm thẳng trong kho Commons,
chỉ nhận ảnh dọc/vuông, tên tệp có đủ tên máy, không phải ảnh màn hình/logo/hộp/so sánh.
Ghi tác giả + giấy phép vào images.json.
"""
import json, os, re, sys, time, glob, datetime, urllib.request, urllib.parse
sys.stdout.reconfigure(encoding="utf-8")

d = sys.argv[1] if len(sys.argv) > 1 else "."
MAX = int(sys.argv[2]) if len(sys.argv) > 2 else 40
today = datetime.date.today().isoformat()
UA = {"User-Agent": "BatteryTruthDataBot/1.0 (open data updater)"}
FREE = re.compile(r"^(CC[ -]|CC0|Public domain|PD|GFDL)", re.I)
BAD = re.compile(r"\bwith\b|\band\b|\bvs\.?\b|button|camera of|close-?up|emballage|packag|about|render|imgi|scaled|interface|home ?screen|lock ?screen|event|keynote|store|shop|display|screen|screenshot|logo|unbox|\bbox\b|comparison|\bvs\b|size|lineup|series|family|wallpaper|icon|chart|diagram|camera sample|sample photo|teardown|repair", re.I)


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
FORCE = "--force" in sys.argv  # dò lại cả máy đã đánh dấu "tháng này không có"
todo = [x for x in devs if x["id"] not in imgs["images"] and x.get("status") != "rumor"
        and (FORCE or not str(imgs["none"].get(x["id"], "")).startswith("c:" + today[:7]))][:MAX]
EXTRA = ("fold", "flip", "pro", "max", "plus", "ultra", "mini", "lite", "xl", "fe", "air", "edge", "neo", "5g", "4g", "s", "a", "e")
IIP = {"prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 600, "iiextmetadatafilter": "LicenseShortName|Artist"}


def variants(dv):
    """Các cách gọi tên máy: đủ tên, bỏ tên hãng, bỏ phần trong ngoặc (Legion Tab (TB320FC) -> Legion Tab)."""
    name, brand = dv["name"], dv.get("brand", "")
    out = [name]
    if brand and name.lower().startswith(brand.lower() + " "):
        rest = name[len(brand) + 1:]
        # bỏ tên hãng chỉ khi phần còn lại vẫn đủ riêng (iPhone 16, Pixel 9 Pro, Galaxy S25); "GT 6" thì quá chung chung
        if re.match(r"(iphone|ipad|pixel|galaxy|redmi|poco|find|reno|magic|razr|legion|xperia|zenfone|rog)\b", rest, re.I) or len(norm(rest)) >= 8: out.append(rest)
    for v in list(out):
        b = re.sub(r"\s*\(.*?\)", "", v).strip()
        if b and b != v and not re.search(r"\((19|20)\d\d\)", v): out.append(b)
    return [v for i, v in enumerate(out) if v and v not in out[:i]]


def matches(title, keys):
    """Tên tệp phải chứa tên máy, và ngay sau đó không phải chữ đổi sang máy khác (Pixel 9 Pro != Pixel 9 Pro Fold)."""
    t = norm(title)
    for k in keys:
        i = t.find(k)
        while i >= 0:
            after = t[i + len(k):]
            if not (after[:1].isdigit() or any(after.startswith(x) for x in EXTRA)): return True
            i = t.find(k, i + 1)
    return False


def pages_for(dv):
    """Ảnh trong thư mục (Category) riêng của máy + ảnh tìm theo tên."""
    found = {}
    for v in variants(dv):
        for q in ({"generator": "categorymembers", "gcmtitle": "Category:" + v, "gcmtype": "file", "gcmlimit": 50},
                  {"generator": "search", "gsrsearch": f'"{v}"', "gsrnamespace": 6, "gsrlimit": 30}):
            try:
                r = api({"action": "query", **q, **IIP})
            except Exception as e:
                if "rate" in str(e): raise
                continue
            for pg in (r.get("query", {}).get("pages", {}) or {}).values(): found[pg.get("title", "")] = (pg, q.get("generator") == "categorymembers")
            time.sleep(1.5)
        if found: break
    return found.values()


got = 0
for dv in todo:
    keys = [norm(v) for v in variants(dv)]
    try:
        pages = pages_for(dv)
    except Exception as e:
        print("dừng:", type(e).__name__, str(e)[:60]); break
    best = None
    for pg, in_cat in pages:
        info = (pg.get("imageinfo") or [{}])[0]
        title = pg.get("title", "")[5:]
        if info.get("mime") not in ("image/jpeg", "image/png", "image/webp") or BAD.search(title): continue
        if info.get("descriptionurl") in imgs.get("deny", []): continue  # người đã xem và loại (ảnh tối, ảnh lạ)
        if not in_cat and not matches(title, keys): continue  # ảnh trong thư mục riêng của máy thì tin được tên
        if in_cat and re.search(r"fold|flip|pro|max|ultra|plus", title, re.I) and not matches(title, keys) and not re.search(r"fold|flip|pro|max|ultra|plus", dv["name"], re.I): continue
        w, h = info.get("width", 1), info.get("height", 1)
        if not (0.4 <= w / h <= 1.6) or min(w, h) < 400: continue
        lic = strip(info.get("extmetadata", {}).get("LicenseShortName", {}).get("value"))
        if not FREE.match(lic): continue
        starts = any(norm(title).startswith(k) for k in keys)  # "IPhone 17 Pro (cropped).jpg" tốt hơn "Back of ... "
        score = (1 if starts else 0) + (2 if matches(title, keys) else 0) + (1 if in_cat else 0) + (1 if w / h <= 1.1 else 0) + min(h / w, 1.6) / 10
        if best is None or score > best[0]:
            best = (score, info, lic)
    if best:
        _, info, lic = best
        imgs["images"][dv["id"]] = {"url": info.get("thumburl") or info["url"], "license": lic,
                                    "author": strip(info.get("extmetadata", {}).get("Artist", {}).get("value"))[:80] or "Wikimedia Commons contributor",
                                    "page": info.get("descriptionurl", "https://commons.wikimedia.org"), "file": info.get("descriptionurl", "")}
        imgs["none"].pop(dv["id"], None); got += 1
        print("  +", dv["name"], "<-", info.get("descriptionurl", "")[-70:])
    else:
        imgs["none"][dv["id"]] = "c:" + today[:7]  # tháng sau thử lại
    time.sleep(2)
json.dump(imgs, open(imf, "w", encoding="utf8"), ensure_ascii=False, indent=1)
print("Commons: thêm", got, "ảnh /", len(todo), "máy đã dò; tổng", len(imgs["images"]))
if got:
    ix = os.path.join(d, "index.json")
    if os.path.exists(ix):
        i = json.load(open(ix)); i["version"] = max(int(i["version"]) + 1, int(today.replace("-", "")))
        json.dump(i, open(ix, "w")); print("phiên bản", i["version"])
