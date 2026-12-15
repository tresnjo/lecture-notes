"""Build anki-cards.json: every boxed item of the book as Anki card data.
Runs before every render (pre-render in _quarto.yml). The deck builder on the
front page (anki-builder.js) turns a selection of these into an .apkg file.

Card identities (guids), deck ids and the note type id are derived from the book,
the lecture file and the box id, so a re-downloaded deck updates cards in place."""
import hashlib, json, os, re, shutil, subprocess

BOOKS = {
    "functional-analysis": "Functional Analysis",
    "integration-theory": "Integration Theory",
    "noethers-wonderful-theorem": "Noether's Wonderful Theorem",
    "gravitation-and-cosmology": "Gravitation and Cosmology",
}
KINDS = {"definition": "definition", "theorem": "theorem", "proposition": "proposition",
         "lemma": "lemma", "corollary": "corollary", "example": "example", "remark": "remark"}

# Box ids follow the numbering, so inserting a box renumbers the ones after it and
# would hand their Anki history to a different card. When that happens, pin the
# moved box to its old id here (new id -> id used for its guid), so existing cards
# keep their review history and a new box gets a fresh card.
GUID_KEYS = {
    "functional-analysis": {
        # Lecture 4: Example 4.8 (dual of L^p) moved to Lecture 12, rest shifted down by one
        "r-4-8": "r-4-9", "r-4-9": "r-4-10", "r-4-10": "r-4-11",
        # Lecture 2: Definition 2.16 (Isometry) inserted, Examples 2.16-2.22 shifted up by one
        "r-2-16": "r-2-16:isometry", "r-2-17": "r-2-16", "r-2-18": "r-2-17", "r-2-20": "r-2-19", "r-2-21": "r-2-20", "r-2-22": "r-2-21", "r-2-23": "r-2-22",
        "Remark 2.19 ($C_b(\mathbb R)$ contains $C_c(\mathbb R)$ and is complete, but is not its completion)": "Remark 2.18 ($C_b(\mathbb R)$ contains $C_c(\mathbb R)$ and is complete, but is not its completion)",
        # Lecture 9: Proposition 9.1 (products of Banach spaces) added, rest shifted by one
        "r-9-1": "r-9-1:product-banach",
        "r-9-2": "r-9-1", "r-9-3": "r-9-2", "r-9-4": "r-9-3", "r-9-5": "r-9-4", "r-9-6": "r-9-5",
        "r-8-10": "r-8-9",                  # Volterra operator (was Example 8.9)
        "r-8-9": "r-8-9:continuous-bijection",  # Proposition 8.9, added later
        # Lecture 1 split into Preliminaries (Lecture 0) and Lecture 1
        "r-0-1": "r-1-25",
        "r-0-2": "r-1-26",
        "r-0-3": "r-1-12",
        "r-0-4": "r-0-4:injective-surjective",  # Theorem 0.4, added later; 0.4-0.13 shifted up by one
        "r-0-5": "r-1-6",
        "r-0-6": "r-1-7",
        "r-0-7": "r-1-8",
        "r-0-8": "r-1-15",
        "r-0-9": "r-1-16",
        "r-0-10": "r-0-9:compactness-lemma",  # Lemma 0.9, added later
        "r-0-11": "r-1-24",
        "r-0-12": "r-0-11", "r-0-13": "r-0-12", "r-0-14": "r-0-13",
        "r-1-6": "r-1-9",
        "r-1-7": "r-1-10",
        "r-1-8": "r-1-11",
        "r-1-9": "r-1-13",
        "r-1-10": "r-1-14",
        "r-1-11": "r-1-17",
        "r-1-12": "r-1-18",
        "r-1-13": "r-1-19",
        "r-1-14": "r-1-20",
        "r-1-15": "r-1-21",
        "r-1-16": "r-1-16:lp-spaces",
        "r-1-17": "r-1-22",
        "r-1-18": "r-1-23",
    },
}

def stable_id(*parts):
    return int(hashlib.sha1("::".join(parts).encode()).hexdigest()[:8], 16) + (1 << 30)

B91 = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!#$%&()*+,-./:;<=>?@[]^_`{|}~"
def guid_for(*values):
    n = int.from_bytes(hashlib.sha256("__".join(map(str, values)).encode()).digest()[:8], "big")
    out = ""
    while n > 0:
        out = B91[n % 91] + out
        n //= 91
    return out

CSS = r"""
.card { font-family: "Palatino Linotype", Palatino, "Book Antiqua", Georgia, serif;
        font-size: 19px; line-height: 1.5; color: #222; background: #fbf9f4;
        max-width: 46em; margin: 0 auto; padding: 0.6em 1em; text-align: left; }
.nightMode.card, .night_mode .card { color: #e8e4da; background: #23211d; }
.crumb { font-size: 13px; letter-spacing: 0.04em; text-transform: uppercase; color: #8a7a5c; margin-bottom: 0.6em; }
.title { font-weight: 700; }
.kind-definition .title { color: #3d5f8f; }
.kind-theorem .title, .kind-proposition .title, .kind-lemma .title, .kind-corollary .title { color: #8a5a1e; }
.kind-example .title { color: #6b4a7a; }
.kind-remark .title { color: #3d6b4f; }
.nightMode .kind-definition .title { color: #8fb0dd; }
.nightMode .kind-theorem .title, .nightMode .kind-proposition .title,
.nightMode .kind-lemma .title, .nightMode .kind-corollary .title { color: #d9b26b; }
.nightMode .kind-example .title { color: #c7a2d6; }
.nightMode .kind-remark .title { color: #93c7a6; }
.prompt { color: #8a7a5c; font-style: italic; margin-top: 0.4em; }
hr#answer { border: 0; border-top: 1px solid #d8cfbd; margin: 1em 0; }
img { max-width: 100%; background: #fff; border-radius: 4px; padding: 4px; }
.fig { text-align: center; margin: 0.6em 0; }
.fig .cap { font-size: 15px; color: #6f6656; }
table { border-collapse: collapse; margin: 0.5em 0; }
td, th { border: 1px solid #d8cfbd; padding: 3px 8px; }
"""

FIELDS = ["Front", "Back", "Book", "Lecture", "Kind", "Source"]
QFMT = '<div class="kind-{{Kind}}"><div class="crumb">{{Book}} · {{Lecture}}</div>{{Front}}</div>'
AFMT = '{{FrontSide}}<hr id="answer"><div class="kind-{{Kind}}">{{Back}}</div>'
MODEL_ID = stable_id("lecture-notes-model-v1")

def model_json():
    return {
        "css": CSS, "did": None, "id": str(MODEL_ID), "name": "Lecture Notes",
        "latexPre": "\\documentclass[12pt]{article}\n\\special{papersize=3in,5in}\n\\usepackage[utf8]{inputenc}\n\\usepackage{amssymb,amsmath}\n\\pagestyle{empty}\n\\setlength{\\parindent}{0in}\n\\begin{document}\n",
        "latexPost": "\\end{document}", "latexsvg": False, "mod": 0, "req": [[0, "any", [0]]],
        "sortf": 0, "tags": [], "type": 0, "usn": -1, "vers": [],
        "flds": [{"name": n, "ord": i, "font": "Liberation Sans", "media": [], "rtl": False,
                  "size": 20, "sticky": False} for i, n in enumerate(FIELDS)],
        "tmpls": [{"name": "Card", "ord": 0, "qfmt": QFMT, "afmt": AFMT, "bafmt": "", "bqfmt": "",
                   "bfont": "", "bsize": 0, "did": None}],
    }

def clean_md(md, media, img_dir):
    def fig(m):
        block = m.group(0)
        src = re.search(r'src="images/([^"]+-light\.svg)"', block)
        cap = block.split("```", 2)[-1].rsplit(":::", 1)[0].strip()
        if not src:
            return ""
        if os.path.exists(os.path.join(img_dir, src.group(1))):
            media.add(src.group(1))
        return f'\n\n<div class="fig"><img src="{src.group(1)}"><div class="cap">\n\n{cap}\n\n</div></div>\n\n'
    md = re.sub(r"::: \{#fig-[^}]*\}\n.*?\n:::\n?", fig, md, flags=re.S)
    # inline footnotes ^[...] become a parenthetical (no footnote section on a card)
    while "^[" in md:
        i = md.index("^["); d = 0
        for j in range(i + 1, len(md)):
            d += {"[": 1, "]": -1}.get(md[j], 0)
            if d == 0:
                break
        md = md[:i] + " (" + md[i + 2:j] + ")" + md[j + 1:]
    md = re.sub(r"\[\[[^\]]*\]\]\(#ref-\d+\)", "", md)
    md = re.sub(r"\(\[@fig-[^\]]*\]\)", "", md)
    md = re.sub(r"\[@fig-[^\]]*\]", "the figure", md)
    md = re.sub(r"\[([^\]]+)\]\((?:\.\./)?[^)\s]*(?:\.qmd|\.html)[^)]*\)", r"\1", md)
    md = re.sub(r"\[([^\]]+)\]\(#[^)]*\)", r"\1", md)
    return md.strip()

def block_end(lines, start):
    depth, j = 1, start
    while j < len(lines) and depth:
        if re.match(r"^::: ?\{", lines[j]):
            depth += 1
        elif lines[j].strip() == ":::":
            depth -= 1
        j += 1
    return j

def parse_boxes(text):
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        m = re.match(r"^::: \{(#r-[\d-]+ )?\.callout-\w+ \.(definition|theorem|lemma|proposition|corollary|example|remark)-box\}", lines[i])
        if not m:
            i += 1
            continue
        box_id = (m.group(1) or "").strip().lstrip("#")
        j = block_end(lines, i + 1)
        inner, i = lines[i + 1:j - 1], j
        k = next((n for n, l in enumerate(inner) if l.startswith("#### ")), None)
        if k is None:
            continue
        head = re.sub(r"\s*\[\[[^\]]*\]\]\(#ref-\d+\)", "", inner[k][5:]).strip()
        nm = re.match(r"\*\*([^*]+)\*\*\s*(.*)", head)
        label, rest = (nm.group(1), nm.group(2)) if nm else (head, "")
        rest = rest.strip().rstrip(".").strip()
        title = label + (" " + rest if rest else "")
        kind = KINDS.get(label.split()[0].lower(), "theorem")
        body, proof, pkind, keep, n = inner[k + 1:], None, None, [], 0
        while n < len(body):
            if re.match(r"^::: \{\.callout-note \.proof-box", body[n]):
                e = block_end(body, n + 1)
                pl = body[n + 1:e - 1]
                h = next((q for q, l in enumerate(pl) if l.startswith("#### ")), None)
                pkind = "solution" if h is not None and "Solution" in pl[h] else "proof"
                proof = "\n".join(pl[h + 1:] if h is not None else pl)
                n = e
                continue
            keep.append(body[n])
            n += 1
        yield box_id, kind, title, "\n".join(keep), proof, pkind

SPLIT = '<!--ANKISPLIT-->'
def md_batch(fragments):
    cmd = ["quarto", "pandoc"] if shutil.which("quarto") else ["pandoc"]
    src = ("\n\n" + SPLIT + "\n\n").join(fragments)
    out = subprocess.run(cmd + ["-f", "markdown", "-t", "html", "--mathjax", "--wrap=none"],
                         input=src, capture_output=True, text=True, check=True).stdout
    parts = [p.strip() for p in out.split(SPLIT)]
    assert len(parts) == len(fragments), (len(parts), len(fragments))
    return parts

def main():
    book_dir = os.getcwd()
    slug = os.path.basename(book_dir)
    book = BOOKS.get(slug, slug)
    img_dir = os.path.join(book_dir, "images")
    files = re.findall(r"(lecture-\d+\.qmd)", open("_quarto.yml").read())
    lectures, raw, media_all, seen = [], [], set(), {}
    for f in files:
        text = open(f).read()
        lnum = int(re.search(r"\d+", f).group())
        ltitle = (re.search(r'^title:\s*"(.*)"', text, re.M) or re.search(r'^#\s+(.*?)\s*\{\.unnumbered\}', text, re.M)).group(1)
        ltitle = re.sub(r'^\d+[\s\u00a0]+', '', ltitle)  # a manually numbered heading, e.g. "13  Pairings"
        lectures.append({"num": lnum, "title": ltitle, "deck_id": stable_id(slug, f),
                         "deck_name": f"{book}::{lnum:02d} {ltitle}"})
        for box_id, kind, title, body, proof, pkind in parse_boxes(text):
            media = set()
            key = box_id or title
            seen[key] = seen.get(key, 0) + 1
            if seen[key] > 1:
                key = f"{key}:{seen[key]}"
            raw.append((lnum, ltitle, key, kind, title,
                        clean_md(body, media, img_dir),
                        clean_md(proof, media, img_dir) if proof else None, pkind, media))
            media_all |= media
    # one pandoc call for everything
    frags = []
    for r in raw:
        frags += [f"**{r[4]}**", r[5] or "&nbsp;", r[6] or "&nbsp;"]
    html_parts = md_batch(frags)
    cards = []
    for idx, (lnum, ltitle, key, kind, title, body, proof, pkind, media) in enumerate(raw):
        t_html, b_html, p_html = html_parts[3 * idx:3 * idx + 3]
        t_html = t_html.replace("<p>", '<div class="title">', 1).replace("</p>", "</div>", 1)
        ckind = kind if kind in ("definition", "example", "remark") else "theorem"
        lecture = f"Lecture {lnum}: {ltitle}"
        common = [book, lecture, ckind, f"{slug}#{key}"]
        tags = [slug, f"lecture-{lnum:02d}", kind]
        base = {"lecture": lnum, "kind": kind, "media": sorted(media)}
        gkey = GUID_KEYS.get(slug, {}).get(key, key)
        if kind == "example" and proof and pkind == "solution":
            cards.append(dict(base, guid=guid_for(slug, gkey, "card"), proof=False, tags=tags,
                              fields=[t_html + b_html, p_html] + common))
            continue
        front = t_html + ('<div class="prompt">State it.</div>' if kind not in ("example", "remark") else "")
        back = b_html + (p_html if kind == "example" and proof else "")
        cards.append(dict(base, guid=guid_for(slug, gkey, "card"), proof=False, tags=tags,
                          fields=[front, back] + common))
        if proof and kind not in ("example", "remark", "definition"):
            front2 = t_html.replace('<div class="title">', '<div class="title">Prove: ', 1) + b_html
            cards.append(dict(base, guid=guid_for(slug, gkey, "proof"), proof=True, tags=tags + ["proof"],
                              fields=[front2, p_html] + common))
    for c in cards:
        sf = re.sub(r"<[^>]+>", "", c["fields"][0])
        c["sfld"] = sf
        c["csum"] = int(hashlib.sha1(sf.encode()).hexdigest()[:8], 16)
    data = {"book": book, "slug": slug, "model": model_json(), "lectures": lectures, "cards": cards}
    with open("anki-cards.json", "w") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    print(f"anki-cards.json: {len(cards)} cards, {len(lectures)} lectures, {len(media_all)} images")

main()
