#!/usr/bin/env python3
"""Bổ sung ảnh máy từ cửa hàng chính hãng trên AliExpress (Affiliate API) cho máy chưa có ảnh Wikimedia.

Chạy sau auto_update.py:  python aliexpress_photos.py <thư mục data>
Khoá đọc từ biến môi trường ALIEXPRESS_APP_KEY / ALIEXPRESS_APP_SECRET (GitHub secret) - KHÔNG ghi ra file/log.
Không có khoá -> bỏ qua, không lỗi. Chỉ lấy: tên cửa hàng + link ảnh (không lấy giá/link bán).
Chỉ nhận ảnh khi cửa hàng là official/flagship/<hãng> store và tiêu đề có đủ tên máy.
"""
import json, os, re, sys, time, hmac, hashlib, datetime, glob, urllib.request, urllib.parse

KEY, SECRET = os.environ.get("ALIEXPRESS_APP_KEY", ""), os.environ.get("ALIEXPRESS_APP_SECRET", "")
if not KEY or not SECRET:
    print("AliExpress: không có khoá, bỏ qua"); sys.exit(0)

d = sys.argv[1] if len(sys.argv) > 1 else "."
MAX_TRY = 25
today = datetime.date.today()


def call(method, params):
    p = {"app_key": KEY, "method": method, "sign_method": "sha256", "timestamp": str(int(time.time() * 1000)),
         "format": "json", "v": "2.0", **params}
    base = "".join(k + p[k] for k in sorted(p))
    p["sign"] = hmac.new(SECRET.encode(), base.encode(), hashlib.sha256).hexdigest().upper()
    req = urllib.request.Request("https://api-sg.aliexpress.com/sync", urllib.parse.urlencode(p).encode(),
                                 {"content-type": "application/x-www-form-urlencoded;charset=utf-8"})
    return json.load(urllib.request.urlopen(req, timeout=30))


def norm(s): return re.sub(r"[^a-z0-9]", "", s.lower())


imf = os.path.join(d, "images.json")
if not os.path.exists(imf):
    print("chưa có images.json"); sys.exit(0)
imgs = json.load(open(imf, encoding="utf8"))
imgs.setdefault("images", {}); imgs.setdefault("none", {})
devs = []
for f in glob.glob(os.path.join(d, "*.json")):
    if os.path.basename(f) in {"index.json", "candidates.json", "images.json"}: continue
    devs += json.load(open(f, encoding="utf8")).get("devices", [])
todo = [x for x in devs if x["id"] not in imgs["images"]
        and x.get("status") != "rumor" and imgs["none"].get(x["id"], "") != "ali:" + today.strftime("%Y-%m")][:MAX_TRY]
got = 0
for dv in todo:
    try:
        r = call("aliexpress.affiliate.product.query", {
            "keywords": dv["name"], "page_size": "20", "target_currency": "USD", "target_language": "EN", "ship_to_country": "US"})
        prods = (r.get("aliexpress_affiliate_product_query_response", {}).get("resp_result", {})
                 .get("result", {}).get("products", {}).get("product", []))
        if not prods and not globals().get("_told"):  # in lý do một lần (mã lỗi, không in khoá)
            _told = True
            er = r.get("error_response") or {}
            rr = r.get("aliexpress_affiliate_product_query_response", {}).get("resp_result", {})
            print("AliExpress: không có sản phẩm cho", dv["name"], "| error:", er.get("code"), er.get("sub_code") or er.get("msg"), "| resp:", rr.get("resp_code"), rr.get("resp_msg"))
        elif prods and not globals().get("_shops"):
            _shops = True; print("AliExpress: ví dụ cửa hàng:", [p.get("shop_name", "")[:40] for p in prods[:5]])
        want = norm(dv["name"])
        for p in prods:
            shop, title, img = p.get("shop_name", ""), p.get("product_title", ""), p.get("product_main_image_url", "")
            brand = norm(dv.get("brand", dv["name"].split()[0]))
            if not img.startswith("https://") or want not in norm(title): continue
            if not re.search(r"official|flagship", shop, re.I) or brand not in norm(shop): continue
            if re.search(r"case|cover|glass|protector|film|charger|cable|strap|holder", title, re.I): continue
            imgs["images"][dv["id"]] = {"url": img, "license": "Ảnh cửa hàng chính hãng trên AliExpress",
                                        "author": shop[:80], "page": "https://www.aliexpress.com", "file": ""}
            got += 1; break
        else:
            imgs["none"][dv["id"]] = "ali:" + today.strftime("%Y-%m")  # tháng sau thử lại
    except Exception as e:
        print("AliExpress lỗi:", type(e).__name__, str(e)[:80]); break  # không in khoá/URL có chữ ký
    time.sleep(1.5)
print("AliExpress: thêm", got, "ảnh /", len(todo), "máy đã dò")
if got or todo:
    json.dump(imgs, open(imf, "w", encoding="utf8"), ensure_ascii=False, indent=1)
if got:
    ix = os.path.join(d, "index.json")
    if os.path.exists(ix):
        i = json.load(open(ix)); i["version"] = max(int(i["version"]) + 1, int(today.strftime("%Y%m%d")))
        json.dump(i, open(ix, "w")); print("phiên bản", i["version"])
