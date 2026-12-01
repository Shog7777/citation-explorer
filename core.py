import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request
import zipfile
from xml.etree import ElementTree

STOP_WORDS = set("""a an the of and or in to for on with is are was were be been this that these those we our
it its by as from at can could which using used use based also their they than then such has have had
not but more most may when where how what who all any each other into over between both only one two
show shows shown paper propose proposed approach method model result however while there here et al
fig figure table section chapter study work""".split())

CITATION = r"\[\s*(\d{1,3}(?:\s*[,;–-]\s*\d{1,3})*)\s*\]"
NUMBERED = r"^(\d+(\.\d+)+|\d+)\.?\s+\S"
YEAR = r"(?:19|20)\d\d[a-z]?"
REFERENCES_HEADING = r"^((chapter\s+)?\d+(\.\d+)*\.?\s*)?(references|bibliography|works cited|المراجع|قائمة المراجع)$"
CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache.json")
KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "openalex_key.txt")


def clean(text):
    return " ".join(text.split())


def paragraph_text(element):
    from docx.oxml.ns import qn
    pieces = []
    for node in element.iter(qn("w:t"), qn("w:tab"), qn("w:br")):
        if node.tag == qn("w:t"):
            pieces.append(node.text or "")
        else:
            pieces.append(" ")
    return clean("".join(pieces))


def read_docx(path):
    import docx
    from docx.oxml.ns import qn
    document = docx.Document(path)
    styles = {s.style_id: s.name.lower() for s in document.styles}
    lines = []
    for element in document.element.body.iterchildren():
        if element.tag == qn("w:p"):
            style_node = element.find(qn("w:pPr") + "/" + qn("w:pStyle"))
            style = styles.get(style_node.get(qn("w:val")), "") if style_node is not None else ""
            text = paragraph_text(element)
            if not text or style.startswith("toc") or style.startswith("table of"):
                continue
            level = int(style.split()[-1]) if re.match(r"heading \d+$", style) else guess_level(text)
            lines.append((text, level))
        else:
            for row in element.iter(qn("w:tr")):
                cells = [paragraph_text(cell) for cell in row.iter(qn("w:tc"))]
                text = " | ".join(c for c in cells if c)
                if text:
                    lines.append((text, 0))
    return lines


def is_heading_number(text):
    if not re.match(r"^\d{1,2}(\.\d{1,2})*\.?$", text):
        return False
    parts = [int(x) for x in text.rstrip(".").split(".")]
    return 0 < parts[0] <= 15 and max(parts) <= 30


def read_pdf(path):
    import pymupdf
    lines = []
    with pymupdf.open(path) as pdf:
        for page in pdf:
            for block in page.get_text("blocks"):
                raw_lines = [clean(x) for x in block[4].split("\n")]
                raw_lines = [x for x in raw_lines if x and not re.match(r"^\d{1,4}$|^<image", x) or re.match(r"^\d$", x)]
                paragraph = ""
                i = 0
                while i < len(raw_lines):
                    text = raw_lines[i]
                    following = raw_lines[i + 1] if i + 1 < len(raw_lines) else ""
                    if is_heading_number(text) and re.match(r"^[A-Z][^.\[\]]{2,70}$", following):
                        text = text.rstrip(".") + " " + following
                        i += 1
                        level = text.split()[0].count(".") + 1
                    elif re.match(r"^(abstract|references|bibliography|introduction|conclusions?)$", text, re.I):
                        level = 1
                    else:
                        level = guess_level(text)
                    i += 1
                    if re.match(r"^\d{1,4}$", text):
                        continue
                    if level or re.match(r"^\[\d{1,3}\]", text):
                        if paragraph:
                            lines.append((paragraph, 0))
                            paragraph = ""
                    if level:
                        lines.append((text, level))
                    elif paragraph.endswith("-"):
                        paragraph = paragraph[:-1] + text
                    else:
                        paragraph = clean(paragraph + " " + text)
                if paragraph:
                    lines.append((paragraph, 0))
    return lines


def read_odt(path):
    space = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
    with zipfile.ZipFile(path) as archive:
        root = ElementTree.fromstring(archive.read("content.xml"))
    lines = []
    for element in root.iter():
        if element.tag not in (space + "h", space + "p"):
            continue
        text = clean("".join(element.itertext()))
        if not text:
            continue
        if element.tag == space + "h":
            level = int(element.get(space + "outline-level", "1"))
        else:
            level = guess_level(text)
        lines.append((text, level))
    return lines


def read_text(path):
    with open(path, "rb") as file:
        data = file.read()
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = data.decode("cp1256", errors="replace")
    lines = []
    paragraph = ""
    in_references = False
    for raw in content.splitlines():
        text = clean(raw)
        mark = re.match(r"^(#{1,6})\s+(.*)", text)
        if mark:
            text, level = mark.group(2).strip(" #*"), len(mark.group(1))
        else:
            level = guess_level(text) if text else 0
        is_references = bool(re.match(REFERENCES_HEADING, text.strip(" :*"), re.I))
        if not text or level or is_references or in_references:
            if paragraph:
                lines.append((paragraph, 0))
                paragraph = ""
            if text:
                lines.append((text.strip("*") if is_references else text, level))
            in_references = in_references or is_references
        else:
            paragraph = clean(paragraph + " " + text)
    if paragraph:
        lines.append((paragraph, 0))
    return lines


def guess_level(text):
    if len(text) > 90 or text.endswith((".", ",", ";")):
        return 0
    if re.match(r"^(chapter|الفصل)\s+\d+", text, re.I):
        return 1
    numbered = re.match(r"^(\d+(\.\d+)+)\.?\s+[A-Z\u0600-\u06FF]", text)
    if not numbered or re.search(CITATION, text):
        return 0
    parts = [int(x) for x in numbered.group(1).split(".")]
    if parts[0] > 15 or max(parts) > 30:
        return 0
    return len(parts)


def read_references(lines):
    for pattern in (r"^\[(\d{1,3})\]\s*(.*)", r"^(\d{1,3})[.)]\s+(.*)"):
        references = {}
        number = 0
        for text, level in lines:
            found = re.match(pattern, text)
            if found and int(found.group(1)) == number + 1:
                number += 1
                references[number] = found.group(2)
            elif level or re.match(r"^appendi", text, re.I):
                break
            elif number:
                references[number] = clean(references[number] + " " + text)
        if references:
            return references

    entries = []
    for text, level in lines:
        if level or re.match(r"^appendi", text, re.I):
            break
        entry = re.sub(r"^[-*•]\s+", "", text)
        if re.search(r"\b" + YEAR + r"\b|https?:|\bn\.d\.", entry):
            entries.append(entry)
        elif entries:
            entries[-1] = clean(entries[-1] + " " + entry)
    return {i + 1: e for i, e in enumerate(entries)}


def split_document(lines):
    start = None
    for i, (text, level) in enumerate(lines):
        if re.match(REFERENCES_HEADING, text.strip(" :"), re.I):
            start = i
    if start is None:
        raise ValueError("ما لقيت عنوان References أو المراجع في الملف.")

    sections = []
    chapter, section, sub = "", "Before the first heading", ""
    current = None
    headings = {}
    for text, level in lines[:start]:
        if level:
            headings = {k: v for k, v in headings.items() if k < level}
            headings[level] = text
            if re.match(r"^(chapter|الفصل)\s+\d+", text, re.I):
                chapter, section, sub = text, "", ""
            elif re.match(NUMBERED, text):
                section, sub = text, ""
            elif level == 1:
                chapter, section, sub = "", text, ""
            else:
                sub = text
            current = None
            continue
        if current is None:
            current = {"chapter": chapter, "section": section, "sub": sub,
                       "path": " ".join(headings.values()), "parts": []}
            sections.append(current)
        current["parts"].append(text)

    references = read_references(lines[start + 1:])
    if not references:
        raise ValueError("ما قدرت أقرأ قائمة المراجع تحت عنوان References.")
    return sections, references


def expand(group):
    numbers = []
    for part in re.split(r"[,;]", group):
        ends = [int(x) for x in re.split(r"[–-]", part) if x.strip()]
        if len(ends) == 2 and 0 < ends[1] - ends[0] < 30:
            numbers.extend(range(ends[0], ends[1] + 1))
        else:
            numbers.extend(ends)
    return numbers


def split_sentences(text):
    safe = re.sub(r"\b(al|e\.g|i\.e|vs|Fig|Eq|Sec|cf|approx)\.", lambda m: m.group(0).replace(".", "~"), text)
    parts = re.split(r"(?<=[.!?؟])\s+(?=[A-Z\[“؀-ۿ])", safe)
    return [p.replace("~", ".") for p in parts if p.strip()]


def author_year(reference):
    year = re.search(r"\((" + YEAR + r")[,)]", reference) or re.search(r"\b(" + YEAR + r")\b", reference)
    surname = re.match(r"^\s*([^,.(]+?)\s*(?:,|\(|\.\s)", reference)
    if not year or not surname:
        return None
    return surname.group(1), year.group(1)


def numbered_matches(sentence, references):
    matches = {}
    for found in re.finditer(CITATION, sentence):
        for number in expand(found.group(1)):
            matches.setdefault(number, []).append(found.group(0))
    return matches


def apa_matches(sentence, references):
    matches = {}
    for number, reference in references.items():
        pair = author_year(reference)
        if not pair:
            continue
        surname, year = pair
        pattern = (r"(?<!\w)(?<!& )(?<!and )" + re.escape(surname) +
                   r"(?!\w)[^();\d]{0,70}?(?:,\s*|\(\s*)(?:" + YEAR + r",\s*)*" + year + r"(?!\w)")
        for found in re.finditer(pattern, sentence):
            matches.setdefault(number, []).append(found.group(0))
    return matches


def find_citations(sections, references, matcher):
    citations = {}
    for section_id, section in enumerate(sections):
        for part in section["parts"]:
            sentences = [part] if " | " in part else split_sentences(part)
            for i, sentence in enumerate(sentences):
                for number, marks in sorted(matcher(sentence, references).items()):
                    following = ""
                    if i + 1 < len(sentences) and not matcher(sentences[i + 1], references):
                        following = sentences[i + 1]
                    citations.setdefault(number, []).append(
                        {"section_id": section_id, "sentence": sentence, "following": following,
                         "marks": sorted(set(marks))})
    return citations


READERS = {".docx": read_docx, ".pdf": read_pdf, ".odt": read_odt, ".txt": read_text, ".md": read_text}


def load_report(path):
    suffix = os.path.splitext(path)[1].lower()
    if suffix == ".doc":
        raise ValueError("ملفات Word القديمة (.doc) غير مدعومة. افتح الملف واحفظه بصيغة .docx.")
    if suffix not in READERS:
        raise ValueError("نوع الملف غير مدعوم. المدعوم: docx و pdf و odt و txt و md.")
    try:
        lines = READERS[suffix](path)
    except Exception:
        raise ValueError("تعذر فتح الملف. تأكد أنه سليم وغير محمي بكلمة مرور.")
    if sum(len(text) for text, level in lines) < 40:
        raise ValueError("ما لقيت نص في الملف. لو كان PDF مصور (سكان)، ارفع نسخة Word.")
    sections, references = split_document(lines)

    style = "numbered"
    citations = find_citations(sections, references, numbered_matches)
    if not any(number in citations for number in references):
        style = "apa"
        citations = find_citations(sections, references, apa_matches)
    if not any(number in citations for number in references):
        raise ValueError("ما قدرت أربط الاستشهادات داخل النص بقائمة المراجع (المدعوم: [1] أو نمط APA).")
    return {"sections": sections, "references": references, "citations": citations, "style": style}


def singular(word):
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "is", "us")):
        return word[:-1]
    return word


def tokenize(text):
    words = re.findall(r"[a-z؀-ۿ]{2,}", text.lower())
    words = [w for w in words if w not in STOP_WORDS]
    return [singular(w) for w in words]


def build_index(documents):
    index = {}
    for doc_id, text in enumerate(documents):
        for term in tokenize(text):
            postings = index.setdefault(term, {})
            postings[doc_id] = postings.get(doc_id, 0) + 1
    return index


def make_vector(text, index, total):
    counts = {}
    for term in tokenize(text):
        counts[term] = counts.get(term, 0) + 1
    vector = {}
    for term, tf in counts.items():
        idf = math.log10((total + 1) / (len(index.get(term, {})) + 1)) + 1
        vector[term] = (1 + math.log10(tf)) * idf
    length = math.sqrt(sum(w * w for w in vector.values()))
    return {t: w / length for t, w in vector.items()} if length else {}


def cosine(a, b):
    return sum(weight * b.get(term, 0) for term, weight in a.items())


def get_title(reference):
    apa = re.search(r"\(" + YEAR + r"[^)]*\)\.\s*(.+?[.?!])(?:\s|$)", reference)
    if apa:
        return apa.group(1).rstrip(".")
    quoted = re.findall(r"“(.+?)[,.]?”(?=[\s,.]|$)", reference) or re.findall(r'"(.{12,}?)[,.]?"', reference)
    if quoted:
        return max(quoted, key=len).strip(" “”\"")
    book = re.search(r"(?:^|and )(?:[A-Z]\. ?)+[\w-]+, ([^,]{8,}?)\. ", reference)
    if book:
        return book.group(1)
    parts = [p.strip() for p in re.split(r"(?<![A-Z])\.\s+", reference) if p.strip()]
    if len(parts) > 1 and len(parts[1].split()) > 1:
        return parts[1]
    return parts[0] if parts else reference


def words_of(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def openalex_url(title, key=""):
    query = " ".join(re.findall(r"[^\W_]+", title))[:250]
    params = {"filter": "title.search:" + query, "per-page": "5",
              "select": "title,publication_year,abstract_inverted_index,doi,id"}
    if key:
        params["api_key"] = key
    return "https://api.openalex.org/works?" + urllib.parse.urlencode(params)


def pick_match(results, title):
    wanted = words_of(title)
    matches = []
    for work in results:
        found = words_of(work.get("title") or "")
        if found and len(found & wanted) / len(found | wanted) >= 0.75:
            positions = []
            for word, places in (work.get("abstract_inverted_index") or {}).items():
                positions.extend((place, word) for place in places)
            matches.append({"title": work["title"], "year": work.get("publication_year"),
                            "url": work.get("doi") or work.get("id"),
                            "abstract": " ".join(word for _, word in sorted(positions))})
    matches.sort(key=lambda m: not m["abstract"])
    return matches[0] if matches else None


def search_openalex(title):
    key = os.environ.get("OPENALEX_API_KEY", "")
    if not key and os.path.exists(KEY_FILE):
        with open(KEY_FILE, encoding="utf-8-sig") as file:
            key = file.read().strip()
    with urllib.request.urlopen(openalex_url(title, key), timeout=30) as response:
        results = json.load(response)["results"]
    return pick_match(results, title)


def lookup(reference):
    cache = {}
    if os.path.exists(CACHE_FILE):
        with open(CACHE_FILE, encoding="utf-8") as file:
            cache = json.load(file)
    title = get_title(reference)
    if title not in cache:
        cache[title] = search_openalex(title)
        with open(CACHE_FILE, "w", encoding="utf-8") as file:
            json.dump(cache, file, ensure_ascii=False)
    return cache[title]


def why_cited(reference, section, sentence):
    place = section["path"].lower()
    if re.search(r"dataset|database|corpus|roboflow|mendeley data|zenodo", reference, re.I):
        return "مصدر بيانات: ذكرت لتوثيق مجموعة بيانات أو تسجيلات مرتبطة بالمشروع"
    if re.search(r"online\]|\bdocs\b|github|blog|license|rfc \d", reference, re.I):
        return "مرجع رسمي أو تقني (موقع، توثيق أداة، رخصة): ذكرت لتوثيق المعلومة من مصدرها"
    if re.search(r"limitation|research gap", place):
        return "ذكرت لتوضيح قصور الأعمال السابقة والفجوة اللي يعالجها مشروعكم"
    if re.search(r"comparative|comparison|baseline|comparator", place) or \
            re.search(r"\b(outperform|compared (to|with)|in contrast)", sentence, re.I):
        return "ذكرت للمقارنة"
    if re.search(r"metric|statistic|evaluation|success criteria", place):
        return "ذكرت كمرجع لطريقة التقييم أو التحليل الإحصائي"
    if re.search(r"related work", place):
        return "عمل سابق ضمن مراجعة الأدبيات: ذكرت لعرض ما توصل له الباحثون في هذا الموضوع"
    if re.search(r"theoretical background", place):
        return "خلفية نظرية: ذكرت لشرح مفهوم أو تقنية يقوم عليها الموضوع"
    if re.search(r"design|methodology|selection|justification|preparation|architecture", place):
        return "ذكرت لتبرير قرار في المنهجية أو التصميم"
    return "ذكرت كخلفية أو دليل يدعم الجملة"


def place_name(section):
    names = [section["chapter"], section["section"], section["sub"]]
    return " › ".join(n for n in names if n)


def explain(report, number, find_paper=lookup):
    if number not in report["references"]:
        raise ValueError(f"رقم المرجع لازم يكون من 1 إلى {len(report['references'])}.")
    reference = report["references"][number]
    sections = report["sections"]
    problem = ""
    try:
        paper = find_paper(reference)
    except Exception as error:
        paper = None
        problem = "تعذر الاتصال بـ OpenAlex (" + str(error)[:80] + ")"
    abstract = paper["abstract"] if paper else ""

    section_texts = [" ".join(s["parts"]) for s in sections]
    documents = section_texts + [abstract]
    index = build_index(documents)
    total = len(documents)
    abstract_sentences = [x for x in split_sentences(abstract) if "was published in" not in x] if abstract else []
    paper_vector = make_vector(abstract or get_title(reference), index, total)

    scored = sorted(range(len(abstract_sentences)),
                    key=lambda i: -cosine(make_vector(abstract_sentences[i], index, total), paper_vector))[:3]
    summary = " ".join(abstract_sentences[i] for i in sorted(scored))

    places = []
    for citation in report["citations"].get(number, []):
        section = sections[citation["section_id"]]
        section_vector = make_vector(section_texts[citation["section_id"]], index, total)
        sentence_vector = make_vector(citation["sentence"], index, total)
        shared = sorted(set(paper_vector) & (set(sentence_vector) | set(section_vector)),
                        key=lambda t: -paper_vector[t] * (sentence_vector.get(t, 0) + section_vector.get(t, 0)))
        closest = ""
        best = 0
        for sentence in abstract_sentences:
            score = cosine(make_vector(sentence, index, total), sentence_vector)
            if score > best:
                closest, best = sentence, score
        places.append({"chapter": section["chapter"] or "-",
                       "section": " › ".join(n for n in [section["section"], section["sub"]] if n) or "-",
                       "sentence": citation["sentence"], "following": citation["following"],
                       "why": why_cited(reference, section, citation["sentence"]),
                       "marks": citation["marks"],
                       "shared_words": shared[:6],
                       "similarity": round(cosine(paper_vector, section_vector), 2) if abstract else None,
                       "closest": closest})
    return {"number": number, "reference": reference, "title": paper["title"] if paper else get_title(reference),
            "found": bool(paper), "url": paper["url"] if paper else "", "summary": summary,
            "problem": problem, "places": places}


def overview(report):
    rows = []
    for number, reference in report["references"].items():
        found = report["citations"].get(number, [])
        names = [place_name(report["sections"][c["section_id"]]) for c in found]
        rows.append({"number": number, "title": get_title(reference), "reference": reference,
                     "places": list(dict.fromkeys(names)), "count": len(found)})
    return rows


def checks(report):
    references = report["references"]
    citations = report["citations"]
    chapters = {}
    for found in citations.values():
        for citation in found:
            section = report["sections"][citation["section_id"]]
            name = section["chapter"] or section["section"]
            chapters[name] = chapters.get(name, 0) + 1
    seen = {}
    duplicates = []
    for number, reference in references.items():
        key = " ".join(sorted(words_of(get_title(reference))))
        year = re.findall(r"\b" + YEAR + r"\b", reference)
        key += year[-1] if year else ""
        if key in seen:
            duplicates.append([seen[key], number])
        else:
            seen[key] = number
    missing = []
    if report["style"] == "numbered":
        missing = sorted(n for n in citations if n not in references and n > 0 and n <= len(references) + 20)
    return {"style": report["style"],
            "references": len(references),
            "citations": sum(len(v) for k, v in citations.items() if k in references),
            "uncited": [n for n in references if n not in citations],
            "missing": missing,
            "duplicates": duplicates,
            "chapters": [[name or "-", count] for name, count in chapters.items()]}


def show(result):
    print(f"\n[{result['number']}] {result['title']}")
    print("المرجع:", result["reference"])
    if result["summary"]:
        print("\nملخص الورقة:", result["summary"])
    else:
        print("\nملخص الورقة: غير متاح.", result["problem"])
    if not result["places"]:
        print("\nما لقيت لها ذكر في النص.")
    for place in result["places"]:
        print("\nالشابتر:", place["chapter"])
        print("السكشن:", place["section"])
        print("الجملة:", place["sentence"])
        print("ليش تم الاستشهاد (تقدير):", place["why"])
        print("كلمات الارتباط:", ", ".join(place["shared_words"]) or "-")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        sys.exit("Usage: python core.py report.docx [paper number]")
    report = load_report(sys.argv[1])
    print("عدد المراجع:", len(report["references"]))
    if len(sys.argv) > 2:
        show(explain(report, int(sys.argv[2])))
    else:
        while True:
            answer = input("\nاكتب رقم الورقة (أو q للخروج): ").strip()
            if answer.lower() == "q":
                break
            if not answer.isdigit():
                print("اكتب رقم فقط.")
                continue
            try:
                show(explain(report, int(answer)))
            except ValueError as error:
                print(error)
