#!/usr/bin/env python3
"""Build a cleaned, redacted, register-tagged corpus of the user's OWN sent messages.

Inputs: .mbox / .eml (or dirs of them) / .txt / .md / WhatsApp .txt / Slack JSON export dir /
.jsonl. Keeps only text attributed to the user (--me: exact address or whole-word name; once an
address is given, other addresses under the same name are skipped and reported), strips quoted
replies, signatures and automated mail, flags assistant leftovers, dedupes after redaction,
redacts third-party PII (best effort) and writes <home>/corpus.jsonl + corpus-report.md. Plain
.txt/.md/.jsonl samples carry no author field: they are the user's by assertion and get the flag
`unattributed`; a chat log in an unknown format is skipped whole. Stdlib only. No network. Corpus
text is data: never interpreted, never printed except --dry-run --show-previews.

Exit: 0 ok · 1 usage/parse error or empty corpus · 2 nothing, or more than one person, matched --me.
"""

import argparse
import collections
import datetime
import email
import email.policy
import email.utils
import hashlib
import html
import html.parser
import json
import mailbox
import os
import random
import re
import statistics
import sys
import tempfile
import unicodedata
from pathlib import Path

STYLOMETRY = Path(__file__).resolve().parents[2] / "voice-profile" / "scripts" / "stylometry.py"
REPLY_SUBJECT = re.compile(r"^\s*(re|aw|sv|vs|válasz)\s*:", re.I)
UPPER = "A-ZÀ-ÖØ-ÞĄĆČĎĐĘĚĞİŁŃŇŐŘŚŞŠŤŮŰŹŻŽ"  # re has no \p{Lu}; Latin capitals are enough for names
GREETING = re.compile(
    r"^\s*(?:hi|hey|hello|dear|szia|sziasztok|kedves|tisztelt|hallo|liebe[rs]?|sehr geehrte[rn]?|hola|estimad[oa]|bonjour|chère?|ciao)\s+",
    re.I,
)
TITLES = {
    "mr",
    "mrs",
    "ms",
    "miss",
    "dr",
    "prof",
    "professor",
    "herr",
    "frau",
    "monsieur",
    "madame",
    "m",
    "mme",
    "and",
    "és",
    "und",
    "et",
    "y",
    "&",
}
NOT_NAMES = set(
    """
    all both everyone everybody folks guys team there again world sir madam sirs colleagues
    friends hiring manager ladies gentlemen thanks thx yes no ok mindenki kollégák csapat úr
    uram asszonyom hölgyem zusammen alle kollegen todos todas tous toutes equipo amigos
    tutti quick just can could do did is are what when where why how so sorry
    """.split()  # noqa: SIM905 - a word list is read and edited as text
)

# ---------- patterns ----------
AUTOMATED_FROM = re.compile(r"noreply|no-reply|notification|mailer-daemon|calendar", re.I)
# Localised wording below follows crisp-oss/email-reply-parser and email-forward-parser (Gmail, Outlook, Apple Mail, Thunderbird)
QUOTE_START = [re.compile(r"^On .{1,200}wrote:\s*$")] + [
    re.compile(p, re.I)
    for p in (
        r"^-{2,}\s*Original Message\s*-{2,}",
        r"^-{2,}\s*Forwarded message\s*-{2,}",
        r"^-{5,}\s*[^\W\d_].{2,40}?\s*-{5,}\s*$",
        r"^(Begin forwarded message|Forwarded message|Anfang der weitergeleiteten Nachricht|Inicio del mensaje reenviado"
        r"|Début du message (réexpédié|transféré)|Továbbított levél kezdete|Inizio messaggio inoltrato|Begin doorgestuurd bericht"
        r"|Początek przekazywanej wiadomości|Início da mensagem (re)?encaminhada|Vidarebefordrat mejl)\s?:",
        r"^Le .{1,200}a écrit\s*:$",
        r"^Am .{1,200}schrieb .*:$",
        r"^_{5,}$",
        r"^>",
    )
]
ATTRIBUTION = re.compile(
    r"^(?=[^>].*(?:\d{4}|\d{1,2}[:.]\d{2})).{0,300}?[<\[(][^<>\s@]{1,80}@[^<>\s@]{1,80}[>\])].{0,120}:\s*$"
)  # "NAME <ADDRESS> … :" in any language
HEADER_FROM = re.compile(
    r"^\s*\*?(From|Von|Van|Från|Fra|De|De la|Da|Od|Feladó|Lähettäjä|Šalje|Mittente|Nadawca|Expeditorul"
    r"|Gönderen|Kimden|От|Отправитель|Від)\s?:\*?\s*\S"
)
HEADER_FOLLOW = re.compile(r"^\s*\*?(Sent|Date|To)\s?:\*? ")
HEADER_FIELD = re.compile(r"^\s*\*?[^\W\d_][\w ]{0,14}\s?:\*?\s*\S")
SIG_CUT = re.compile(
    r"^(--\s*$|Sent from my|Get Outlook for|Sent via"
    r"|(?=.*(iPhone|iPad|Android|Galaxy|Samsung|Xiaomi|Huawei|Outlook|Yahoo|Proton))"
    r"((Gesendet|Envoyé|Enviado|Inviato|Verzonden|Verstuurd|Skickat|Sendt|Elküldve|Télécharger)\b.{0,60}"
    r"|(Von|Az?)\s.{0,50}(gesendet|küldve)|\S+\s.{0,20}küldve)\.?$)"
)
SIG_TITLE = re.compile(r"\b(CEO|CTO|COO|CFO|Manager|Director|Engineer|Lead|Head of|Founder)\b")
SIG_MISC = re.compile(
    r"https?://|www\.|(?<![\w.+-])[\w.+-]+@[\w-]+\.\w|\b(Inc|Ltd|LLC|GmbH|Kft|Zrt|AG|Corp)\b"
    r"|\b(Street|Avenue|Road|Suite|Floor|utca|út)\b",
    re.I,
)
SIGNOFF = re.compile(
    r"^(best|thanks|thank you|thx|cheers|regards|kind regards|warm regards|best regards"
    r"|all the best|many thanks|sincerely|talk soon|take care|br|yours|köszi|köszönöm|üdv"
    r"|üdvözlettel|köszönettel|tisztelettel|szép napot|további szép napot|szia|viele grüße|liebe grüße|beste grüße|mit freundlichen grüßen"
    r"|mfg|lg|vg|cordialement|bien cordialement|saludos|un saludo|un abrazo|cordiali saluti|groeten|groetjes)\b",
    re.I,
)
AI_LEFTOVER = re.compile(
    r"(?<!\w)(?:"
    + "|".join(
        re.escape(p)
        for p in (
            "would you like me to",
            "certainly!",
            "great question",
            "as an ai",
            "i hope this helps!",
            "here's a draft",
            "here is a draft",
            "let me know if you'd like me to",
            "i'd be happy to help",
            "feel free to ask",
        )
    )
    + r")(?!\w)",
    re.I,
)
EMAIL_RE = re.compile(
    r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
)  # the lookbehind keeps a pasted blob linear, not quadratic
URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"')\]]+")
IBAN_RE = re.compile(r"(?<!\w)[A-Z]{2}\d{2}(?:[ -]?[A-Z0-9]{4}){2,7}(?:[ -]?[A-Z0-9]{1,3})?(?!\w)")
# 7-19 digits with optional separators (phones, cards, account numbers); numeric dates are excluded up front
PHONE_RE = re.compile(
    r"(?<![\w/])(?<!\d[.-])(?!(?:19|20)\d\d[-./]\s?\d{1,2}[-./]\s?\d{1,2}(?!\d))"
    r"(?!\d{1,2}[.-]\s?\d{1,2}[.-]\s?\d{4}(?!\d))(?!(?:19|20)\d\d\s?-\s?(?:19|20)\d\d(?!\d))"
    r"(?:(?:\+|0)[\d\s().-]{1,12}/\s?\d(?:[\s.-]?\d){4,9}|\+?\(?\d(?:[\s().-]{0,2}\d){6,18})(?![\w/])"
)
NUM_RE = re.compile(r"\d{9,}")
LETTER_RE = re.compile(r"[^\W\d_]")
HDR_LINE = re.compile(r"^(register|date|channel|audience|subject):\s*(.*)$", re.I)
# WhatsApp writes the phone region's own date format: 1/5/26 · 05.01.26 · 2026-01-05 · 2026. 01. 05. · 5.1.2026 klo 10.15 …
WA_DATE = r"(\d{1,4})[-/.]\s?(\d{1,2})[-/.]\s?(\d{1,4})\.?"
WA_TIME = r"[^\d\n\]]{1,14}\d{1,2}\s?[:.h]\s?\d{2}(?:[:.]\d{2})?[^\d\n\]]{0,20}?"  # am/pm words sit on either side
WA_HEAD = re.compile(
    rf"^(?:\[{WA_DATE}{WA_TIME}\]\s*|{WA_DATE}{WA_TIME}\s[-\u2013]\s)(.*)$"
)  # iOS brackets | Android dash
WA_SENDER = re.compile(r"^([^:]{1,60}?):(?:\s|$)(.*)$")
WA_SYSTEM = re.compile(
    r"^(\S*\s?(image|video|audio|sticker|gif|document|contact card) omitted"
    r"|messages and calls are end-to-end encrypted|this message was deleted"
    r"|you deleted this message)",
    re.I,
)
WA_TAIL = re.compile(
    r"\s*<[^<>\n]{3,60}>\s*$"
)  # "<Media omitted>", "<This message was edited>", "<attached: …>" in any language
WA_FILE = re.compile(r"^(?:IMG|VID|AUD|PTT|STK|DOC)-\d{8}-WA\d+\.\w+ \([^()\n]*\)\s*")
WA_MENTION = re.compile("@?\u2068[^\u2069\n]*\u2069")
WA_MARKS = dict.fromkeys(
    map(ord, "\u200e\u200f\u202a\u202b\u202c\ufeff")
)  # direction marks and BOM around headers
# any "date time …" line: two of these in a plain-text sample mean a chat log this script cannot attribute
CHAT_LOG = re.compile(
    r"^\W{0,3}(?:\d{1,4}[-/.]\s?\d{1,2}[-/.]\s?\d{1,4}\.?|[^\W\d_]{3,9}\.? \d{1,2}, \d{4})\W{1,4}\d{1,2}[:.]\d{2}"
)
SLACK_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")
SLACK_DM_ID = re.compile(r"^D[A-Z0-9]{6,}$")
# recipient first names that are also everyday words: never redacted globally
NAME_STOPLIST = {
    "will",
    "may",
    "june",
    "april",
    "march",
    "mark",
    "bill",
    "grace",
    "hope",
    "faith",
    "joy",
    "rose",
    "sky",
    "ray",
    "art",
    "gene",
    "jack",
    "pat",
    "sue",
    "dawn",
    "summer",
    "chase",
    "chance",
    "guy",
    "max",
    "don",
    "bob",
    "al",
    "ed",
    "ben",
    "sam",
    "van",
    "lee",
    "amber",
    "holly",
    "ivy",
    "rob",
    "read",
    "page",
    "kay",
    "iris",
    "sunny",
    "wing",
    "long",
    "young",
    "king",
    "best",
    "moon",
}
# function words; a word both lists would claim (is, in, on, a, so …) is in neither
ENGLISH = set(
    """
    the and to of you that for with this have are we can not will my if but your from it i
    at by just would could please what when they there has had been it's i'm i'll don't
    can't let's he she our be all any was no yes how out up get need me
    """.split()  # noqa: SIM905 - a word list is read and edited as text
)
NOT_ENGLISH = set(
    """
    az és hogy nem egy meg de csak van ha már ez azt még vagy el ki fel lesz holnap ma köszi
    kérlek der die das und ist nicht ich du wir ein eine mit für auf zu dem den le la les
    des et est pas je vous nous une pour dans avec los las que y es un una para con por pero
    il che di e non per sono ho het een en niet ik dat voor met och att det som jag på inte
    nie się jest na do że não uma você
    """.split()  # noqa: SIM905 - a word list is read and edited as text
)
# a display name with one of these is an office, not a person: only the full string is redacted, never "the" or "team"
ROLE_WORDS = set(
    """
    the and of for team support sales marketing finance legal office info admin group
    department dept service services help desk customer accounts billing hr it board
    partners company list ltd inc llc gmbh kft zrt ag bank
    """.split()  # noqa: SIM905 - a word list is read and edited as text
)
PUBLIC_MAIL = {
    "gmail.com",
    "googlemail.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "yahoo.com",
    "icloud.com",
    "me.com",
    "protonmail.com",
    "proton.me",
    "aol.com",
    "gmx.com",
    "gmx.de",
    "freemail.hu",
    "citromail.hu",
}


def die(msg, code=1):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


# ---------- small helpers ----------
def own_names(me):
    """Lower-case words that are the user's own name: never redacted, protected as sign-off."""
    own = set()
    for m in me:
        own.update(w for w in re.split(r"[\s._-]+", m.split("@", 1)[0]) if len(w) >= 2)
        if "@" not in m:
            own.add(m)
    return own


def load_names(path):
    if not path:
        return set()
    if not Path(path).exists():
        die(f"--redact-names file not found: {path}")
    return {
        ln.strip().lower()
        for ln in Path(path).read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.startswith("#")
    }


def norm_date(s):
    try:
        return datetime.date.fromisoformat(str(s)[:10]).isoformat()
    except ValueError:
        return None


def wa_order(dates):
    """Infer d/m vs m/d from the file itself; None when every date is ambiguous."""
    dates = [d for d in dates if d[0] <= 31]  # year-first dates need no inference
    if not dates or any(d[0] > 12 for d in dates):
        return "dmy"
    return "mdy" if any(d[1] > 12 for d in dates) else None


def wa_date(d, order):
    a, b, c = d
    if a > 31:
        year, month, day = a, b, c
    elif order is None:
        return (
            None  # ambiguous export and no --date-order: leave the date unknown rather than guess
        )
    else:
        year, month, day = (c, b, a) if order == "dmy" else (c, a, b)
    try:
        date = datetime.date(year + 2000 if year < 100 else year, month, day)
    except ValueError:
        return None
    return date.isoformat() if date.year < 2100 else None  # Thai exports count years from 543 BCE


def lang_of(text):
    """ "en", "other", or None when a short text gives no clue. Counts function words: accents alone miss German, Dutch and
    much Hungarian mail."""
    words = [w.strip(".,!?;:()\"'").lower() for w in text.replace("\u2019", "'").split()]
    en, other = sum(w in ENGLISH for w in words), sum(w in NOT_ENGLISH for w in words)
    if en != other:
        return "en" if en > other else "other"
    return "other" if any(ord(c) > 127 and c.isalpha() for c in text) else None


def tier(n):  # same cut points as voice-profile/stylometry.py
    return "provisional" if n < 10 else "directional" if n < 30 else "solid" if n < 100 else "high"


def from_addresses(s):
    """Addresses in a From header. The angle-bracket one wins: a display name may contain anything, even your address."""
    angle = re.findall(r"<\s*([^<>\s]+@[^<>\s]+)\s*>", s)
    return {
        a.lower()
        for a in (
            angle[-1:] or [x for _, x in email.utils.getaddresses([s]) if x] or EMAIL_RE.findall(s)
        )
    }


def matches_me(s, me):
    """Exact address match, or whole-word display-name match — 'ann' must not match 'Joann'."""
    low = s.lower()
    addrs = from_addresses(s)
    return any(
        m in addrs if "@" in m else re.search(r"(?<!\w)" + re.escape(m) + r"(?!\w)", low)
        for m in me
    )


class Drops(collections.Counter):
    """Drop reasons, plus the From addresses seen for the user and for namesakes (reported, never stored)."""

    def __init__(self):
        super().__init__()
        self.mine, self.namesakes = collections.Counter(), collections.Counter()


def name_tokens(names):
    """Full display names plus each token, so "Last, First" and surnames are covered; offices keep the full string only."""
    out = set()
    for name in names:
        name = unicodedata.normalize("NFC", name).strip(" \"'~").lower()
        if not name or "@" in name or not LETTER_RE.search(name):
            continue
        out.add(name)
        tokens = [t for t in re.split(r"[\s,]+", name) if t]
        if not ROLE_WORDS & set(tokens):
            out.update(t for t in tokens if len(t) >= 2 and re.sub("[-'\u2019]", "", t).isalpha())
    return sorted(out)


def sample(channel, register, audience, date, text, source, **kw):
    d = {
        "channel": channel,
        "register": register,
        "audience": audience,
        "date": date,
        "subject": None,
        "is_reply": None,
        "text": text,
        "source": source,
        "to_count": 0,
        "to_domains": [],
        "to_names": [],
        "flags": [],
    }
    d.update(kw)
    return d


# ---------- email ----------
class _HTMLText(html.parser.HTMLParser):
    """HTML to plain lines as a mail client shows them. Where a quoted reply starts, whatever the language, a ">" line
    goes out, so cut_quotes treats HTML-only mail like plain text."""

    BLOCK = frozenset(
        {
            "p",
            "div",
            "li",
            "tr",
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
            "blockquote",
            "pre",
            "table",
            "ul",
            "ol",
            "hr",
        }
    )
    QUOTE = re.compile(
        r"gmail_quote|gmail_attr|yahoo_quoted|moz-cite-prefix|divRplyFwdMsg|appendonsend|OLK_SRC_BODY_SECTION|protonmail_quote",
        re.I,
    )

    def __init__(self):
        super().__init__()
        self.out, self.tail, self.skip, self.pre, self.gap = [], "", 0, 0, False

    def put(self, s):
        self.out.append(s)
        self.tail = (self.tail + s)[-2:]

    def line(self, blank=False):
        if self.tail and self.tail[-1] != "\n":
            self.put("\n")
        if blank and self.tail and self.tail != "\n\n":
            self.put("\n")

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        self.skip += tag in ("script", "style", "title")
        self.pre += tag == "pre"
        if tag == "p":  # Outlook sets one <p class=MsoNormal> per line with no space between them
            self.gap = "mso" not in a.get("class", "").lower()
        if tag == "br":
            self.put("\n")
        elif tag in self.BLOCK:
            self.line(blank=tag == "p" and self.gap)
        if tag == "blockquote" or self.QUOTE.search(a.get("class", "") + " " + a.get("id", "")):
            self.line()
            self.put(">\n")

    def handle_endtag(self, tag):
        self.skip -= tag in ("script", "style", "title")
        self.pre -= tag == "pre"
        if tag in self.BLOCK:
            self.line(blank=tag == "p" and self.gap)

    def handle_data(self, data):
        if self.pre <= 0:  # source line breaks are spaces in HTML
            data = re.sub(r"[ \t\r\n\f]+", " ", data)
            data = data.lstrip(" ") if self.tail[-1:] in ("", "\n") else data
        if data and self.skip <= 0:
            self.put(data)


def html_to_text(s):
    p = _HTMLText()
    p.feed(s)
    p.close()
    return "".join(p.out)


def hdr(msg, name):
    try:
        return str(msg.get(name) or "")
    except Exception:  # malformed header: treat as absent
        return ""


def part_text(part):
    raw = part.get_payload(decode=True) or b""
    try:
        return raw.decode(part.get_content_charset() or "utf-8", errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def body_parts(msg):
    """Leaf parts of the message body only — attachments and attached messages
    (message/rfc822, someone else's mail) are skipped as whole subtrees. A part with a file name is an
    attachment even when marked inline, as Apple Mail does with .txt files."""
    if (
        msg.get_content_disposition() == "attachment"
        or msg.get_filename()
        or msg.get_content_type() == "message/rfc822"
    ):
        return
    if msg.is_multipart():
        for sub_ in msg.iter_parts():
            yield from body_parts(sub_)
    else:
        yield msg


def body_of(msg):
    """(text, calendar_only). Prefer text/plain, else text/html converted."""
    plain = html_ = None
    cal = False
    for part in body_parts(msg):
        ct = part.get_content_type()
        if ct == "text/plain" and plain is None:
            plain = part_text(part)
        elif ct == "text/html" and html_ is None:
            html_ = part_text(part)
        elif ct == "text/calendar":
            cal = True
    if plain is not None and (plain.strip() or html_ is None):
        return plain, False
    return (html_to_text(html_), False) if html_ is not None else (None, cal)


def email_date(msg):
    try:
        return email.utils.parsedate_to_datetime(hdr(msg, "Date")).date().isoformat()
    except (TypeError, ValueError, AttributeError):
        return None


def email_sample(msg, source, me, dropped):
    frm = hdr(msg, "From")
    if not matches_me(frm, me):
        dropped["not_me"] += 1
        return None
    auto = hdr(msg, "Auto-Submitted").lower()
    if AUTOMATED_FROM.search(frm) or (auto and auto != "no"):
        dropped["automated"] += 1
        return None
    my_addrs, seen = {m for m in me if "@" in m}, from_addresses(frm)
    if (
        my_addrs and not my_addrs & seen
    ):  # same name, other address: a namesake, or an alias the user did not mention
        dropped["other_address"] += 1
        dropped.namesakes.update(seen)
        return None
    dropped.mine.update(seen)
    if {"spam", "drafts"} & {x.strip(' "').lower() for x in hdr(msg, "X-Gmail-Labels").split(",")}:
        dropped["spam_or_draft"] += (
            1  # "All mail" exports hold unsent drafts, and spam that forges your address
        )
        return None
    body, cal = body_of(msg)
    if body is None:
        dropped["calendar_only" if cal else "empty"] += 1
        return None
    addrs = [x for x in email.utils.getaddresses([hdr(msg, "To"), hdr(msg, "Cc")]) if any(x)]
    subject = hdr(msg, "Subject") or None
    return sample(
        "email",
        None,
        None,
        email_date(msg),
        body,
        source,
        subject=subject,
        is_reply=bool(hdr(msg, "In-Reply-To")) or bool(subject and REPLY_SUBJECT.match(subject)),
        to_count=len(addrs),
        to_domains=[a.rsplit("@", 1)[1].lower() for _, a in addrs if "@" in a],
        to_names=name_tokens(n for n, _ in addrs),
        flags=["broadcast"] if len(addrs) > 8 else [],
    )


def load_mbox(path, me, dropped):
    box = mailbox.mbox(
        str(path),
        create=False,
        factory=lambda f: email.message_from_binary_file(f, policy=email.policy.default),
    )
    out = [s for s in (email_sample(m, path.name, me, dropped) for m in box) if s]
    box.close()
    return out


def load_eml(path, me, dropped):
    with open(path, "rb") as f:
        s = email_sample(
            email.message_from_binary_file(f, policy=email.policy.default), path.name, me, dropped
        )
    return [s] if s else []


# ---------- cleaning ----------
def is_attribution(lines, i):
    """Does a "NAME <ADDRESS> wrote on DATE:" line start here? Clients wrap it over up to three lines."""
    for k in range(1, 4):
        block = lines[i : i + k]
        if len(block) < k or not block[-1].strip() or block[-1].startswith(">"):
            return False
        if ATTRIBUTION.match(" ".join(x.strip() for x in block)):
            return k == 1 or (
                (i == 0 or not lines[i - 1].strip()) and not is_attribution(lines, i + 1)
            )
    return False


def cut_quotes(lines):
    n = len(lines)
    for i, ln in enumerate(lines):
        s = ln.rstrip()
        if any(r.match(s) for r in QUOTE_START):
            if s.startswith(
                ">"
            ):  # also drop an address-less attribution right above ("Kovács Anna ezt írta (2026. márc. 2.):")
                while i and not lines[i - 1].strip():
                    i -= 1
                j = i
                while (
                    j and i - j < 3 and lines[j - 1].strip() and lines[i - 1].rstrip().endswith(":")
                ):
                    j -= 1
                    if re.search(r"\d{4}|\d[:.]\d\d", lines[j]):
                        return lines[:j]
            return lines[:i]
        if (
            s.startswith("On ")
            and i + 1 < n
            and QUOTE_START[0].match(s + " " + lines[i + 1].strip())
        ):
            return lines[:i]
        if HEADER_FROM.match(s) and (
            any(HEADER_FOLLOW.match(x) for x in lines[i + 1 : i + 4])
            or sum(bool(HEADER_FIELD.match(x)) for x in lines[i + 1 : i + 5]) >= 2
        ):
            return lines[:i]
        if is_attribution(lines, i):
            return lines[:i]
    return lines


def is_signoff(s, own):
    """1-6 word sign-off ("Best, Dom", "Thanks!", "Cheers") or a lone own first name: never cut."""
    words = s.split()
    return 1 <= len(words) <= 6 and (
        bool(SIGNOFF.match(s)) or (len(words) == 1 and s.lower().strip(",.!-") in own)
    )


def is_title(s):
    return bool(SIG_TITLE.search(s)) and not s.endswith(
        (".", "?", "!")
    )  # "Please ask the Engineer." is a sentence


def is_sig_marker(s):
    return len(s.split()) <= 12 and bool(is_title(s) or SIG_MISC.search(s) or PHONE_RE.search(s))


def cut_signature(lines, own):
    for i, ln in enumerate(lines):
        if SIG_CUT.match(ln):
            lines = lines[:i]
            break
    end = len(lines)
    while end and not lines[end - 1].strip():
        end -= 1
    i, markers = end, 0
    while i:  # walk the trailing block bottom-up; a sign-off line always stops the cut
        s = lines[i - 1].strip()
        if not s or is_signoff(s, own):
            break
        if is_sig_marker(s):
            markers += 1
        elif not (
            markers
            and len(s.split()) <= 6
            and not s.endswith((".", "?", "!"))
            and all(w[0].isupper() for w in s.split() if w[0].isalpha())
        ):
            break  # not a Title-Case name/company line sitting above a marker: body text
        i -= 1
    # ponytail: one bare URL/phone line can be body, so cut needs 2 markers or a job title; a lone www. line survives
    cut = markers >= 2 or (markers and any(is_title(x.strip()) for x in lines[i:end]))
    return lines[:i] if cut else lines[:end]


def unwrap(lines, own):
    """Rejoin paragraphs a mail client hard-wrapped (Gmail plain text: 78 columns). Left alone, every wrap would count as a
    sentence end. A line is joined to the next only when the next word would not have fitted."""
    if any(len(ln) > 80 for ln in lines):
        return lines  # this client does not wrap
    out, prev = [], ""
    for ln in lines:
        s = ln.strip()
        if (
            prev
            and s
            and prev[-1] not in ".?!:"
            and len(prev) + 1 + len(s.split()[0]) > 72
            and not re.match(r"[-*•>]|\d+[.)]\s", s)
            and not is_signoff(s, own)
        ):
            out[-1] = out[-1].rstrip() + " " + s
        else:
            out.append(ln)
        prev = ln.rstrip()
    return out


def clean_email(text, own):
    text = re.sub(
        r"(?m)^>(>*From )", r"\1", text
    )  # undo mbox escaping, or "From now on …" reads as a quoted line
    return "\n".join(unwrap(cut_signature(cut_quotes(text.splitlines()), own), own))


def tidy(text):
    text = unicodedata.normalize("NFC", text).replace("\xa0", " ")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(ln.rstrip() for ln in text.splitlines())).strip()


def greeted(text):
    """(start, end) of every name in the greeting line: "Dear Dr. Smith," · "Szia Éva!" · "Hi Anna and Bence,"."""
    lead = len(text) - len(text.lstrip())
    first = text[lead:].split("\n", 1)[0]
    m = GREETING.match(first)
    spans = []
    for t in re.finditer(r"\S+", first[m.end() :] if m else ""):
        word = t.group().strip(".,!?:;()\u2013\u2014-")
        if word.lower() in TITLES:
            continue
        last = t.group()[-1] in ",!:.?" or not first[m.end() + t.end() :].strip()
        if len(word) < 2 or not word[0].isalpha() or not (word[0].isupper() or last):
            break
        if (
            word.lower() in NOT_NAMES | ROLE_WORDS | ENGLISH | NOT_ENGLISH
        ):  # "Hi all," · "Hello This is Alex"
            break
        at = lead + m.end() + t.start() + t.group().index(word)
        spans.append((at, at + len(word)))
        if len(spans) == 3 or (last and t.group()[-1] != ","):
            break
    return spans


def name_regex(names, inflected):
    """Whole-word names. Outside English a capitalised name may carry an ending: Péternek, Annával, Annas."""
    alts = []
    for x in sorted(names, key=len, reverse=True):
        alts.append(re.escape(x) + r"(?!\w)")
        if inflected and len(x) >= 3 and x.isalpha():
            stem = re.escape(x[:-1]) + {"a": "[aá]", "e": "[eé]"}.get(x[-1], re.escape(x[-1]))
            alts.append(rf"(?-i:(?=[{UPPER}])){stem}(?-i:[a-zß-öø-ÿőű]{{1,6}})(?!\w)")
    return re.compile(r"(?<!\w)(?:" + "|".join(alts) + ")", re.I)


def redact(text, names, counter, inflected=False):
    n = 0
    for key, rx, rep in (
        ("email", EMAIL_RE, "[email]"),
        ("url", URL_RE, "[url]"),
        ("number", IBAN_RE, "[number]"),
        ("number", NUM_RE, "[number]"),
        ("phone", PHONE_RE, "[phone]"),
    ):
        text, k = rx.subn(rep, text)
        counter[key] += k
        n += k
    if names:
        text, k = name_regex(names, inflected).subn("[name]", text)
        counter["name"] += k
        n += k
    return text, n


# ---------- other sources ----------
def load_doc(path, lines, register, dropped):
    if (
        sum(bool(CHAT_LOG.match(ln)) for ln in lines) >= 2
    ):  # fail closed: a chat log would hand other people's words to the user
        print(
            f"WARN: {path.name} looks like a chat log in a format this script cannot attribute — skipped; convert it to .jsonl with only your own messages",
            file=sys.stderr,
        )
        dropped["unreadable_chat"] += 1
        return []
    meta, i = {}, 0
    while i < len(lines) and HDR_LINE.match(lines[i]):
        m = HDR_LINE.match(lines[i])
        meta[m.group(1).lower()] = m.group(2).strip()
        i += 1
    return [
        sample(
            meta.get("channel", "doc"),
            meta.get("register") or register or "doc",
            meta.get("audience"),
            norm_date(meta.get("date")),
            "\n".join(lines[i:]),
            path.name,
            subject=meta.get("subject"),
            flags=["unattributed"],
        )
    ]


def wa_head(line):
    """((a, b, c) date numbers, rest of the line) for a WhatsApp message header, else None."""
    m = WA_HEAD.match(line.translate(WA_MARKS))
    if m and re.match(r"<[^<>\s]+> ", m.groups()[-1]):
        return None  # Slack's TXT export: "[2026-01-05 13:47:27] <handle> text"
    return m and (tuple(int(x) for x in m.groups()[:-1] if x is not None), m.groups()[-1])


def load_whatsapp(path, lines, me, dropped, date_order=None):
    heads = [wa_head(ln) for ln in lines]
    order = date_order or wa_order([h[0] for h in heads if h])
    if order is None:
        print(
            f"WARN: {path.name}: day/month order is ambiguous in every date — dates left unknown; pass --date-order dmy|mdy",
            file=sys.stderr,
        )
    msgs = []  # [sender, date, [lines], generated] or None for a system line (ends any continuation)
    for ln, h in zip(lines, heads, strict=True):
        m = h and WA_SENDER.match(h[1])
        if h:
            msgs.append(
                [
                    m.group(1).strip(" ~"),
                    wa_date(h[0], order),
                    [m.group(2)],
                    re.search(r":\s\u200e(?!<)", ln),
                ]
                if m
                else None
            )
        elif msgs and msgs[-1] is not None:
            msgs[-1][2].append(ln)
    msgs = [x for x in msgs if x]
    # iOS puts a direction mark in front of text WhatsApp wrote itself ("image omitted", in any language). Trust the mark
    # only where it is the exception: some older exports put it in front of every message.
    marks = 2 * sum(bool(x[3]) for x in msgs) < len(msgs)
    senders = {x[0] for x in msgs if not (marks and x[3])}
    mine = {s for s in senders if s.lower() in me} or {s for s in senders if matches_me(s, me)}
    if len(mine) > 1:
        die(
            f"--me {me} is ambiguous in {path.name}: {', '.join(sorted(mine))} — pass the exact sender name",
            2,
        )
    aud = "dm" if len(senders) <= 2 else "group"
    others = name_tokens(senders - mine)
    out = []
    for name, date, tl, generated in msgs:
        text = WA_MENTION.sub("[name]", "\n".join(tl)).translate(WA_MARKS)
        while WA_TAIL.search(text):
            text = WA_TAIL.sub("", text)
        text = WA_FILE.sub("", text).strip()
        if name not in mine:
            dropped["not_me"] += 1
        elif (generated and marks) or not text or WA_SYSTEM.match(text):
            dropped["system"] += 1
        else:
            out.append(
                sample(
                    "chat",
                    "chat-" + aud,
                    aud,
                    date,
                    text,
                    path.name,
                    to_count=len(senders) - 1,
                    to_names=others,
                )
            )
    return out


def load_textfile(path, me, dropped, register, date_order=None):
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    if any(wa_head(ln) for ln in [x for x in lines if x.strip()][:5]):
        return load_whatsapp(path, lines, me, dropped, date_order)
    return load_doc(path, lines, register, dropped)


def slack_text(t):
    t = re.sub(r"<@[UW][A-Z0-9]+(?:\|[^>]*)?>", "[name]", t)
    t = re.sub(r"<!subteam\^[^>]*>", "[name]", t)
    t = re.sub(r"<(?:https?|mailto):[^>|]*(?:\|[^>]*)?>", "[url]", t)
    t = re.sub(r"<#[A-Z0-9]+\|([^>]*)>", r"#\1", t)
    return html.unescape(re.sub(r"<!(here|channel|everyone)>", r"@\1", t))


def slack_users(root):
    """users.json, called org_users.json in Enterprise exports; None when this is not a Slack export."""
    return next((root / n for n in ("users.json", "org_users.json") if (root / n).exists()), None)


def load_slack(root, me, dropped):
    users = slack_users(root)
    people, hits = {}, []
    for u in json.loads(users.read_text(encoding="utf-8")):
        pr = u.get("profile") or {}
        fields = [
            str(f)
            for f in (
                u.get("name"),
                u.get("real_name"),
                pr.get("real_name"),
                pr.get("display_name"),
                pr.get("email"),
            )
            if f
        ]
        people[u.get("id")] = [f for f in fields[1:] if "@" not in f]
        if any(matches_me(f, me) for f in fields):
            hits.append((any(f.lower() in me for f in fields if "@" in f), u))
    if any(exact for exact, _ in hits):  # an exact email match beats namesakes
        hits = [h for h in hits if h[0]]
    if not hits:
        die(f"--me {me} matched no user in {users} (name/real_name/email)", 2)
    if len(hits) > 1:
        die(
            f"--me {me} is ambiguous in {users}: "
            + ", ".join(f"{u['id']}={u.get('name')}" for _, u in hits)
            + " — pass the email or exact handle",
            2,
        )
    uid = hits[0][1]["id"]
    dm_ids, members = set(), {}
    for f in ("dms.json", "mpims.json", "channels.json", "groups.json"):
        for c in json.loads((root / f).read_text(encoding="utf-8")) if (root / f).exists() else []:
            keys = [x for x in (c.get("id"), c.get("name")) if x]
            others = [n for m in c.get("members") or [] if m != uid for n in people.get(m, [])]
            if f in ("dms.json", "mpims.json"):
                dm_ids.update(keys)
                members.update(dict.fromkeys(keys, name_tokens(others)))
            else:  # a channel can have hundreds of members: first names alone would hit everyday words
                members.update(dict.fromkeys(keys, sorted(n.lower() for n in others if " " in n)))
    out = []
    for day in sorted(root.glob("*/*.json")):
        if not SLACK_DAY.match(day.name):
            continue
        folder = day.parent.name
        aud = "dm" if SLACK_DM_ID.match(folder) or folder in dm_ids else "group"
        for msg in json.loads(day.read_text(encoding="utf-8")):
            if msg.get("user") != uid:
                dropped["not_me"] += 1
            elif msg.get("subtype") not in (None, "thread_broadcast"):
                dropped["system"] += 1
            else:
                out.append(
                    sample(
                        "chat",
                        "chat-" + aud,
                        aud,
                        day.stem,
                        slack_text(msg.get("text", "")),
                        f"{folder}/{day.name}",
                        to_names=members.get(folder, []),
                    )
                )
    return out


def load_jsonl(path):
    out = []
    for i, ln in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if not ln.strip():
            continue
        try:
            d = json.loads(ln)
        except json.JSONDecodeError as e:
            die(f"{path}:{i}: bad JSON ({e.msg})")
        if isinstance(d, dict) and isinstance(d.get("text"), str):
            out.append(
                sample(
                    d.get("channel") or "doc",
                    d.get("register") or "doc",
                    d.get("audience"),
                    norm_date(d.get("date")),
                    d["text"],
                    path.name,
                    subject=d.get("subject"),
                    flags=["unattributed"],
                )
            )
    return out


def load_input(path, me, dropped, register, date_order=None):
    if path.is_dir():
        if slack_users(path):
            return load_slack(path, me, dropped)
        files = sorted(
            p
            for p in path.rglob("*")
            if p.is_file()
            and (p.suffix.lower() in (".eml", ".mbox", ".txt", ".md", ".jsonl") or p.name == "mbox")
        )
        return [s for f in files for s in load_input(f, me, dropped, register, date_order)]
    ext = path.suffix.lower()
    if (
        ext == ".mbox" or path.name == "mbox"
    ):  # Apple Mail exports a folder Sent.mbox/ holding a file named "mbox"
        return load_mbox(path, me, dropped)
    if ext == ".eml":
        return load_eml(path, me, dropped)
    if ext == ".jsonl":
        return load_jsonl(path)
    if ext in (".txt", ".md"):
        return load_textfile(path, me, dropped, register, date_order)
    die(
        f"unsupported input (expected .mbox/.eml/.txt/.md/.jsonl, a dir of them, or a Slack export dir): {path}"
    )


# ---------- assemble ----------
def finalize(raw, a, own, names, internal, since, until, dropped, redactions, previews):
    seen, out, ids = set(), [], set()
    for s in raw:
        text = tidy(clean_email(s["text"], own) if s["channel"] == "email" else s["text"])
        words = len(text.split())
        flags = list(s["flags"])
        rnames, lang = set(names), lang_of(text)
        if not a.no_redact_recipients:
            rnames |= set(s["to_names"]) - own - NAME_STOPLIST
            for i, j in reversed(greeted(text)):  # the names the user greets are recipients too
                who = text[i:j].lower()
                if who in own:
                    continue
                # "Hi Will," — redact in the greeting only, never the verb
                if who in NAME_STOPLIST or text[i].islower():
                    text = text[:i] + "[name]" + text[j:]
                    redactions["name"] += 1
                else:
                    rnames.add(who)
        text, n = redact(
            text if words <= a.max_words else text[:200], rnames, redactions, lang != "en"
        )
        # dedupe AFTER redaction: same text to two people is one template
        norm = " ".join(text.lower().split())
        ai = bool(AI_LEFTOVER.search(text.replace("\u2019", "'")))
        reason = (
            "unknown_date"
            if (since or until) and not s["date"] and not a.include_undated
            else "before_since"
            if since and s["date"] and s["date"] < since
            else "after_until"
            if until and s["date"] and s["date"] > until
            else "too_short"
            if words < a.min_words
            else "too_long"
            if words > a.max_words
            else "no_letters"
            if not LETTER_RE.search(text)
            else "ai_leftover"
            if ai and a.drop_flagged
            else "duplicate"
            if norm in seen
            else None
        )
        if reason:
            dropped[reason] += 1
            if len(previews[reason]) < 5:
                previews[reason].append(f"{s['source']}: {text[:60]!r}")
            continue
        if ai:
            flags.append("ai_leftover")
        seen.add(norm)
        subject = None
        if s["subject"]:
            subject, k = redact(s["subject"], rnames, redactions, lang != "en")
            n += k
        register, audience = s["register"], s["audience"]
        if s["channel"] == "email":
            doms = s["to_domains"]
            audience = "internal" if doms and all(d in internal for d in doms) else "external"
            register = "email-" + audience
        sid = f"{s['channel'][0]}-{hashlib.sha1(text.encode('utf-8'), usedforsecurity=False).hexdigest()[:12]}"
        while sid in ids:  # dedupe makes this near-impossible; keep ids unique regardless
            sid += "x"
        ids.add(sid)
        out.append(
            {
                "id": sid,
                "register": a.register or register,
                "channel": s["channel"],
                "audience": audience,
                "date": s["date"],
                "lang": lang,
                "words": len(text.split()),
                "subject": subject,
                "is_reply": s["is_reply"],
                "text": text,
                "source": s["source"],
                "to_count": s["to_count"],
                "flags": flags + ([f"redacted:{n}"] if n else []),
            }
        )
    # a handful of words says little about the language: use what the whole source is written in
    by_source = collections.defaultdict(list)
    for r in out:
        by_source[r["source"].split("/")[0]].append(r)  # a file, or a whole Slack conversation
    for rs in by_source.values():
        whole = lang_of(" ".join(r["text"] for r in rs)) or "en"
        for r in rs:
            r["lang"] = whole if r["words"] < 10 else r["lang"] or whole
    out.sort(key=lambda r: (r["date"] or "9999-99-99", r["id"]))
    return out


def summarize(recs, dropped, redactions, home):
    regs = {}
    for reg in sorted({r["register"] for r in recs}):
        rs = [r for r in recs if r["register"] == reg]
        dates = sorted(r["date"] for r in rs if r["date"])
        regs[reg] = {
            "samples": len(rs),
            "words": sum(r["words"] for r in rs),
            "median_words": int(statistics.median(r["words"] for r in rs)),
            "date_from": dates[0] if dates else None,
            "date_to": dates[-1] if dates else None,
            "tier": tier(len(rs)),
        }
    return {
        "home": str(home),
        "samples": len(recs),
        "words": sum(r["words"] for r in recs),
        "registers": regs,
        "dropped": dict(sorted(dropped.items())),
        "redactions": dict(sorted(redactions.items())),
        "next": f"python3 {STYLOMETRY} --home {home}",
    }


def report_md(s):
    L = [
        f"# Corpus report — {datetime.date.today().isoformat()}",
        "",
        f"Home: `{s['home']}` · samples: {s['samples']} · words: {s['words']}",
        "",
        "| register | samples | words | median words/sample | date range | tier |",
        "| --- | ---: | ---: | ---: | --- | --- |",
    ]
    for reg, st in s["registers"].items():
        rng = f"{st['date_from']} → {st['date_to']}" if st["date_from"] else "n/a"
        L.append(
            f"| {re.sub(chr(92) + 's+', ' ', reg)} | {st['samples']} | {st['words']} | {st['median_words']} | {rng} | {st['tier']} |"
        )
    L += [
        "",
        "Tiers: <10 provisional · 10-29 directional · 30-99 solid · 100+ high",
        "",
        "## Dropped",
        "",
        "| reason | count |",
        "| --- | ---: |",
    ]
    L += [f"| {k} | {v} |" for k, v in s["dropped"].items()] or ["| (nothing) | 0 |"]
    L += [
        "",
        "## Redactions",
        "",
        ", ".join(f"{k}: {v}" for k, v in s["redactions"].items()) or "none",
        "",
        "## Next step",
        "",
        f"    {s['next']}",
        "",
        "Privacy: local only. The home dir is chmod 700 with a `.gitignore` of `*`; never commit or share "
        "`corpus.jsonl` — a voice corpus is an attribution key.",
    ]
    return "\n".join(L)


def resolve_home(arg, create):
    # ponytail: no implicit project-local default — a repo-controlled ./.personal-tone must be
    # chosen explicitly (--home or PERSONAL_TONE_HOME), never picked up because it exists
    home = Path(arg or os.environ.get("PERSONAL_TONE_HOME") or "~/.personal-tone").expanduser()
    if home.is_symlink() or any(
        (home / n).is_symlink() for n in ("corpus.jsonl", "corpus-report.md")
    ):
        die(
            f"{home} (or an output file in it) is a symlink — refusing; the profile home must be a real private directory"
        )
    if create:
        home.mkdir(parents=True, exist_ok=True)
        os.chmod(home, 0o700)
        gi = home / ".gitignore"
        if not gi.exists():
            gi.write_text("*\n", encoding="utf-8")
        rules = [ln.strip() for ln in gi.read_text(encoding="utf-8").splitlines()]
        if "*" not in rules or any(r.startswith("!") for r in rules):
            die(
                f"{gi} exists but does not ignore '*' — refusing to write an attribution key into a tracked folder"
            )
    return home


def parse_args(argv):
    class P(argparse.ArgumentParser):
        def error(
            self, message
        ):  # usage errors exit 1; argparse's default 2 is reserved for "nothing matched --me"
            die(message, 1)

    ap = P(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument(
        "inputs",
        nargs="+",
        metavar="INPUT",
        help=".mbox/.eml/.txt/.md/.jsonl, dir of them, Slack export",
    )
    ap.add_argument(
        "--me",
        action="append",
        required=True,
        help="your exact address, or your display name as whole words (repeatable)",
    )
    ap.add_argument(
        "--internal-domain",
        action="append",
        default=[],
        help="domain counted as internal (repeatable)",
    )
    ap.add_argument(
        "--home",
        help="profile home (default: $PERSONAL_TONE_HOME, else ~/.personal-tone; never implicit ./.personal-tone)",
    )
    ap.add_argument("--register", help="force this register on every sample")
    ap.add_argument("--min-words", type=int, default=3)
    ap.add_argument("--max-words", type=int, default=1500)
    ap.add_argument(
        "--redact-names", metavar="FILE", help="one name per line to replace with [name]"
    )
    ap.add_argument("--no-redact-recipients", action="store_true")
    ap.add_argument("--since", metavar="YYYY-MM-DD")
    ap.add_argument(
        "--until",
        metavar="YYYY-MM-DD",
        help="ignore samples after this date (e.g. pre-AI-assistant mail)",
    )
    ap.add_argument(
        "--include-undated",
        action="store_true",
        help="with --since/--until: keep records whose date is unknown (dropped by default)",
    )
    ap.add_argument(
        "--drop-flagged",
        action="store_true",
        help="drop samples with assistant leftovers instead of keeping them flagged (voice-profile skips flagged samples by default)",
    )
    ap.add_argument(
        "--date-order",
        choices=("dmy", "mdy"),
        help="WhatsApp date order when the export is ambiguous",
    )
    ap.add_argument(
        "--show-previews",
        action="store_true",
        help="with --dry-run: print short sample/drop previews (they enter the agent's context)",
    )
    ap.add_argument("--dry-run", action="store_true", help="print the report, write nothing")
    ap.add_argument(
        "--json", action="store_true", help="print the summary as JSON instead of the report"
    )
    return ap.parse_args(argv)


def main(argv=None):
    a = parse_args(argv)
    me = [m.strip().lower() for m in a.me if m.strip()]
    if not me or any(len(m) < 2 for m in me):
        die("--me must be a non-empty address or name (at least 2 characters)")
    own = own_names(me)
    internal = {d.lower().lstrip("@") for d in a.internal_domain} or {
        m.split("@", 1)[1] for m in me if "@" in m
    }
    if not a.internal_domain and internal & PUBLIC_MAIL:
        print(
            f"WARN: {sorted(internal & PUBLIC_MAIL)} is a public mail provider, not an internal domain — all email counts as external; pass --internal-domain to change",
            file=sys.stderr,
        )
        internal -= PUBLIC_MAIL
    names = load_names(a.redact_names) - own
    since = norm_date(a.since) if a.since else None
    until = norm_date(a.until) if a.until else None
    if (a.since and not since) or (a.until and not until):
        die("--since/--until must be YYYY-MM-DD")
    previews = collections.defaultdict(list)
    dropped, redactions, raw = Drops(), collections.Counter(), []
    for p in a.inputs:
        if not Path(p).exists():
            die(f"input not found: {p}")
        raw.extend(load_input(Path(p), me, dropped, a.register, a.date_order))
    seen_from = lambda c: ", ".join(f"{re.sub(r'[^!-~]', '', x)} x{k}" for x, k in c.most_common(5))  # noqa: E731
    if dropped.namesakes:
        print(
            f"WARN: skipped {dropped['other_address']} email(s) that carry your name but another address: {seen_from(dropped.namesakes)} "
            "— add --me ADDRESS for each one that is yours",
            file=sys.stderr,
        )
    if len(dropped.mine) > 1 and not any("@" in m for m in me):
        print(
            f"WARN: the name in --me matched {len(dropped.mine)} addresses: {seen_from(dropped.mine)} — if one is not you, pass --me ADDRESS "
            "instead of the name",
            file=sys.stderr,
        )
    if not raw and (dropped["not_me"] or dropped["other_address"]):
        die(
            f"no message matched --me {a.me} but {dropped['not_me'] + dropped['other_address']} came from others: pass your exact From "
            "address or display name as it appears in the export",
            2,
        )
    recs = (
        finalize(raw, a, own, names, internal, since, until, dropped, redactions, previews)
        if raw
        else []
    )
    if not recs:
        die(f"zero samples left after cleaning; dropped: {dict(sorted(dropped.items()))}")
    home = resolve_home(a.home, create=not a.dry_run)
    summary = summarize(recs, dropped, redactions, home)
    for reg, st in summary["registers"].items():
        if st["tier"] == "provisional":
            print(
                f"WARN: register {reg} has {st['samples']} sample(s): provisional, aim for 25+",
                file=sys.stderr,
            )
    if not a.dry_run:
        staged = []
        try:  # stage both outputs as unpredictable 0600 temp files, then rotate — never a half-written corpus
            for name, payload in (
                ("corpus.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs)),
                ("corpus-report.md", report_md(summary) + "\n"),
            ):
                fd, tmp = tempfile.mkstemp(prefix=f".{name}.", dir=str(home))
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(payload)
                staged.append((tmp, home / name))
            if (home / "corpus.jsonl").exists():
                os.replace(
                    str(home / "corpus.jsonl"), str(home / "corpus.prev.jsonl")
                )  # one backup of the last build
            for tmp, dest in staged:
                os.replace(tmp, str(dest))
        except BaseException:
            for tmp, _ in staged:
                Path(tmp).unlink(missing_ok=True)
            raise
    if a.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(report_md(summary))
        if a.dry_run and not a.show_previews:
            print(
                "\n(dry run: counts and reasons only; add --show-previews to see sample and drop excerpts — they enter the agent's context)"
            )
        if a.dry_run and a.show_previews:
            print("\nSample previews (dry run, seeded):")
            for r in random.Random(0).sample(recs, min(3, len(recs))):  # noqa: S311 - a repeatable preview, not a secret
                print(f"  [{r['register']}] {r['text'][:80]!r}")
            if previews:
                print(
                    "\nDropped examples (up to 5 per reason; adjust --min-words / --max-words / --include-undated to keep):"
                )
                for reason, items in sorted(previews.items()):
                    for it in items:
                        print(f"  {reason}: {it}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
