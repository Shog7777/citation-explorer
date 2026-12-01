const $ = id => document.getElementById(id);
let papers = [];
let selected = 0;
let latest = 0;
let engine = null;
let checks = null;
let reading = 0;

async function startEngine() {
  const python = await loadPyodide();
  await python.loadPackage(["micropip", "lxml", "typing-extensions"]);
  await python.pyimport("micropip").install("python-docx==1.1.2");
  for (const name of ["core.py", "web.py"]) {
    const response = await fetch(name, { cache: "no-cache" });
    if (!response.ok) throw new Error("could not load " + name);
    python.FS.writeFile(name, await response.text());
  }
  return { python, glue: python.pyimport("web") };
}

function loadEngine() {
  if (!engine) engine = startEngine().catch(error => { engine = null; throw error; });
  return engine;
}

function pythonMessage(error) {
  const found = String(error.message).match(/ValueError: (.*)/);
  if (found) return found[1];
  const detail = String(error.message).trim().split("\n").pop().slice(0, 160);
  return "تعذر تشغيل التحليل. تأكد من الإنترنت ومن أن الملف سليم، وحدّث الصفحة وحاول مرة ثانية. (" + detail + ")";
}

async function searchPaper(number) {
  const { glue } = await loadEngine();
  const [title, url] = JSON.parse(glue.prepare(number));
  let results = null;
  let problem = "";
  try { results = localStorage.getItem("paper:" + title); } catch (error) {}
  if (!results) {
    try {
      const response = await fetch(url);
      if (response.status === 429) throw new Error("خلص الحد اليومي المجاني، ارجع بكرة");
      if (!response.ok) throw new Error("رمز الخطأ " + response.status);
      results = JSON.stringify((await response.json()).results);
      try { localStorage.setItem("paper:" + title, results); } catch (error) {}
    } catch (error) {
      problem = error instanceof TypeError ? "تأكد من الإنترنت" : error.message;
    }
  }
  return JSON.parse(glue.answer(number, results || "[]", problem));
}

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function highlight(sentence, marks) {
  const line = el("p");
  let rest = sentence;
  while (rest) {
    let first = -1;
    let found = "";
    for (const mark of marks) {
      const at = rest.indexOf(mark);
      if (at !== -1 && (first === -1 || at < first)) { first = at; found = mark; }
    }
    if (first === -1) { line.append(rest); break; }
    line.append(rest.slice(0, first), el("mark", found));
    rest = rest.slice(first + found.length);
  }
  return line;
}

function block(box, title, content) {
  box.append(el("h3", title), content);
}

function message(text, className) {
  const card = el("div", undefined, "card");
  card.append(el("p", text, className));
  $("result").replaceChildren(card);
}

function header(paper) {
  const card = el("div", undefined, "card");
  const top = el("div", undefined, "head-top");
  const title = el("h2");
  title.append(el("bdi", paper.title));
  top.append(el("span", paper.number, "badge"), title);
  card.append(top, el("p", paper.reference, "en soft"));

  const nav = el("div", undefined, "nav");
  const back = el("button", "السابقة");
  const next = el("button", "التالية");
  back.type = next.type = "button";
  back.disabled = paper.number === 1;
  next.disabled = paper.number === papers.length;
  back.addEventListener("click", () => ask(paper.number - 1));
  next.addEventListener("click", () => ask(paper.number + 1));
  nav.append(back, next);
  if (/^https?:\/\//.test(paper.url || "")) {
    const link = el("a", "افتح صفحة الورقة");
    link.href = paper.url; link.target = "_blank"; link.rel = "noopener";
    nav.append(link);
  }
  card.append(nav);
  return card;
}

function summary(paper) {
  const card = el("div", undefined, "card");
  let text = el("p", paper.summary, "en");
  if (!paper.summary && paper.problem) text = el("p", paper.problem, "error");
  else if (!paper.summary && paper.found) text = el("p", "الورقة موجودة، لكن ما فيه ملخص متاح لها.");
  else if (!paper.summary) text = el("p", "ما لقيتها في OpenAlex (غالباً موقع أو أداة أو عنوان مختلف).");
  block(card, "ملخص الورقة", text);
  return card;
}

function placeCard(place, number) {
  const card = el("article", undefined, "card");
  const section = el("p", undefined, "section");
  section.append(el("bdi", place.section));
  card.append(section);

  const quote = el("blockquote", undefined, "en");
  quote.append(highlight(place.sentence, place.marks));
  if (place.following) quote.append(el("p", place.following));
  card.append(quote);

  const why = el("div", undefined, "why");
  block(why, "ليش تم الاستشهاد (تقدير)", el("p", place.why));
  card.append(why);

  if (place.shared_words.length) {
    const chips = el("div", undefined, "chips");
    chips.append(...place.shared_words.map(word => el("span", word, "chip")));
    block(card, "ارتباطها بموضوع السكشن: كلمات مشتركة", chips);
    card.append(el("p", place.similarity === null
      ? "الكلمات من عنوان الورقة لأن ملخصها غير متاح."
      : "درجة التشابه بين الملخص والسكشن: " + place.similarity + " من 1", "soft"));
  } else {
    block(card, "ارتباطها بموضوع السكشن", el("p", "ما فيه كلمات مشتركة واضحة، فراجع الارتباط بنفسك."));
  }
  if (place.closest) {
    const more = el("details");
    more.append(el("summary", "أقرب جملة في ملخص الورقة"), el("p", place.closest, "en"));
    card.append(more);
  }
  return card;
}

function show(paper) {
  const parts = [header(paper), summary(paper)];
  if (!paper.places.length) parts.push(el("p", "ما لقيت لها ذكر في نص البحث.", "card"));
  let chapter = null;
  for (const place of paper.places) {
    if (place.chapter !== chapter) {
      chapter = place.chapter;
      const count = paper.places.filter(p => p.chapter === chapter).length;
      const title = el("h2", undefined, "chapter");
      title.append(el("bdi", chapter === "-" ? "بدون شابتر" : chapter), " (" + count + ")");
      parts.push(title);
    }
    parts.push(placeCard(place, paper.number));
  }
  $("result").replaceChildren(...parts);
}

function markSelected() {
  for (const row of $("papers").children) {
    const on = Number(row.dataset.number) === selected;
    row.setAttribute("aria-current", on);
    if (on) $("papers").scrollTop = row.offsetTop - $("papers").offsetTop - 60;
  }
}

async function ask(number) {
  view("papers");
  const turn = ++latest;
  selected = number;
  $("number").value = number;
  markSelected();
  message("جاري البحث عن الورقة…");
  if (!papers[number - 1]) {
    message("اكتب رقم مرجع من 1 إلى " + papers.length + ".", "error");
    return;
  }
  try {
    const data = await searchPaper(number);
    if (turn !== latest) return;
    show(data);
    if ($("result").getBoundingClientRect().top < 0 || innerWidth <= 820) $("result").scrollIntoView();
  } catch (error) {
    if (turn === latest) message(pythonMessage(error), "error");
  }
}

function list() {
  const query = $("search").value.trim().toLowerCase();
  const shown = papers.filter(p => (p.title + " " + p.places.join(" ")).toLowerCase().includes(query));
  $("papers").replaceChildren(...shown.map(paper => {
    const row = el("button", undefined, "row");
    row.type = "button";
    row.dataset.number = paper.number;
    const words = el("span");
    const title = el("bdi", paper.title, "row-title");
    title.dir = "auto";
    words.append(title, el("span", "عدد الأقسام: " + paper.places.length, "row-count"));
    row.append(el("span", paper.number, "badge"), words);
    row.addEventListener("click", () => ask(paper.number));
    return row;
  }));
  if (!shown.length) $("papers").append(el("p", "ما فيه مراجع مطابقة.", "soft"));
  markSelected();
}

function view(name) {
  $("overview").hidden = name !== "overview";
  $("work").hidden = name !== "papers";
  for (const tab of document.querySelectorAll("#tabs [data-view]")) {
    tab.setAttribute("aria-selected", tab.dataset.view === name);
  }
  if (name === "papers") markSelected();
}

function paperLinks(numbers) {
  const box = el("div", undefined, "links");
  for (const number of numbers) {
    const button = el("button", "[" + number + "]");
    button.type = "button";
    button.addEventListener("click", () => ask(number));
    box.append(button);
  }
  return box;
}

function bars(title, rows) {
  const card = el("div", undefined, "card");
  card.append(el("h3", title));
  const most = Math.max(1, ...rows.map(row => row[1]));
  for (const [name, count, number] of rows) {
    const line = el("div", undefined, "bar-row");
    let label = el("bdi", name);
    if (number) {
      label = el("button");
      label.type = "button";
      label.append(el("bdi", name));
      label.addEventListener("click", () => ask(number));
    }
    const track = el("div", undefined, "track");
    const fill = el("div", undefined, "fill");
    fill.style.width = (count / most * 100) + "%";
    track.append(fill);
    line.append(label, track, el("span", count));
    card.append(line);
  }
  return card;
}

function issue(box, title, content) {
  const part = el("div", undefined, "issue");
  part.append(el("p", title), content);
  box.append(part);
}

function overview() {
  const tiles = el("div", undefined, "tiles");
  for (const [value, label] of [
    [checks.references, "مرجع في القائمة"],
    [checks.citations, "مرة استشهاد"],
    [checks.references - checks.uncited.length, "مرجع مذكور في النص"],
    [checks.style === "apa" ? "APA" : "[1]", "نمط التوثيق"]]) {
    const tile = el("div", undefined, "tile");
    tile.append(el("strong", value), el("span", label, "soft"));
    tiles.append(tile);
  }

  const quality = el("div", undefined, "card");
  quality.append(el("h3", "فحص التوثيق"));
  if (checks.uncited.length) issue(quality, "مراجع في القائمة ما لقيت لها ذكر في النص:", paperLinks(checks.uncited));
  if (checks.missing.length) issue(quality, "أرقام مذكورة في النص وما لها مرجع في القائمة:", el("p", checks.missing.map(n => "[" + n + "]").join(" "), "error"));
  for (const pair of checks.duplicates) issue(quality, "مرجعين يظهر أنهم نفس العمل:", paperLinks(pair));
  if (!checks.uncited.length && !checks.missing.length && !checks.duplicates.length) quality.append(el("p", "ما لقيت ملاحظات."));

  const top = [...papers].sort((a, b) => b.count - a.count).slice(0, 5).filter(p => p.count);
  $("overview").replaceChildren(
    tiles, quality,
    bars("الاستشهادات حسب الشابتر", checks.chapters),
    bars("أكثر المراجع ذكراً", top.map(p => ["[" + p.number + "] " + p.title, p.count, p.number])));
}

function exportTable() {
  const cell = value => {
    const text = String(value);
    return '"' + (/^[=+\-@]/.test(text) ? "'" : "") + text.replaceAll('"', '""') + '"';
  };
  const rows = [["number", "title", "times cited", "sections", "reference"],
    ...papers.map(p => [p.number, p.title, p.count, p.places.join(" ; "), p.reference])];
  const file = new Blob(["\ufeff" + rows.map(r => r.map(cell).join(",")).join("\r\n")], { type: "text/csv" });
  const link = el("a");
  link.href = URL.createObjectURL(file);
  link.download = "citation-map.csv";
  link.click();
  URL.revokeObjectURL(link.href);
}

async function upload(file) {
  if (!file) return;
  const status = $("status");
  status.className = "";
  const kind = file.name.toLowerCase().split(".").pop();
  if (!["pdf", "docx", "odt", "txt", "md", "doc"].includes(kind)) {
    status.className = "error";
    status.textContent = "نوع الملف غير مدعوم. المدعوم: docx و pdf و odt و txt و md.";
    return;
  }
  if (file.size > 30 * 1024 * 1024) {
    status.className = "error";
    status.textContent = "الملف أكبر من 30 ميجا.";
    return;
  }
  const mine = ++reading;
  status.textContent = "جاري تجهيز الأداة وقراءة الملف… أول مرة تاخذ وقت أطول.";
  try {
    const { python, glue } = await loadEngine();
    if (mine !== reading) return;
    if (kind === "pdf") await python.loadPackage("pymupdf");
    python.FS.writeFile("report." + kind, new Uint8Array(await file.arrayBuffer()));
    try {
      const data = JSON.parse(glue.read("report." + kind));
      papers = data.papers;
      checks = data.checks;
    } finally {
      python.FS.unlink("report." + kind);
    }
    selected = 0;
    latest++;
    $("number").max = papers.length;
    $("number").value = $("search").value = "";
    $("drop").hidden = $("intro").hidden = true;
    $("change").hidden = $("tabs").hidden = false;
    status.textContent = file.name + " · عدد المراجع: " + papers.length;
    status.className = "soft";
    list();
    message("اكتب رقم الورقة، أو اخترها من القائمة.");
    overview();
    view("overview");
  } catch (error) {
    if (mine !== reading) return;
    status.className = "error";
    status.textContent = pythonMessage(error);
  }
}

for (const input of document.querySelectorAll(".file")) {
  input.addEventListener("change", () => {
    upload(input.files[0]);
    input.value = "";
  });
}
$("ask").addEventListener("submit", event => {
  event.preventDefault();
  ask(Number($("number").value));
});
$("search").addEventListener("input", list);
for (const tab of document.querySelectorAll("#tabs [data-view]")) {
  tab.addEventListener("click", () => view(tab.dataset.view));
}
$("export").addEventListener("click", exportTable);
$("print").addEventListener("click", () => print());
$("sample").addEventListener("click", async () => {
  const response = await fetch("sample.md", { cache: "no-cache" });
  upload(new File([await response.text()], "sample.md"));
});

for (const name of ["dragover", "drop"]) {
  document.addEventListener(name, event => {
    event.preventDefault();
    $("drop").classList.toggle("over", name === "dragover");
    if (name === "drop") upload(event.dataTransfer.files[0]);
  });
}
document.addEventListener("dragleave", () => $("drop").classList.remove("over"));
if (location.protocol === "file:") {
  const link = el("a", "افتحها من هنا");
  link.href = "https://shog7777.github.io/citation-explorer/";
  $("status").className = "error";
  $("status").append("الأداة ما تشتغل لو فتحت الملف مباشرة من الجهاز. ", link);
  $("drop").hidden = $("intro").hidden = true;
} else {
  loadEngine().catch(() => {});
}
