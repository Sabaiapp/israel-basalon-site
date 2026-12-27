#!/usr/bin/env python3
"""Full episode lists for the programme library, from the official YouTube Data API.

Reads the catalogue (shows.json) and writes one small file per show, <playlistId>.json, plus index.json:
  {"version": 1, "updated": "2026-12-27", "episodes": [["videoId", "title", minutes, openAbroad 1/0], ...]}
YouTube lets us keep this data for 30 days at most (Developer Policies III.E.4.d): run it again before that. The app ignores older files.

The key comes from the YT_KEY environment variable and is never printed or written. Cost: about 3 units a show, of 10,000 free a day.
  YT_KEY=... python3 episodes.py shows.json out/
"""
import datetime, json, os, re, sys, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

API = os.environ.get("YT_API", "https://www.googleapis.com/youtube/v3/")  # another address only for tests
MAX = 300  # episodes a show: the top of its playlist
# "Open abroad" = allowed in every one of the countries where most Israelis abroad live.
ABROAD = {"US", "CA", "GB", "FR", "DE", "AU", "NL", "BE", "IT", "ES", "CH", "AR", "BR", "MX", "ZA", "TH"}


def call(what, **params):
    req = urllib.request.Request(API + what + "?" + urllib.parse.urlencode(params), headers={"X-Goog-Api-Key": os.environ["YT_KEY"]})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def minutes(iso):
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    sec = ((d * 24 + h) * 60 + mi) * 60 + s
    return max(1, round(sec / 60)) if sec else 0  # 0 = has not been broadcast yet


def open_abroad(video):
    r = video["contentDetails"].get("regionRestriction") or {}
    if "allowed" in r:
        return ABROAD <= set(r["allowed"])
    return not ABROAD & set(r.get("blocked", []))


def show(playlist):
    ids, page = [], None
    while len(ids) < MAX:
        r = call("playlistItems", part="contentDetails", playlistId=playlist, maxResults=50, **({"pageToken": page} if page else {}))
        ids += [i["contentDetails"]["videoId"] for i in r["items"]]
        page = r.get("nextPageToken")
        if not page:
            break
    ids = list(dict.fromkeys(ids))[:MAX]
    found = {}
    for i in range(0, len(ids), 50):
        # A private or deleted video is simply missing from the answer.
        for v in call("videos", part="snippet,contentDetails,status", id=",".join(ids[i:i + 50]), maxResults=50)["items"]:
            found[v["id"]] = v
    out = []
    for i in ids:
        v = found.get(i)
        if not v or not v["status"].get("embeddable") or v["status"].get("privacyStatus") == "private":
            continue
        m = minutes(v["contentDetails"].get("duration"))
        if m:
            out.append([i, v["snippet"]["title"].strip(), m, int(open_abroad(v))])
    return out


def main(catalogue, folder):
    if not os.environ.get("YT_KEY"):
        sys.exit("YT_KEY is missing")
    shows = [w for s in json.load(open(catalogue, encoding="utf-8"))["shelves"] for w in s["shows"]]
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()

    def one(w):
        try:
            return show(w["playlist"])
        except urllib.error.HTTPError as e:
            return "HTTP %d" % e.code  # 403 = the key or the quota, 404 = the playlist is gone
        except Exception as e:
            return type(e).__name__

    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(one, shows))
    bad = [w["name"] + ": " + (g or "no episodes") for w, g in zip(shows, got) if isinstance(g, str) or not g]
    for b in bad:
        print("!", b)
    if len(bad) * 5 > len(shows):
        sys.exit("Too many shows failed: nothing written")
    os.makedirs(folder, exist_ok=True)
    index = {}
    for w, g in zip(shows, got):
        if isinstance(g, str) or not g:
            continue  # the app falls back to YouTube's public feed
        with open(os.path.join(folder, w["playlist"] + ".json"), "w", encoding="utf-8") as f:
            json.dump({"version": 1, "updated": today, "episodes": g}, f, ensure_ascii=False, separators=(",", ":"))
        abroad = sum(e[3] for e in g)
        index[w["playlist"]] = [len(g), abroad]
        hint = "" if w["world"] == (abroad >= 0.75 * len(g)) else "   <- check \"world\" in shows.json"
        print("%4d episodes, %4d open abroad  %s%s" % (len(g), abroad, w["name"], hint))
    with open(os.path.join(folder, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"version": 1, "updated": today, "shows": index}, f)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
