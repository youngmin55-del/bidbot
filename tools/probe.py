"""설계공모 지침서 정보 추출 시험"""
import sys, os, json, datetime
sys.path.insert(0, ".")
import bidbot
K = os.environ.get("G2B_API_KEY", "")
api = bidbot.Api(K, bidbot.CFG["base_urls"], "입찰")
now = datetime.datetime.now(bidbot.KST)
bidbot.COMPE_CACHE = __import__("pathlib").Path("/tmp/ci.json")
d = json.loads((bidbot.DOCS / "data.json").read_text(encoding="utf-8"))
for i in [x for x in d["items"] if x.get("method") == "설계공모"]:
    it = bidbot.per_notice(api, bidbot.OP_LIST, {"bidNtceNo": i["no"], "bidNtceOrd": i.get("ord") or "000"}, now)
    it = it[0] if it else {}
    print(i["name"][:30], "|", json.dumps(bidbot.compe_info(it, now), ensure_ascii=False))
