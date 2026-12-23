---
name: voice-corpus
description: Builds a cleaned, redacted corpus of the user's own sent messages from mbox/eml, Slack, WhatsApp exports or pasted samples - keeps only what they wrote, strips quoted replies and signatures. Use when the user wants to import, ingest, clean, prep, or redact their sent mail or chat export as writing samples. Not for analyzing style, drafting, scoring a draft, or anyone else's messages.
license: MIT
argument-hint: "<export path(s)> --me <address or name>"
metadata:
  pipeline: "voice-corpus -> voice-profile -> voice-write / voice-check -> voice-calibrate"
---

# voice-corpus

Turns raw exports into `corpus.jsonl`: one line per message the user actually wrote,
quoted replies and signatures cut, automated mail dropped, assistant leftovers flagged,
third-party emails/phones/URLs/names redacted, each sample tagged with a register
(`email-internal`, `email-external`, `chat-dm`, `chat-group`, `doc`). Everything
downstream (profile, write, check, calibrate) reads this file.

The failure it fixes: a Sent export is often mostly other people's text (quoted threads,
signatures, calendar mail, forwarded content) plus AI-assisted drafts the user hit Send
on. Measuring that measures a chimera, and the profile then "solidly" describes someone
else. Practitioner logs put the foreign share of a raw Sent export around half.

## When to use

- "here's my Takeout mbox / my Sent.mbox / these .eml files, build my writing corpus"
- "import my WhatsApp / Slack export, only my messages"
- "clean my sent mail export: strip the quoted replies and signatures"
- "prep my emails for the voice profile, redact names"

## When NOT to use

- Measuring style or writing the profile → `voice-profile` (it needs this corpus first).
- Drafting, scoring a draft, or logging corrections → `voice-write`, `voice-check`,
  `voice-calibrate`.
- Anyone else's messages (a manager's, a client's, a "colleague to enrich the profile"):
  refuse. These skills model the user's own voice only; profiling others from their mail
  is a consent and impersonation problem, not a corpus problem.
- Format conversion as such (`.pst` → `.mbox`): point to `references/export-guide.md`.

## Workflow

1. **Collect the inputs.** Ask for, or find, the export files. Supported directly:
   `.mbox` (also the folder Apple Mail exports), `.eml` (files or folders), an unzipped
   Slack JSON export, WhatsApp `.txt` exports in any region's date format, `.txt`/`.md` files (one sample each, optional
   `register:`/`date:` header lines), `.jsonl` with a `text` field. Export paths per
   platform: `references/export-guide.md`.
2. **Identify the user.** `--me` takes the address or display name exactly as it appears
   in the export (repeatable): addresses match exactly, names as whole words (`ann` does
   not match "Joann"). Pass every address the user sends from: once one address is given,
   mail with the right name but another address is skipped and the address is printed, because
   it may be a namesake. Show those addresses to the user and add `--me` for the real ones.
   Two people matching in one chat or Slack export is an error. Internal domains
   (`--internal-domain`) default to the domain of the `--me` address. Names in `--me` are
   never redacted; they are the sign-off. Plain `.txt`/`.md`/`.jsonl` samples have no
   author field: they are the user's by assertion and carry the flag `unattributed`.
3. **Dry-run first** — it prints counts and drop reasons only (add `--show-previews` if the
   user wants to see short excerpts; those enter the model context):
   ```bash
   python3 "${CLAUDE_SKILL_DIR}/scripts/build_corpus.py" <inputs...> \
     --me dom@example.com --me "Dom" --internal-domain example.com --dry-run
   ```
   Useful switches: `--since/--until YYYY-MM-DD` (e.g. `--until 2022-12-31` for a
   pre-assistant corpus), `--min-words 3`, `--max-words 1500` (longer = pasted content),
   `--drop-flagged` (drop assistant-leftover samples instead of keeping them flagged),
   `--date-order dmy|mdy` (WhatsApp exports whose dates are ambiguous), `--include-undated`
   (with a date cutoff, undated records are dropped as `unknown_date` unless this is set),
   `--redact-names FILE` (extra names → `[name]`), `--register NAME` (force one register),
   `--home DIR` (default `$PERSONAL_TONE_HOME`, else `~/.personal-tone`; a project-local
   folder is never picked up implicitly).
4. **Run for real** (same command without `--dry-run`). Exit 2 means nothing matched
   `--me` (the most common mistake; copy the From header verbatim) or that two people did. Exit 1 means zero
   samples survived cleaning; read the drop table. `unreadable_chat` means a chat log in an
   unknown format was skipped whole, so nobody else's lines could pass as the user's:
   convert it to `.jsonl` with only their own messages.
5. **Report from the script output**, not from the corpus: samples and words per
   register with their coverage tier (`<10 provisional · 10–29 directional · 30–99
   solid · 100+ high` — a sample count, not a statistical confidence), drops by reason,
   flagged samples, redaction counts. Say what would raise a thin
   register (more months, another channel), and that `email-internal` and
   `email-external` are the two registers most people need first.
6. **Hand off**: the next step is `voice-profile` (`stylometry.py --home <home>`). Do not
   run it unasked.

## Output spec

`<home>/corpus.jsonl` (0600) and `<home>/corpus-report.md`; the home directory is created
0700 with a `.gitignore` of `*`; a rebuild keeps the previous file as `corpus.prev.jsonl`.
Record keys: `id, register, channel, audience, date, lang, words, subject, is_reply, text,
source, to_count, flags`. "Own" means attributed to the configured identity (`From:`,
Slack user id, WhatsApp sender name) — an alias or a shared account is the user's call.
Register for email: `email-internal` only when every recipient domain is internal
(public providers such as gmail.com are never inferred as internal); otherwise
`email-external`. Deterministic: the same inputs produce the same file.

## Privacy, stated plainly

- The corpus stays on disk under the user's control; the script makes no network calls.
  But anything an agent later reads into context (profile, exemplars, samples) goes to
  the model provider under its data policy. Never `cat corpus.jsonl` into the chat.
- A corpus is an attribution key: LLM stylometry re-identifies senders at scale (74 %
  top-5 on Enron at 174 senders, arXiv:2601.12407), and chat logs can reveal personality
  traits (shown on ChatGPT logs, arXiv:2604.19785). Never commit it; `.gitignore` is a convenience, not access control.
- Names of recipients, chat partners and people greeted are replaced by `[name]` by default,
  so opener patterns survive (`hi {name}`) while colleagues' names do not. Names that are also
  everyday words (Will, Mark, May) are replaced only in the greeting; in Slack channels only
  full names and @mentions are. Other people named in the text stay unless they are in
  `--redact-names FILE`: ask the user for that list. Subjects get the
  same treatment; `source` stores file basenames only.
- This is best-effort pseudonymisation, not anonymisation: emails, URLs, phone, card and
  bank account numbers (IBAN) and the names above are replaced; organisations, addresses and
  confidential content stay. Review the report and grep the corpus before trusting it.

## Gotchas

- **Only top-posted replies survive whole.** Everything from the first quoted line on is
  dropped, so answers typed below or between quotes are lost; and quoted text without a
  `>` or a known reply header stays in. If the report's word medians look too high for the
  user, look for the second case.
- **An "All mail" export also holds drafts and spam.** Messages Gmail labels Spam or Drafts
  are dropped as `spam_or_draft` (English label names only), because spam often forges the
  user's own address. Prefer a Sent-only export.
- **AI-assisted mail poisons extraction.** Samples with high-precision assistant
  leftovers ("Would you like me to…", "Certainly!", "Great question", "As an AI") are kept
  but flagged `ai_leftover`, and `voice-profile` skips flagged samples when measuring; era
  vocabulary ("delve", "leverage") never flags anything — that would delete the user's
  formal register and bias against non-native writers. Use `--until` for a pre-2023
  corpus if the user suspects heavy assistant use since.
- **Dedupe is exact** (normalised whitespace and case): identical templated mail
  collapses to one sample; variants survive.
- **Very short messages are dropped** (`--min-words 3`): "ok" and "thanks!" carry no
  voice, but three-word chat replies do and stay.
- **Slack**: use the JSON export, not TXT. Free/Pro exports contain public channels only;
  DMs need Business+ (after Slack approves an application) or Enterprise. WhatsApp: export
  "without media"; day/month order is read from the file, else pass `--date-order`.
- Symlinked home directories are refused; the corpus must live in a real private folder.

## Files

- `scripts/build_corpus.py` — the deterministic builder (stdlib only, exit codes above).
- `scripts/test_build_corpus.py` — its self-test (`python3 scripts/test_build_corpus.py`).
- `references/export-guide.md` — verified export steps per platform (Gmail Takeout,
  Outlook, Apple Mail, Thunderbird, Slack, WhatsApp) and what not to feed the corpus.
