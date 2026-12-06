"""Prepare generated product text for delivery while preserving the raw response."""
import re

_DIVIDER = re.compile(r"(?m)^[ \t]{0,3}(?:-{3,}|\*{3,}|_{3,})[ \t]*\r?$")
_NOTE = re.compile(
    r"(?im)^[ \t]*(?:#{1,6}[ \t]+)?(?:\*\*)?"
    r"(?:notes? for (?:your review|you)|notes? to (?:the )?editor)"
    r"(?:\*\*)?[ \t]*:?(?:\*\*)?[ \t]*\r?$"
)
_AUTHOR = re.compile(r"^I (?:omitted|left out|wrote this|softened)\b", re.I)
_EDIT = re.compile(r"\b(?:I (?:omitted|left out|used|wrote|softened)|before publish(?:ing)?|"
                   r"(?:the|this) (?:copy|description)|per your guidelines)\b", re.I)
_SECTION = re.compile(r"(?m)^#{1,6}[ \t]+")


def deliver(name: str, raw: str) -> str:
    if name != "product":
        return raw
    # A rule can separate legitimate shopping sections. Check the *last*
    # section and require evidence that the writer is addressing the requester.
    dividers = list(_DIVIDER.finditer(raw))
    start = dividers[-1].end() if dividers else 0
    tail = raw[start:].lstrip()
    heading = _NOTE.search(tail)
    if heading:
        rest = tail[heading.end():]
        if not _EDIT.search(rest) or _SECTION.search(rest):
            return raw
        prefix = tail[:heading.start()]
        if prefix.strip() or not dividers:
            # A labeled editorial note can also follow the copy without a rule.
            offset = len(raw) - len(tail)
            body = raw[:offset + heading.start()].rstrip()
            return body or raw
    elif not dividers or not _AUTHOR.match(tail) or _SECTION.search(tail):
        return raw
    body = raw[:dividers[-1].start()].rstrip()
    return body or raw
