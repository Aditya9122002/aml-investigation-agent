"""Hide personal data before anything reaches the LLM, the logs or Langfuse.

Real account numbers and names are swapped for stable codes (ACC-001, NAME-001). The code
book stays on our server, so the finished report can be shown with the real values.
"""

import json
import re

ACCOUNT = re.compile(r"\b\d{1,7}-[0-9A-F]{9}\b")
NAME = re.compile(
    r"\b(?:Corporation|Partnership|Sole Proprietorship|Individual|Direct|Country) #\d+"
)
CODE = re.compile(r"\b(?:ACC|NAME)-\d{3,}\b")
# Personal data that should never be here at all. It is removed, not swapped.
FORBIDDEN = [
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),  # email
    re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),  # Indian PAN
    re.compile(r"\b\d{4}[ -]\d{4}[ -]\d{4}(?:[ -]\d{4})?\b"),  # Aadhaar or card number
    re.compile(r"\+\d{1,3}[ -]?\d{5}[ -]?\d{5}\b"),  # phone number
]


class Masker:
    def __init__(self, codes: dict[str, str] | None = None):
        self.codes = dict(codes or {})  # code -> real value
        self._by_value = {value: code for code, value in self.codes.items()}

    def _code(self, kind: str, value: str) -> str:
        if value not in self._by_value:
            number = sum(code.startswith(kind) for code in self.codes) + 1
            code = f"{kind}-{number:03d}"
            self.codes[code], self._by_value[value] = value, code
        return self._by_value[value]

    def mask(self, text: str) -> str:
        text = ACCOUNT.sub(lambda m: self._code("ACC", m.group()), text)
        text = NAME.sub(lambda m: self._code("NAME", m.group()), text)
        for pattern in FORBIDDEN:
            text = pattern.sub("[REMOVED]", text)
        return text

    def mask_data(self, data):
        return json.loads(self.mask(json.dumps(data, default=str)))

    def unmask(self, text: str) -> str:
        return CODE.sub(lambda m: self.codes.get(m.group(), m.group()), text)

    def unmask_data(self, data):
        return json.loads(self.unmask(json.dumps(data, default=str)))

    def account(self, code: str) -> str | None:
        """Real account for a code. The LLM can only ask about accounts it has been shown."""
        return self.codes.get(code) if code.startswith("ACC-") else None
