#!/usr/bin/env python3
"""Self-test for build_corpus.py: synthetic mbox + WhatsApp + Slack + md in a temp dir."""

import contextlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("build_corpus.py")
sys.path.insert(0, str(SCRIPT.parent))
import build_corpus  # noqa: E402

MBOX = """From alex@example.com Mon Mar  2 10:00:00 2026
From: Alex Example <alex@example.com>
To: Anna Kovacs <anna@client.com>
Subject: Re: Deck
Date: Mon, 2 Mar 2026 11:00:00 +0100
Content-Type: text/plain; charset="utf-8"

Hi Anna,

Thanks for sending the deck over, I will go through it tonight and call you at +36 30 123 4567 tomorrow.

Best,
Alex

Alex Example
CTO, Example Ltd
+36 30 999 8888
www.example.com

On Mon, 2 Mar 2026 at 10:00, Anna Kovacs <anna@client.com>
wrote:
> Hi Alex, here is the deck we discussed.

From alex@example.com Tue Mar  3 09:00:00 2026
From: Alex Example <alex@example.com>
To: bob@example.com
Subject: standup
Date: Tue, 3 Mar 2026 09:00:00 +0100
Content-Type: text/plain; charset="utf-8"

Quick one, can we move standup to ten tomorrow? I have the dentist at nine.

From alex@example.com Wed Mar  4 09:00:00 2026
From: Alex Example <alex@example.com>
To: bob@example.com
Subject: proposal
Date: Wed, 4 Mar 2026 09:00:00 +0100
Content-Type: text/plain; charset="utf-8"

Certainly! Here's a draft of the proposal you asked for, let me know what you think.

From anna@client.com Thu Mar  5 09:00:00 2026
From: Anna Kovacs <anna@client.com>
To: Alex Example <alex@example.com>
Subject: Re: Deck
Date: Thu, 5 Mar 2026 09:00:00 +0100
Content-Type: text/plain; charset="utf-8"

Great, thanks Alex, looking forward to your comments on the deck.

From noreply@calendar.google.com Fri Mar  6 09:00:00 2026
From: Alex Example via Calendar <noreply@calendar.google.com>
To: bob@example.com
Subject: Invitation: standup
Date: Fri, 6 Mar 2026 09:00:00 +0100
Content-Type: text/plain; charset="utf-8"

You have been invited to the following event, standup at ten, by Alex Example.

From alex@example.com Sat Mar  7 09:00:00 2026
From: Alex Example <alex@example.com>
To: carol@example.com
Subject: standup again
Date: Sat, 7 Mar 2026 09:00:00 +0100
Content-Type: text/plain; charset="utf-8"

Quick one, can we move standup to ten tomorrow? I have the dentist at nine.

"""

WA_DM = """[13/03/2026, 14:03:11] Messages and calls are end-to-end encrypted. No one outside of this chat can read them.
[12/03/2026, 14:03:20] Anna Kovacs: hey, can you send the deck?
[12/03/2026, 14:04:02] Alex Example: Sure, I can send the deck over tonight
after the call, give me an hour or so
[12/03/2026, 14:04:30] Alex Example: <Media omitted>
[12/03/2026, 14:05:00] Alex Example: ok
"""

WA_GROUP = """13/03/2026, 15:00 - Anna Kovacs: who is joining the offsite next week?
12/03/2026, 15:01 - Bob Smith: me
12/03/2026, 15:02 - Alex Example: I am in, will book the train tickets tonight for all of us
"""

USERS = [
    {
        "id": "U01",
        "name": "alex",
        "real_name": "Alex Example",
        "profile": {"email": "alex@example.com"},
    },
    {"id": "U02", "name": "bob", "real_name": "Bob Smith", "profile": {"email": "bob@example.com"}},
]
SLACK_DM = [
    {
        "user": "U01",
        "ts": "1.0",
        "text": "Hey <@U02> can you review the PR today? <https://github.com/x/y|link>",
    },
    {"user": "U02", "ts": "2.0", "text": "sure, on it after lunch, will ping you"},
]
SLACK_CHAN = [
    {
        "user": "U01",
        "ts": "3.0",
        "subtype": "channel_join",
        "text": "<@U01> has joined the channel",
    },
    {
        "user": "U01",
        "ts": "4.0",
        "text": "Deploy is done, please smoke test the staging env when you can folks",
    },
]

EML = """From: Alex Example <alex@example.com>
To: "Kovacs, Anna" <anna@client.com>, bob@partner.io
Cc: Alex Example <alex@example.com>
Subject: =?utf-8?q?Sz=C3=A9p_napot?=
Date: Sun, 1 Mar 2026 09:00:00 +0100
Content-Type: text/html; charset="utf-8"

<html><head><style>p{color:red}</style></head><body>
<div>Hi Anna,</div><div><br></div>
<div>Ping me on +1 (555) 123-4567 or alex@example.com, the spec is at https://example.com/spec?x=1.</div>
<div>Deadline is 2026-03-12 and the order id is 123456789012.</div>
<div><br></div><div>Cheers</div>
<div class="gmail_quote">On Sat, Feb 28, 2026 at 10:00 AM Anna Kovacs &lt;anna@client.com&gt; wrote:<br>
<blockquote>Old text here that must vanish.</blockquote></div>
<script>alert(1)</script></body></html>
"""

POST_MD = """register: post
channel: post
date: 2026-01-15

Shipped the new onboarding flow today, three weeks from idea to production and no rollback needed.
"""


def run(*args):
    p = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


class BuildCorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        (root / "sent.mbox").write_text(MBOX, encoding="utf-8")
        (root / "wa_dm.txt").write_text(WA_DM, encoding="utf-8")
        (root / "wa_group.txt").write_text(WA_GROUP, encoding="utf-8")
        (root / "post.md").write_text(POST_MD, encoding="utf-8")
        (root / "eml").mkdir()
        (root / "eml" / "one.eml").write_text(EML, encoding="utf-8")
        slack = root / "slack"
        (slack / "D01ABCDEF").mkdir(parents=True)
        (slack / "general").mkdir()
        (slack / "users.json").write_text(json.dumps(USERS))
        (slack / "D01ABCDEF" / "2026-03-01.json").write_text(json.dumps(SLACK_DM))
        (slack / "general" / "2026-03-02.json").write_text(json.dumps(SLACK_CHAN))
        cls.home = root / "home"
        cls.inputs = [
            str(root / n)
            for n in ("sent.mbox", "wa_dm.txt", "wa_group.txt", "post.md", "slack", "eml")
        ]
        code, out, err = run(
            *cls.inputs,
            "--me",
            "alex@example.com",
            "--me",
            "Alex Example",
            "--internal-domain",
            "example.com",
            "--home",
            str(cls.home),
            "--json",
        )
        assert code == 0, (code, out, err)
        cls.summary = json.loads(out)
        cls.recs = [json.loads(ln) for ln in (cls.home / "corpus.jsonl").read_text().splitlines()]
        cls.by_reg = {}
        for r in cls.recs:
            cls.by_reg.setdefault(r["register"], []).append(r)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_only_own_messages_kept(self):
        self.assertEqual(len(self.recs), 9)  # incl. the flagged assistant-leftover sample
        texts = " ".join(r["text"] for r in self.recs)
        self.assertNotIn("looking forward to your comments", texts)  # Anna's email
        self.assertNotIn("can you send the deck", texts)  # Anna on WhatsApp
        self.assertNotIn("after lunch", texts)  # Bob on Slack
        self.assertNotIn("invited to the following event", texts)  # noreply

    def test_email_cleaning_and_redaction(self):
        r = next(r for r in self.recs if r["source"] == "sent.mbox" and r["audience"] == "external")
        self.assertNotIn("deck we discussed", r["text"])
        self.assertNotIn("wrote:", r["text"])
        self.assertNotIn("CTO", r["text"])
        self.assertNotIn("999 8888", r["text"])
        self.assertIn("Best,\nAlex", r["text"])
        self.assertTrue(r["text"].endswith("Best,\nAlex"), r["text"])
        self.assertIn("[phone]", r["text"])
        self.assertNotIn("+36", r["text"])
        self.assertIn("Hi [name],", r["text"])
        self.assertNotIn("Anna", r["text"])
        self.assertTrue(any(f.startswith("redacted:") for f in r["flags"]), r["flags"])
        self.assertEqual(r["subject"], "Re: Deck")
        self.assertEqual(r["date"], "2026-03-02")
        self.assertEqual(r["audience"], "external")
        self.assertEqual(r["to_count"], 1)

    def test_html_eml(self):
        r = next(r for r in self.recs if r["source"] == "one.eml")
        self.assertEqual(r["subject"], "Szép napot")  # RFC 2047 decoded
        self.assertEqual(
            r["text"],
            "Hi [name],\n\nPing me on [phone] or [email], the spec is at [url]\n"  # two <div>s in a row are two lines, not two paragraphs
            "Deadline is 2026-03-12 and the order id is [number].\n\nCheers",
        )
        self.assertEqual(
            (r["register"], r["to_count"], r["flags"]), ("email-external", 3, ["redacted:5"])
        )

    def test_drop_reasons(self):
        d = self.summary["dropped"]
        self.assertNotIn(
            "ai_leftover", d
        )  # kept, flagged (voice-profile skips it); --drop-flagged drops it
        flagged = [r for r in self.recs if "ai_leftover" in r["flags"]]
        self.assertEqual(len(flagged), 1)
        self.assertIn("Certainly", flagged[0]["text"])
        _, out, _ = run(
            *self.inputs,
            "--me",
            "alex@example.com",
            "--me",
            "Alex Example",
            "--internal-domain",
            "example.com",
            "--home",
            str(self.home / "drop"),
            "--drop-flagged",
            "--json",
        )
        self.assertEqual(json.loads(out)["dropped"]["ai_leftover"], 1)
        self.assertEqual(d["duplicate"], 1)
        self.assertEqual(d["automated"], 1)
        self.assertEqual(d["not_me"], 5)  # Anna email, Anna WA, Anna+Bob WA group, Bob Slack
        self.assertEqual(d["system"], 2)  # <Media omitted> + channel_join
        self.assertEqual(d["too_short"], 1)  # "ok"

    def test_registers(self):
        regs = {k: len(v) for k, v in self.by_reg.items()}
        self.assertEqual(
            regs,
            {"email-external": 2, "email-internal": 2, "chat-dm": 2, "chat-group": 2, "post": 1},
        )
        internal = next(r for r in self.by_reg["email-internal"] if "standup to ten" in r["text"])
        self.assertEqual(internal["audience"], "internal")
        sources = {r["source"] for r in self.by_reg["chat-dm"]}
        self.assertEqual(sources, {"wa_dm.txt", "D01ABCDEF/2026-03-01.json"})
        sources = {r["source"] for r in self.by_reg["chat-group"]}
        self.assertEqual(sources, {"wa_group.txt", "general/2026-03-02.json"})
        (post,) = self.by_reg["post"]
        self.assertEqual(
            (post["channel"], post["date"], post["id"][:2]), ("post", "2026-01-15", "p-")
        )

    def test_chat_details(self):
        wa = next(r for r in self.recs if r["source"] == "wa_dm.txt")
        self.assertEqual(
            wa["text"],
            "Sure, I can send the deck over tonight\nafter the call, give me an hour or so",
        )
        self.assertEqual(
            wa["date"], "2026-03-12"
        )  # order inferred from the 13/03 line in the same file
        slack = next(r for r in self.recs if r["source"].startswith("D01"))
        self.assertEqual(slack["text"], "Hey [name] can you review the PR today? [url]")

    def test_record_shape_and_order(self):
        keys = [
            "id",
            "register",
            "channel",
            "audience",
            "date",
            "lang",
            "words",
            "subject",
            "is_reply",
            "text",
            "source",
            "to_count",
            "flags",
        ]
        for r in self.recs:
            self.assertEqual(list(r), keys)
            self.assertEqual(r["words"], len(r["text"].split()))
            self.assertEqual(r["lang"], "en")
        self.assertEqual(
            [r["date"] or "9999-99-99" for r in self.recs],
            sorted(r["date"] or "9999-99-99" for r in self.recs),
        )
        code, out, _ = run(
            *self.inputs,
            "--me",
            "alex@example.com",
            "--me",
            "Alex Example",
            "--internal-domain",
            "example.com",
            "--home",
            str(self.home),
            "--json",
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), self.summary)  # deterministic
        self.assertEqual(
            [json.loads(ln) for ln in (self.home / "corpus.jsonl").read_text().splitlines()],
            self.recs,
        )

    def test_home_dir_and_report(self):
        self.assertEqual(stat.S_IMODE(os.stat(self.home).st_mode), 0o700)
        self.assertEqual((self.home / ".gitignore").read_text(), "*\n")
        report = (self.home / "corpus-report.md").read_text()
        for needle in (
            "| email-external | 2 |",
            "provisional",
            "| duplicate | 1 |",
            "stylometry.py --home",
            "chmod 700",
        ):
            self.assertIn(needle, report)
        self.assertNotIn("standup to ten", report)  # no message text in the report

    def test_home_that_git_could_track_is_refused(self):
        for i, rules in enumerate(("", "*.log\n", "*\n!corpus.jsonl\n")):
            home = Path(self.tmp.name) / f"tracked{i}"
            home.mkdir()
            (home / ".gitignore").write_text(rules)
            code, _, err = run(self.inputs[0], "--me", "alex@example.com", "--home", str(home))
            self.assertEqual(code, 1, rules)
            self.assertIn("does not ignore", err)
            self.assertFalse((home / "corpus.jsonl").exists())

    def test_exit_2_when_me_matches_nothing(self):
        code, _, err = run(self.inputs[0], "--me", "nobody@example.com", "--home", str(self.home))
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("ERROR:"), err)
        self.assertIn("--me", err)

    def test_dry_run_writes_nothing(self):
        home = Path(self.tmp.name) / "dry-home"
        code, out, err = run(
            self.inputs[0],
            "--me",
            "alex@example.com",
            "--home",
            str(home),
            "--dry-run",
            "--show-previews",
        )
        self.assertEqual(code, 0, err)
        self.assertFalse(home.exists())
        self.assertIn("Sample previews", out)

    def test_usage_error_is_exit_1(self):
        code, _, err = run(self.inputs[0])  # missing --me
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("ERROR:"), err)


class GateFixesTest(unittest.TestCase):
    """Regressions from the implementation review: identity matching, MIME attachments, undated cutoffs, name stoplist."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        import email.message
        import mailbox

        box = mailbox.mbox(str(self.root / "m.mbox"))

        def add(frm, to, subject, body, attach=None, date="Mon, 02 Mar 2026 10:00:00 +0000"):
            m = email.message.EmailMessage()
            m["From"], m["To"], m["Subject"] = frm, to, subject
            if date:
                m["Date"] = date
            m.set_content(body)
            if attach:
                inner = email.message.EmailMessage()
                inner["From"] = "Third Party <tp@else.com>"
                inner["Subject"] = "fwd"
                inner.set_content(attach)
                m.add_attachment(inner)
            box.add(m)

        add(
            "Ann Lee <ann@corp.com>",
            "Will Smith <will@else.com>",
            "hi",
            "Hi Will,\n\nI will send the deck tonight, will do.\n\nBest,\nAnn",
        )
        add(
            "Joann Other <joann@corp.com>",
            "x@else.com",
            "no",
            "Not Ann's message at all, twenty words of someone else talking about nothing in particular here",
        )
        add(
            "Ann Lee <ann@corp.com>",
            "y@else.com",
            "attach",
            "Outer body from Ann with enough words to pass the minimum easily.",
            attach="SECRET_CANARY attached third party text",
        )
        add(
            "Ann Lee <ann@corp.com>",
            "z@else.com",
            "undated",
            "This message has no date header but plenty of words to survive cleaning.",
            date=None,
        )
        box.close()

    def tearDown(self):
        self.tmp.cleanup()

    def run_it(self, *extra):
        return run(str(self.root / "m.mbox"), "--home", str(self.root / "home"), "--json", *extra)

    def test_identity_is_exact_not_substring(self):
        code, out, _ = self.run_it("--me", "ann")
        recs = [
            json.loads(ln) for ln in (self.root / "home" / "corpus.jsonl").read_text().splitlines()
        ]
        self.assertTrue(all("joann" not in r["source"] for r in recs))
        self.assertEqual(json.loads(out)["dropped"].get("not_me"), 1)  # Joann was rejected
        code, out, _ = run(
            str(self.root / "m.mbox"), "--home", str(self.root / "home2"), "--me", "", "--json"
        )
        self.assertNotEqual(code, 0)

    def test_attached_message_is_not_the_body(self):
        self.run_it("--me", "ann@corp.com")
        text = (self.root / "home" / "corpus.jsonl").read_text()
        self.assertNotIn("SECRET_CANARY", text)
        self.assertIn("Outer body from Ann", text)

    def test_undated_dropped_with_until(self):
        _, out, _ = self.run_it("--me", "ann@corp.com", "--until", "2026-12-31")
        self.assertEqual(json.loads(out)["dropped"].get("unknown_date"), 1)
        _, out, _ = run(
            str(self.root / "m.mbox"),
            "--home",
            str(self.root / "home3"),
            "--me",
            "ann@corp.com",
            "--until",
            "2026-12-31",
            "--include-undated",
            "--json",
        )
        self.assertNotIn("unknown_date", json.loads(out)["dropped"])

    def test_common_word_names_not_globally_redacted(self):
        self.run_it("--me", "ann@corp.com")
        recs = [
            json.loads(ln) for ln in (self.root / "home" / "corpus.jsonl").read_text().splitlines()
        ]
        r = next(r for r in recs if "deck" in r["text"])
        self.assertIn("I will send the deck", r["text"])  # 'will' stays a verb
        self.assertTrue(all(len(x["id"].split("-")[1]) >= 12 for x in recs))
        self.assertEqual(len({x["id"] for x in recs}), len(recs))


def clean(text):
    return build_corpus.tidy(build_corpus.clean_email(text, {"alex"}))


def redacted(text, names=(), inflected=False):
    return build_corpus.redact(text, set(names), build_corpus.Drops(), inflected)[0]


class ForeignTextTest(unittest.TestCase):
    """Other people's words must not reach the corpus, whatever client, locale or export format they come in."""

    MINE = "Works for me, I will send it tomorrow."

    def test_quoted_reply_in_many_clients(self):
        tail = "\n\nthird party secret"
        for name, quote in {
            "gmail hu": "Kovács Anna <anna@client.com> ezt írta (időpont: 2026. márc. 2., H, 10:00):\n\n> x",
            "gmail hu wrapped": "Kovács Anna <anna@client.com> ezt írta (időpont: 2026. márc.\n2., H, 10:00):\n\n> x",
            "gmail nl wrapped": "Op ma 2 mrt 2026 om 10:00 schreef Anna <\nanna@client.com>:\n\n> x",
            "gmail ja": "2026年3月2日(月) 10:00 Anna <anna@client.com>:\n\n> x",
            "thunderbird de, no address": "Anna Kovács schrieb am 02.03.26 um 10:00:\n> x",
            "outlook en": "From: Anna\nSent: Monday\nTo: Alex" + tail,
            "outlook in gmail text": "*From:* Anna <anna@client.com>\n*Sent:* Monday\n*To:* Alex"
            + tail,
            "outlook de": "Von: Anna\nGesendet: Montag\nAn: Alex\nBetreff: Deck" + tail,
            "outlook hu": "Feladó: Anna\nElküldve: hétfő\nCímzett: Alex\nTárgy: Deck" + tail,
            "outlook old de": "-----Ursprüngliche Nachricht-----" + tail,
            "apple forward": "Begin forwarded message:" + tail,
            "ios signature de": "Von meinem iPhone gesendet",
        }.items():
            with self.subTest(name):
                self.assertEqual(clean(f"{self.MINE}\n\n{quote}"), self.MINE)

    def test_html_quotes_need_no_known_wording(self):
        for quote in (
            '<div class="gmail_quote"><div class="gmail_attr">Kovács Anna ezt írta:</div><blockquote>secret</blockquote></div>',
            '<div id="divRplyFwdMsg"><b>Lähettäjä:</b> Anna</div><div>secret</div>',
        ):
            self.assertEqual(
                clean(build_corpus.html_to_text(f"<div>{self.MINE}</div>{quote}")), self.MINE
            )

    def test_own_text_is_not_mistaken_for_a_quote(self):
        for text in (
            "My answers for the Friday call:\n- one thing\n- two things",
            "From: Budapest to Vienna is fine for me.\nLet me know which train you take.",
            "Hi Anna,\n\nPlease ask the Engineer about this.",
            "Ich habe dir die Outlook Datei gesendet\nund warte auf dich.",
        ):
            self.assertEqual(clean(text), text)
        self.assertEqual(
            clean("Fine.\n\n>From now on I will send it on Fridays."),
            "Fine.\n\nFrom now on I will send it on Fridays.",
        )

    def test_hard_wrapped_mail_is_rejoined(self):
        text = (
            "I wanted to check one thing with you before the meeting tomorrow because the\nnumbers in the second table do not "
            "match what finance sent me last week.\n\nThanks,\nAlex"
        )
        self.assertEqual(clean(text), text.replace("the\nnumbers", "the numbers"))

    def eml(
        self,
        extra="",
        frm="Alex Example <alex@example.com>",
        body="Plain words that Alex wrote himself.",
    ):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "m.eml"
            f.write_text(f"From: {frm}\nTo: anna@client.com\n{extra}\n{body}\n", encoding="utf-8")
            drops = build_corpus.Drops()
            return [
                s["text"].strip()
                for s in build_corpus.load_eml(f, ["alex@example.com", "alex"], drops)
            ], dict(drops)

    def test_mail_that_only_looks_like_mine(self):
        self.assertEqual(self.eml()[0], ["Plain words that Alex wrote himself."])
        self.assertEqual(self.eml(frm="Alex Jones <alex.j@client.com>"), ([], {"other_address": 1}))
        self.assertEqual(self.eml(frm='"alex@example.com via List" <list@else.com>')[0], [])
        self.assertEqual(self.eml("X-Gmail-Labels: Spam,Unread\n"), ([], {"spam_or_draft": 1}))
        self.assertEqual(self.eml("X-Gmail-Labels: Drafts\n"), ([], {"spam_or_draft": 1}))

    def test_inline_text_attachment_is_not_the_body(self):
        part = "--zz\nContent-Type: {}\n\n{}\n"
        body = (
            part.format("text/html", "<p>Mine</p>")
            + part.format(
                'text/plain; name="log.txt"\nContent-Disposition: inline; filename="log.txt"',
                "SECRET",
            )
            + "--zz--"
        )
        self.assertEqual(
            self.eml("Content-Type: multipart/mixed; boundary=zz\n", body=body)[0], ["Mine"]
        )
        body = (
            part.format("text/plain", "") + part.format("text/html", "<p>Only here</p>") + "--zz--"
        )
        self.assertEqual(
            self.eml("Content-Type: multipart/alternative; boundary=zz\n", body=body)[0],
            ["Only here"],
        )

    def whatsapp(self, text, me=("alex",)):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "chat.txt"
            f.write_text(text, encoding="utf-8")
            return [
                (s["register"], s["date"], s["text"])
                for s in build_corpus.load_textfile(f, list(me), build_corpus.Drops(), None)
            ]

    def test_whatsapp_date_formats_by_phone_region(self):
        for head in (
            "2026. 01. {}. 10:15 - ",
            "[2026. 01. {}. 10:15:30] ",
            "2026-01-{} 10:15 - ",
            "{}-01-2026, 10:15 - ",
            "{}.01.26, 10:15 - ",
            "[{}/01/26, 10.15.30] ",
            "{}.1.2026 klo 10.15 - ",
            "{}.01.2026 ÖS 09:07 - ",
            "1/{}/26, 9:07\u202fPM - ",
            "{}.01.26, 1:15 nachm. - ",
            "[2026. 1. {}. 오후 3:45:00] ",
            "{}/01/2026، 10:15 - ",
        ):
            with self.subTest(head):
                chat = "".join(
                    head.format(d) + m + "\n"
                    for d, m in (
                        ("05", "Kovács Anna: secret one"),
                        ("13", "Alex: my own line"),
                        ("14", "Kovács Anna: secret two"),
                    )
                )
                self.assertEqual(self.whatsapp(chat), [("chat-dm", "2026-01-13", "my own line")])

    def test_whatsapp_generated_text(self):
        chat = (
            "[05/01/2026, 10:15:30] Anna: hello there\n\u200e[13/01/2026, 10:15:31] Alex: \u200eBild weggelassen\n"
            "[13/01/2026, 10:16:31] Alex: tonight for sure \u200e<This message was edited>\n[13/01/2026, 10:17:31] Alex: ask @\u2068Bob Smith\u2069\n"
            "[13/01/2026, 10:18:31] Alex: <Medien ausgeschlossen>\n"
        )
        self.assertEqual([t for _, _, t in self.whatsapp(chat)], ["tonight for sure", "ask [name]"])

    def test_two_namesakes_in_a_chat_are_an_error(self):
        chat = (
            "[05/01/2026, 10:15:30] Alex Smith: secret\n[13/01/2026, 10:15:31] Alex Jones: mine\n"
        )
        with self.assertRaises(SystemExit) as e, contextlib.redirect_stderr(io.StringIO()):
            self.whatsapp(chat)
        self.assertEqual(e.exception.code, 2)
        self.assertEqual(len(self.whatsapp(chat, me=("alex jones",))), 1)

    def test_unknown_chat_log_is_skipped_not_attributed(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(
                self.whatsapp(
                    "[2026-01-05 13:47:27] <anna> secret\n[2026-01-05 13:48:27] <alex> mine\n"
                ),
                [],
            )
        self.assertIn("looks like a chat log", err.getvalue())

    def test_slack_enterprise_export_and_member_names(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "D01ABCDEF").mkdir()
            (root / "org_users.json").write_text(
                json.dumps(
                    [
                        {
                            "id": "U1",
                            "name": "alex",
                            "real_name": "Alex Example",
                            "profile": {"email": "alex@example.com"},
                        },
                        {
                            "id": "U2",
                            "name": "alexj",
                            "real_name": "Alex Jones",
                            "profile": {"email": "aj@example.com"},
                        },
                        {"id": "U3", "name": "zs", "real_name": "Szabó Zsófi"},
                    ]
                )
            )
            (root / "dms.json").write_text(
                json.dumps([{"id": "D01ABCDEF", "members": ["U1", "U3"]}])
            )
            (root / "D01ABCDEF" / "2026-03-01.json").write_text(
                json.dumps(
                    [
                        {"user": "U1", "text": "Zsófi tudja <!subteam^S1|@ops>"},
                        {"user": "U3", "text": "secret"},
                    ]
                )
            )
            (s,) = build_corpus.load_input(
                root, ["alex@example.com", "alex"], build_corpus.Drops(), None
            )
        self.assertEqual(redacted(s["text"], s["to_names"]), "[name] tudja [name]")

    def test_apple_mail_package(self):
        with tempfile.TemporaryDirectory() as d:
            pkg = Path(d) / "Sent.mbox"
            pkg.mkdir()
            (pkg / "mbox").write_text(
                "From x Mon Mar  2 10:00:00 2026\nFrom: alex@example.com\n\nHello from Apple Mail.\n\n"
            )
            for path in (pkg, pkg / "mbox"):
                self.assertEqual(
                    len(
                        build_corpus.load_input(
                            path, ["alex@example.com"], build_corpus.Drops(), None
                        )
                    ),
                    1,
                )


class RedactionTest(unittest.TestCase):
    def test_numbers(self):
        for secret in (
            "+36 30 123 4567",
            "06-30/123-4567",
            "+36 30/123-45-67",
            "0170/1234567",
            "(555) 123-4567",
            "HU42 1177 3016 1111 1018 0000 0000",
            "GB29 NWBK 6016 1331 9268 19",
            "FR14 2004 1010 0505 0001 3M02 606",
            "DE89370400440532013000",
            "4111 1111 1111 1111",
        ):
            self.assertIn(
                redacted(f"see {secret} ok"), ("see [phone] ok", "see [number] ok"), secret
            )
        for plain in (
            "2026. 03. 12. 14:00",
            "2026.03.12.",
            "12.03.2026 14.30",
            "12/03/2026",
            "2026-03-12",
            "2025/2026",
            "2019-2024",
        ):
            self.assertEqual(redacted(f"see {plain} ok"), f"see {plain} ok")

    def greet(self, text, to=""):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "m.eml").write_text(
                f"From: alex@example.com\nTo: {to or 'x@client.com'}\nContent-Type: text/plain; charset=utf-8\n\n{text}\n",
                encoding="utf-8",
            )
            code, _, err = run(d, "--me", "alex@example.com", "--home", d + "/home")
            self.assertEqual(code, 0, err)
            return json.loads((Path(d) / "home" / "corpus.jsonl").read_text(encoding="utf-8"))[
                "text"
            ]

    def test_greeting_names(self):
        for text in (
            "Hi all,\n\nWe all agree that all of it is fine.",
            "Hi there,\n\nIs there any news?",
            "hey can you send it? we can wait",
        ):
            self.assertEqual(self.greet(text), text)  # everyday words are not names
        self.assertEqual(
            self.greet("Kedves Éva!\n\nSzólok Évának is róla."),
            "Kedves [name]!\n\nSzólok [name] is róla.",
        )
        self.assertEqual(
            self.greet("Dear Mr. Smith,\n\nThe Smith copy is here."),
            "Dear Mr. [name],\n\nThe [name] copy is here.",
        )
        self.assertEqual(
            self.greet("Hi Anna and Bence,\n\nBence can take it."),
            "Hi [name] and [name],\n\n[name] can take it.",
        )

    def test_office_display_name_leaves_its_words_alone(self):
        text = "Can the support team look at this and tell me?"
        self.assertEqual(self.greet(text, '"The Support and Sales Team" <s@client.com>'), text)

    def test_long_blob_is_linear(self):
        start = time.monotonic()
        redacted("a" * 2_000_000)
        self.assertLess(time.monotonic() - start, 20)

    def test_language(self):
        for text, lang in (
            ("Das passt gut, ich melde mich morgen", "other"),
            ("Szia, holnap ott leszek", "other"),
            ("nope, check the other folder", "en"),
            ("ok super", None),
        ):
            self.assertEqual(build_corpus.lang_of(text), lang)
        self.assertFalse(build_corpus.AI_LEFTOVER.search("I use it as an aid for the call"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
