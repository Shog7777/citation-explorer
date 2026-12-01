# Citation Explorer

[![tests](https://github.com/Shog7777/citation-explorer/actions/workflows/tests.yml/badge.svg)](https://github.com/Shog7777/citation-explorer/actions/workflows/tests.yml)

**Try it:** https://shog7777.github.io/citation-explorer/

أداة للطلاب: ترفع بحثك، وتشوف كل مرجع وين انذكر (الشابتر والسكشن والجملة)، وملخص الورقة، وليش غالباً تم الاستشهاد فيها.

For every reference in a paper or thesis, Citation Explorer shows where it is cited, the citing sentences,
a summary taken from the paper's abstract, the words that link it to the section, and an estimate of why it
was cited. The interface is in Arabic.

![Overview of a sample report](docs/overview.png)

## Features

- Reads **Word (.docx), PDF, OpenDocument (.odt), Markdown and plain text**
- **Numbered** citations (`[3]`, `[1, 2]`, `[4-7]`) and basic **APA** author-year citations
- Overview: counts, citations per chapter, most cited references
- Citation checks: references never cited, cited numbers with no reference, likely duplicates
- Search, CSV export, print view, dark mode, phone layout
- Private: the file is processed inside the browser. Only the title of a reference you open is sent to
  [OpenAlex](https://openalex.org)

## How it works

The page runs Python in the browser with [Pyodide](https://pyodide.org), so there is no server.

| Step | Where |
| --- | --- |
| Read the file and keep headings and tables | `core.py` |
| Split sections and the reference list | `core.py` |
| Match in-text citations to references | `core.py` |
| Inverted index, TF-IDF and cosine similarity, without scikit-learn | `core.py` |
| Interface | `index.html`, `app.js`, `style.css` |

## Run locally

```
python -m http.server 8000
```

Then open http://localhost:8000. Opening `index.html` directly from disk does not work.

## Tests

```
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

The tests build small invented documents in each supported format.

## Limitations

- Results depend on the document. Word files with heading styles give the most accurate sections.
- Scanned PDFs have no text and cannot be read. PDF reading is less accurate than Word.
- APA matching covers common forms such as `(Smith, 2020)` and `Smith et al. (2020)`.
- The summary is copied from the abstract; some references (websites, tools) have none.
- The reason for citing is a rule-based estimate, not an understanding of the paper.
- OpenAlex allows a limited number of free lookups per day for each network.
- The first visit needs an internet connection and takes longer while Python loads.

## Credits

Pyodide, python-docx, PyMuPDF and OpenAlex. Built with the help of an AI coding assistant.
