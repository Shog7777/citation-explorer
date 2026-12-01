import json

import core

report = None


def read(path):
    global report
    report = core.load_report(path)
    return json.dumps({"papers": core.overview(report), "checks": core.checks(report)})


def prepare(number):
    title = core.get_title(report["references"][number])
    return json.dumps([title, core.openalex_url(title)])


def answer(number, results, problem):
    title = core.get_title(report["references"][number])

    def find(reference):
        if problem:
            raise RuntimeError(problem)
        return core.pick_match(json.loads(results), title)

    return json.dumps(core.explain(report, number, find))
