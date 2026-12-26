import base64, datetime as dt, html, json, os, pathlib, random, re, time, urllib.request

KEY = os.environ["GEMINI_API_KEY"]
MODEL = os.environ.get("MODEL") or "gemini-3.6-flash"
SUBJECTS = {"bio": "Biology", "chem": "Chemistry", "phy": "Physics",
            "maths": "Combined Maths", "ict": "ICT"}
DAYS_AHEAD = 8  # 5 subjects x 2 days, to stay within free limits
OUT = pathlib.Path("qotd.json")


KEYS = {"bio": r"bio|உயிரிய", "chem": r"chem|இரசாயன", "phy": r"phy|பௌதிக",
        "maths": r"math|கணித", "ict": r"\bict\b|information|தகவல்"}


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read(14_000_001)


def sources(code):
    # Drive links of the past-paper groups listed in the website itself
    page = pathlib.Path("physics.html").read_text(encoding="utf-8")
    out = []
    for sid, title, rows in re.findall(r'add\("(\w+)", "([^"]+)", `(.*?)`\)', page, re.S):
        if sid == code or (sid == "bio" and title.startswith("Past papers")):
            if re.search(r"paper|MCQ", title, re.I):
                out += [r.strip().split("|")[2:4] for r in rows.strip().split("\n")]
    return [x for x in out if len(x) == 2 and x[0] in ("f", "d")]


def pick_pdf(code):
    for _ in range(10):
        try:
            kind, ident = random.choice(sources(code))
            for _depth in range(5):
                if kind == "f":
                    data = get(f"https://drive.usercontent.google.com/download?id={ident}&export=download&confirm=t")
                    if data[:4] == b"%PDF" and len(data) <= 14_000_000:
                        return data
                    break
                page = get(f"https://drive.google.com/embeddedfolderview?id={ident}").decode("utf-8", "ignore")
                items = re.findall(r'href="https://drive\.google\.com/(file/d|drive/folders)/([\w-]+).*?flip-entry-title">(.*?)<', page, re.S)
                match = [i for i in items if re.search(KEYS[code], html.unescape(i[2]), re.I)]
                if not items:
                    break
                k, ident, _name = random.choice(match or items)
                kind = "f" if k == "file/d" else "d"
        except Exception as err:
            print("drive:", err)
    raise RuntimeError("no readable PDF found")


def ask(code, pdf, old):
    prompt = f"""You are a Sri Lankan G.C.E. A/L {SUBJECTS[code]} teacher.
Using the attached paper, write ONE new MCQ in the same syllabus and standard (do not copy a question word for word).
Write in Tamil, keeping technical terms in English in brackets. No LaTeX; use plain Unicode.
Solve it yourself twice and make sure exactly one option is correct.
The explanation must be detailed: the concept, the working step by step, and why each wrong option is wrong.
If the paper is not about {SUBJECTS[code]}, return {{"skip": true}}.
Do not repeat these: {json.dumps(old, ensure_ascii=False)}
Return JSON only: {{"q": "...", "o": ["5 options, no numbering"], "c": 1-5, "e": "..."}}"""
    body = {"contents": [{"parts": [
                {"inline_data": {"mime_type": "application/pdf",
                                 "data": base64.b64encode(pdf).decode()}},
                {"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json"}}
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": KEY})
    with urllib.request.urlopen(req, timeout=240) as r:
        parts = json.load(r)["candidates"][0]["content"]["parts"]
    x = json.loads("".join(p.get("text", "") for p in parts))
    assert len(x["o"]) == 5 and x["c"] in (1, 2, 3, 4, 5) and x["q"] and x["e"]
    return x


def main():
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else []
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date()
    failed = 0
    for i in range(DAYS_AHEAD):
        day = today + dt.timedelta(days=i)
        for code in SUBJECTS:
            if any(q.get("on") == day.isoformat() and q.get("s") == code for q in data):
                continue
            old = [q["q"][:100] for q in data if q.get("s") == code][-30:]
            try:
                x = ask(code, pick_pdf(code), old)
            except Exception as err:
                print(day, code, "failed:", repr(err))
                failed += 1
                continue
            finally:
                time.sleep(30)
            data.append({"id": f"qd-auto-{code}-{day}", "s": code, "t": "mcq", "m": "ta", "q": x["q"],
                         "o": x["o"], "c": x["c"], "e": x["e"], "on": day.isoformat()})
            OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            print(day, code, "added")
    if failed:
        raise SystemExit(f"{failed} day(s) failed")


main()
