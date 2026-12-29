"""The report format, and the code that checks every claim against the evidence."""

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict

NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?![\w])")
# Codes and dates contain digits but are not amounts or counts.
NOT_NUMBERS = re.compile(
    r"\b(?:ACC|NAME|TXN|ALERT|ACCOUNT|GRAPH|RULE)-[\w-]+|\b\d{4}-\d{2}-\d{2}(?:[T ][\d:.]+)?"
    r"|\b\d{1,2}(?:st|nd|rd|th)?(?:\s*(?:-|to|and|–)\s*\d{1,2})? (?:Sep|September)(?: \d{4})?"
    r"|\b(?:Sep|September) \d{1,2}(?:, \d{4})?"
)
# Counts written as words must be checked too. "One" and "two" are left out, because phrases
# such as "one day" and "two-way" are not counts.
UNITS = "three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen"
UNITS = {w: n for n, w in enumerate((UNITS + " seventeen eighteen nineteen").split(), start=3)}
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
TENS = {word: 10 * n for n, word in enumerate(TENS, start=2)}
SMALL = {"one": 1, "two": 2} | UNITS
WORDS = re.compile(
    rf"\b(?:({'|'.join(TENS)})(?:[- ]({'|'.join(SMALL)}))?|({'|'.join(UNITS)}))\b", re.IGNORECASE
)
RULE_WORDS = re.compile(r"\b(?:RBI|Reserve Bank|PMLA|KYC Directions?|Master Directions?)\b", re.I)
# Names of our own alert rules. RBI does not use them, so no RBI passage can support them.
ALERT_RULES = re.compile(
    r"\b(?:FAN_IN|FAN_OUT|PASS_THROUGH)\b|\b(?:fan[- ]?(?:in|out)|pass[- ]through) rule", re.I
)
# Naming a laundering method is an accusation, so the cited evidence must name it too.
METHODS = re.compile(r"\b(struc)tur(?:ing|ed)\b|\b(smurf)|\b(layer)(?:ing|ed)\b|\b(mule)s?\b", re.I)
# "(ACC-002 to ACC-008)" means nothing once the codes are swapped back to real account numbers.
CODE_RANGE = re.compile(r"\s*\(ACC-\d+ (?:to|through|-|–) ACC-\d+\)")


class Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Finding(Base):
    claim: str
    citations: list[str]


class Report(Base):
    recommendation: Literal["CLOSE", "ESCALATE"]
    confidence: Literal["low", "medium", "high"]
    summary: str
    reasons_to_escalate: list[Finding]
    reasons_to_close: list[Finding]
    missing_information: list[str]

    @property
    def findings(self) -> list[Finding]:
        return self.reasons_to_escalate + self.reasons_to_close


def numbers_in(text: str) -> list[float]:
    text = NOT_NUMBERS.sub(" ", text)
    digits = [float(match.replace(",", "")) for match in NUMBER.findall(text)]
    words = [
        float(UNITS[unit.lower()] if unit else TENS[ten.lower()] + SMALL.get(one.lower(), 0))
        for ten, one, unit in WORDS.findall(text)
    ]
    return digits + words


def _supported(number: float, known: list[float]) -> bool:
    """True if the number is in the evidence, allowing for rounding and percentages."""
    for value in known:
        for candidate in (value, value * 100):
            if abs(number - candidate) <= max(0.01 * abs(candidate), 0.005):
                return True
            # "5.7 million" written for 5,738,987
            if any(abs(number * unit - candidate) <= 0.01 * candidate
                   for unit in (1e3, 1e6, 1e9) if candidate >= unit):  # fmt: skip
                return True
    return False


def check_finding(finding: Finding, evidence: dict) -> str | None:
    """Return what is wrong with a claim, or None when it is supported."""
    if not finding.citations:
        return "has no citation"
    unknown = [c for c in finding.citations if c not in evidence]
    if unknown:
        return f"cites evidence that does not exist: {', '.join(unknown)}"
    if RULE_WORDS.search(finding.claim) and not any(
        evidence[c]["kind"] == "rule" for c in finding.citations
    ):
        return "mentions a regulation but does not cite a rule passage"
    if any(evidence[c]["kind"] == "rule" for c in finding.citations):
        if ALERT_RULES.search(finding.claim):
            return "cites an RBI passage for one of our own alert rules, which RBI does not have"
        if not RULE_WORDS.search(finding.claim):
            return "cites an RBI passage but does not say what RBI asks for"
    cited = " ".join(json.dumps(evidence[c]["data"], default=str) for c in finding.citations)
    stems = {stem.lower() for match in METHODS.findall(finding.claim) for stem in match if stem}
    if any(stem not in cited.lower() for stem in stems):
        return "names a laundering method that the cited evidence does not mention"
    known = numbers_in(cited)
    # Citing five transactions also supports the count "five".
    known.append(float(len(set(finding.citations))))
    wrong = [n for n in numbers_in(finding.claim) if not _supported(n, known)]
    if wrong:
        shown = ", ".join(f"{n:g}" for n in wrong)
        return f"uses numbers that are not in the cited evidence: {shown}"
    return None


def check_report(report: Report, evidence: dict) -> list[str]:
    problems = []
    for finding in report.findings:
        if problem := check_finding(finding, evidence):
            problems.append(f'Claim "{finding.claim}" {problem}.')
    known = numbers_in(json.dumps([e["data"] for e in evidence.values()], default=str))
    if wrong := [n for n in numbers_in(report.summary) if not _supported(n, known)]:
        shown = ", ".join(f"{n:g}" for n in wrong)
        problems.append(f"The summary uses numbers that are not in any evidence: {shown}.")
    if not report.findings:
        problems.append("The report has no cited findings.")
    return problems


def drop_code_ranges(report: Report) -> Report:
    return report.model_copy(
        update={
            "summary": CODE_RANGE.sub("", report.summary),
            "missing_information": [CODE_RANGE.sub("", m) for m in report.missing_information],
        }
    )


def note_missing_rules(report: Report, evidence: dict) -> Report:
    """Say so when no rule was found. The LLM forgets this, so the code does not ask it."""
    has_rules = any(item["kind"] == "rule" for item in evidence.values())
    if has_rules or any(RULE_WORDS.search(line) for line in report.missing_information):
        return report
    missing = [*report.missing_information, "No RBI rule passage was found for this case."]
    return report.model_copy(update={"missing_information": missing})


def remove_unsupported(report: Report, evidence: dict) -> tuple[Report, int]:
    """Last resort: delete claims that failed. With nothing left, a human must look."""

    def keep(findings: list[Finding]) -> list[Finding]:
        return [f for f in findings if check_finding(f, evidence) is None]

    escalate, close = keep(report.reasons_to_escalate), keep(report.reasons_to_close)
    removed = len(report.findings) - len(escalate) - len(close)
    changes: dict = {"reasons_to_escalate": escalate, "reasons_to_close": close}
    known = numbers_in(json.dumps([e["data"] for e in evidence.values()], default=str))
    if any(not _supported(n, known) for n in numbers_in(report.summary)):
        changes["summary"] = "The written summary was removed because its numbers had no evidence."
        removed += 1
    supporting = escalate if report.recommendation == "ESCALATE" else close
    if not supporting:
        changes |= {
            "recommendation": "ESCALATE",
            "confidence": "low",
            "missing_information": [
                *report.missing_information,
                "The agent could not support its recommendation with evidence.",
            ],
        }
    return report.model_copy(update=changes), removed
