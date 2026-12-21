"""Trình tự động cập nhật danh sách máy (chạy hằng tuần bằng GitHub Actions trong kho batterytruth-data).
Việc nó LÀM TỰ ĐỘNG (an toàn, không bịa số liệu):
  1. Máy "upcoming" có ngày ra mắt đã qua -> đổi sang "released".
  2. Kiểm tra dữ liệu hợp lệ (mỗi máy trỏ tới chip có thật). Hỏng thì dừng, không đăng.
  3. Dò Wikipedia tìm máy mới ra mắt chưa có trong danh sách -> ghi vào candidates.json để xem xét.
  4. Có thay đổi thì tăng số phiên bản trong index.json (app tự tải bản mới).
Việc nó KHÔNG làm: tự điền thông số máy mới (cần kiểm nguồn chính thức, xem docs/CAP-NHAT-DANH-SACH-MAY.md).
Chạy:  python auto_update.py <thư mục chứa các file json>"""
import json, glob, os, re, sys, datetime, urllib.request, urllib.parse

d = sys.argv[1] if len(sys.argv) > 1 else "."
today = datetime.date.today()
SKIP = {"index.json", "candidates.json"}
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
cats = [f"Category:Mobile phones introduced in {y}" for y in (today.year - 1, today.year, today.year + 1)] + \
       [f"Category:Tablet computers introduced in {y}" for y in (today.year - 1, today.year, today.year + 1)]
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

# 4. ghi và tăng phiên bản
if changed:
    for f, j in parts.items(): json.dump(j, open(f, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    ix = os.path.join(d, "index.json")
    if os.path.exists(ix):
        i = json.load(open(ix)); i["version"] = max(int(i["version"]) + 1, int(today.strftime("%Y%m%d")))
        json.dump(i, open(ix, "w")); print("phiên bản", i["version"])
