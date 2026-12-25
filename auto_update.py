"""Trình tự động cập nhật danh sách máy (chạy hằng tuần bằng GitHub Actions trong kho batterytruth-data).
Việc nó LÀM TỰ ĐỘNG (an toàn, không bịa số liệu):
  1. Máy "upcoming" có ngày ra mắt đã qua -> đổi sang "released".
  2. Kiểm tra dữ liệu hợp lệ (mỗi máy trỏ tới chip có thật). Hỏng thì dừng, không đăng.
  3. Dò Wikipedia tìm máy mới ra mắt chưa có trong danh sách -> ghi vào candidates.json để xem xét.
  4. Tự thêm máy mới vào auto.json: đọc khung thông tin (infobox) trang Wikipedia của máy ứng viên, CHỈ thêm khi chip nhận ra được
     trong danh sách chip đã có và có pin hoặc RAM. Máy tự thêm đánh dấu "auto": true (chưa kiểm chứng).
  4b. Tìm ảnh máy trên Wikipedia/Wikimedia Commons: CHỈ lấy ảnh giấy phép tự do (CC, Public domain), ghi tác giả + giấy phép
     vào images.json. Không lấy ảnh có bản quyền của hãng.
  5. Có thay đổi thì tăng số phiên bản trong index.json (app tự tải bản mới).
Việc nó KHÔNG làm: tự điền thông số máy mới (cần kiểm nguồn chính thức, xem docs/CAP-NHAT-DANH-SACH-MAY.md).
Chạy:  python auto_update.py <thư mục chứa các file json>"""
import json, glob, os, re, sys, time, datetime, urllib.request, urllib.parse

d = sys.argv[1] if len(sys.argv) > 1 else "."
today = datetime.date.today()
SKIP = {"index.json", "candidates.json", "images.json"}
MAX_NEW = int(os.environ.get("MAX_NEW", "30"))  # số máy tự thêm tối đa mỗi lần chạy (chạy tay lần đầu: MAX_NEW=500)
files = [f for f in sorted(glob.glob(os.path.join(d, "*.json"))) if os.path.basename(f) not in SKIP]
parts = {f: json.load(open(f, encoding="utf8")) for f in files}
changed = False

# 1. đổi trạng thái
for f, j in parts.items():
    for dev in j.get("devices", []):
        dt = (dev.get("launch") or {}).get("date")
        if dev.get("status") == "upcoming" and dt and dt <= today.isoformat():
            dev["status"] = "released"; changed = True
            print("released:", dev["name"])

# 2. kiểm tra
chips = {c["id"] for j in parts.values() for c in j.get("chips", [])}
bad = [dv["id"] for j in parts.values() for dv in j.get("devices", []) if dv.get("chip") not in chips]
if bad: sys.exit(f"LỖI: máy trỏ tới chip không có: {bad}")

# 3. dò máy mới trên Wikipedia
def norm(s): return re.sub(r"[^a-z0-9]", "", s.lower().replace("+", "plus"))
known = [norm(dv["name"]) for j in parts.values() for dv in j.get("devices", [])]
def have(t):
    n = norm(t)
    return any(n == k or (len(n) > 6 and (n in k or k in n)) for k in known)
cands = []
cats = [f"Category:Mobile phones introduced in {y}" for y in range(today.year - 3, today.year + 2)] + \
       [f"Category:Tablet computers introduced in {y}" for y in range(today.year - 3, today.year + 2)]  # máy 3 năm gần đây vẫn còn nhiều người dùng
for cat in cats:
    try:
        u = "https://en.wikipedia.org/w/api.php?action=query&list=categorymembers&cmlimit=500&format=json&cmtitle=" + urllib.parse.quote(cat)
        r = urllib.request.Request(u, headers={"User-Agent": "BatteryTruthDataBot/1.0 (open data updater)"})
        for m in json.load(urllib.request.urlopen(r, timeout=40))["query"]["categorymembers"]:
            if not have(m["title"]):
                cands.append({"title": m["title"], "category": cat.replace("Category:", ""), "url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(m["title"].replace(" ", "_"))})
    except Exception as e:
        print("bỏ qua", cat, e)
cf = os.path.join(d, "candidates.json")
old = json.load(open(cf, encoding="utf8")).get("items") if os.path.exists(cf) else None
if old != cands:
    json.dump({"note": "Máy mới thấy trên Wikipedia nhưng chưa có trong danh sách. Cần kiểm nguồn chính thức rồi thêm vào data/parts.", "updated": today.isoformat(), "items": cands}, open(cf, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    print("ứng viên:", len(cands))

# 3b. tự thêm máy từ Wikipedia
UA = {"User-Agent": "BatteryTruthDataBot/1.0 (open data updater)"}
def wiki(params):
    u = "https://en.wikipedia.org/w/api.php?format=json&" + urllib.parse.urlencode(params)
    for wait in (0, 5, 20):
        time.sleep(wait + 1.0)  # lịch sự với Wikipedia
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40))
        except urllib.error.HTTPError as e:
            if e.code != 429: raise
    raise RuntimeError("429")
chip_list = sorted({c["id"]: c for j in parts.values() for c in j.get("chips", [])}.values(), key=lambda c: -len(c["name"]))
def find_chip(text):
    """Chip duy nhất nhắc tới trong ô SoC. Bài viết chung cả dòng máy (A05 + A05s, K70 + K70E...) nhắc nhiều chip -> không đoán, trả None."""
    n = norm(re.sub(r"\[\[|\]\]|\{\{[^}]*\}\}", " ", text))
    found = []
    for c in chip_list:  # tên dài trước: "Snapdragon 8 Gen 2" không bị tính thêm khi đã khớp "... 8 Gen 2 for Galaxy"
        k = norm(c["name"])
        if k in n:
            found.append(c["id"]); n = n.replace(k, "|")
    return found[0] if len(found) == 1 else None
def field(wt, *names):
    for nm in names:
        m = re.search(r"\|\s*" + nm + r"\s*=\s*(.*?)(?=\n\s*\||\n\}\})", wt, re.S | re.I)
        if m: return m.group(1)
    return ""
af = os.path.join(d, "auto.json")
# dùng CHUNG đối tượng với parts: bước 4 ghi lại mọi file trong parts, nếu nạp riêng thì máy vừa thêm bị ghi đè mất (lỗi cũ)
auto = next((j for f, j in parts.items() if os.path.normpath(f) == os.path.normpath(af)), None)
if auto is None:
    auto = json.load(open(af, encoding="utf8")) if os.path.exists(af) else {"schema": 1, "chips": [], "devices": []}
    parts[af] = auto
added = 0; fetched = 0
for cand in list(cands):
    if added >= MAX_NEW or fetched >= max(60, MAX_NEW * 3): break
    fetched += 1
    try:
        pr = wiki({"action": "parse", "page": cand["title"], "prop": "wikitext", "section": 0, "redirects": 1})["parse"]
        wt = pr["wikitext"]["*"]
    except Exception: continue
    if norm(pr.get("title", cand["title"])) != norm(cand["title"]): continue  # chuyển hướng sang bài chung cả dòng -> thông số không chắc của máy này
    chip = find_chip(field(wt, "soc", "chipset", "cpu"))
    bm = re.search(r"([\d][\d,\. ]{2,6})\s*(?:mAh|&nbsp;mAh)", field(wt, "battery"))
    mem = field(wt, "memory", "ram")
    rams = [int(x) for grp in re.findall(r"((?:\d+\s*(?:,|or|/|and|&)?\s*)+)\s*(?:GB|GiB)", mem) for x in re.findall(r"\d+", grp) if 1 <= int(x) <= 32]
    bat = int(re.sub(r"[^\d]", "", bm.group(1))) if bm else None
    if bat is not None and not (1000 <= bat <= 25000): bat = None
    if not chip or (bat is None and not rams): continue
    ym = re.search(r"(20\d\d)", field(wt, "released", "first_released", "release"))
    year = int(ym.group(1)) if ym else None
    dm = re.search(r"(20\d\d)\D{1,3}(\d{1,2})\D{1,3}(\d{1,2})", field(wt, "released", "first_released", "release"))
    date = f"{dm.group(1)}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}" if dm and 1 <= int(dm.group(2)) <= 12 else None
    name = re.sub(r"^I(Phone|Pad)", lambda m: "i" + m.group(1), cand["title"])
    brand = name.split()[0]
    status = "upcoming" if (date and date > today.isoformat()) else "released"
    auto["devices"].append({
        "id": "auto-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"), "name": name, "brand": brand,
        "type": "tablet" if "Tablet" in cand["category"] else "phone", "models": [], "codename": None, "chip": chip,
        "ram_gb": sorted(set(rams)), "battery_mah": bat, "year": year, "status": status, "auto": True,
        "launch": {"date": date, "price_usd": None, "price_note": "Imported automatically; price not collected", "other": None},
        "sources": [cand["url"]], "checked": today.isoformat(),
        "notes": "Imported automatically from the Wikipedia infobox. Not verified by a person."})
    known.append(norm(name)); added += 1
if added:
    json.dump(auto, open(af, "w", encoding="utf8"), ensure_ascii=False, indent=1); changed = True
    cands = [x for x in cands if not have(x["title"])]
    json.dump({"note": "Máy mới thấy trên Wikipedia nhưng chưa có trong danh sách.", "updated": today.isoformat(), "items": cands}, open(cf, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    print("tự thêm:", added)

# 3c. ảnh máy (giấy phép tự do)
imf = os.path.join(d, "images.json")
imgs = json.load(open(imf, encoding="utf8")) if os.path.exists(imf) else {"schema": 1, "chips": [], "devices": [], "images": {}}
all_devs = [dv for j in list(parts.values()) + [auto] for dv in j.get("devices", [])]
todo = [dv for dv in all_devs if dv["id"] not in imgs["images"] and dv["id"] not in imgs.setdefault("none", {})][:50]
FREE = re.compile(r"^(CC[ -]|CC0|Public domain|PD|GFDL)", re.I)
def strip(h): return re.sub(r"<[^>]+>", "", h or "").strip()
if todo:
    try:
        r = wiki({"action": "query", "titles": "|".join(dv["name"].replace(" (rumored)", "") for dv in todo), "redirects": 1,
                  "prop": "pageimages", "piprop": "name|thumbnail", "pithumbsize": 480})["query"]
        redir = {x["from"]: x["to"] for x in r.get("redirects", [])} | {x["from"]: x["to"] for x in r.get("normalized", [])}
        pages = {p["title"]: p for p in r["pages"].values()}
        files = {}
        for dv in todo:
            nm = dv["name"].replace(" (rumored)", ""); t = redir.get(redir.get(nm, nm), redir.get(nm, nm))
            pg = pages.get(t)
            if pg and pg.get("pageimage") and pg.get("thumbnail"): 
                th = pg["thumbnail"]
                # chỉ nhận ảnh dọc/vuông (một máy), đúng bài của chính máy đó (không dùng ảnh chung cả dòng/ảnh nhiều máy)
                if th.get("width", 1) <= th.get("height", 1) * 1.05 and norm(pg["title"]) == norm(nm):
                    files[dv["id"]] = (pg["pageimage"], th["source"], pg["title"])
        if files:
            ii = wiki({"action": "query", "titles": "|".join("File:" + f for f, _, _ in files.values()), "prop": "imageinfo",
                       "iiprop": "extmetadata|url", "iiextmetadatafilter": "LicenseShortName|Artist|Credit"})["query"]
            meta = {}
            for pg in ii["pages"].values():
                info = (pg.get("imageinfo") or [{}])[0]
                if pg.get("imagerepository") == "shared": meta[pg["title"]] = info
            for did, (f, thumb, page) in files.items():
                info = meta.get("File:" + f.replace("_", " "))
                em = (info or {}).get("extmetadata", {})
                lic = strip(em.get("LicenseShortName", {}).get("value"))
                if info and FREE.match(lic):
                    imgs["images"][did] = {"url": thumb, "license": lic, "author": strip(em.get("Artist", {}).get("value"))[:80] or "Wikimedia Commons contributor",
                                           "page": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(page.replace(" ", "_")), "file": info.get("descriptionurl")}
                else: imgs["none"][did] = today.isoformat()
        for dv in todo:
            if dv["id"] not in imgs["images"]: imgs["none"].setdefault(dv["id"], today.isoformat())
        json.dump(imgs, open(imf, "w", encoding="utf8"), ensure_ascii=False, indent=1); changed = True
        print("ảnh:", len(imgs["images"]), "máy có ảnh tự do /", len(todo), "vừa dò")
    except Exception as e:
        print("bỏ qua ảnh:", e)

# 4. ghi và tăng phiên bản
if changed:
    for f, j in parts.items(): json.dump(j, open(f, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    ix = os.path.join(d, "index.json")
    if os.path.exists(ix):
        i = json.load(open(ix)); i["version"] = max(int(i["version"]) + 1, int(today.strftime("%Y%m%d")))
        i["files"] = sorted(os.path.basename(f) for f in glob.glob(os.path.join(d, "*.json")) if os.path.basename(f) not in SKIP | {"images.json"}) + (["images.json"] if os.path.exists(imf) else [])
        json.dump(i, open(ix, "w")); print("phiên bản", i["version"])
