"""Pulls contact details that a job post states openly."""
import re

EMAIL = re.compile(r"(?<![\w.+-])[A-Za-z0-9][\w.+-]*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# Mailboxes that are not for applications. Writing to them would only annoy someone.
NOT_HIRING = re.compile(r"^(?:no-?reply|do-?not-?reply|accomm?odations?.*|.*accomm?odations?|accessib.*|privacy.*|dpo|gdpr.*|legal|"
                        r"security|abuse|press|media|support|help|helpdesk|billing|sales|webmaster|postmaster|fraud.*|compliance.*|eeoc?.*|.*benefits.*|"
                        r"applica(?:nt|tion)-?_?(?:support|assistance)|first\.?name.*)$", re.I)
# Same idea, judged by the sentence around the address: many posts list hr@ only for disability requests or scam reports.
OTHER_USE = re.compile(r"accommodat|disabilit|scam|fraud|phish|impersonat|suspicious|data privacy|personal data|privacy (?:policy|notice)|"
                       r"equal (?:employment )?opportunity|alternative method|participat\w+ in the (?:employee |interview|application|hiring|selection)|"
                       r"official (?:\w+ )?(?:email|domain)|e\.g\.", re.I)
FAKE = re.compile(r"@(?:example|test|domain|email|company)\.", re.I)
HIDDEN = re.compile(r"[\w.+-]+\s*(?:[\[({<]\s*(?:at|@)\s*[\])}>]|\s+at\s+)\s*[\w-]+\s*(?:[\[({<]\s*(?:dot|\.)\s*[\])}>]|\s+dot\s+)\s*\w+", re.I)
PHONE = re.compile(r"(?:phone|call|whats\s?app|mobile|mob|tel|contact(?: no| number)?|reach (?:me|us) (?:at|on))\W{0,12}?"
                   r"(\+?\d[\d\s().-]{8,16}\d)", re.I)


def extract(text: str) -> tuple[list[dict], bool]:
    """Returns contacts, and whether the post hides an address (name [at] site [dot] com).

    A hidden address is a request not to be collected by software, so it is only flagged:
    the person reads the post and types it in.
    """
    out, seen = [], set()

    def add(kind, value, start, end):
        if value.lower() not in seen:
            seen.add(value.lower())
            out.append({"kind": kind, "value": value,
                        "context": re.sub(r"\s+", " ", text[max(0, start - 90): end + 180]).strip()})
    for m in EMAIL.finditer(text):
        v = m[0].rstrip(".-")
        # the sentence holding the address, plus the one before it
        near = " ".join(re.split(r"(?<=[.!?])\s+|\n", text[max(0, m.start() - 400): m.start()])[-2:]) + text[m.end(): m.end() + 60].split(". ")[0]
        if not NOT_HIRING.match(v.split("@")[0]) and not FAKE.search(v) and not OTHER_USE.search(near):
            add("email", v, *m.span())
    for m in PHONE.finditer(text):
        if 10 <= len(re.sub(r"\D", "", m[1])) <= 13:
            add("phone", m[1].strip(), *m.span())
    return out, bool(HIDDEN.search(text)) and not any(c["kind"] == "email" for c in out)
