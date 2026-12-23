# Changelog

All notable changes to this repository's skills are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning: [SemVer](https://semver.org) on the plugin manifest
(breaking skill-interface change → major, new skill → minor, fix → patch).

## [Unreleased]

## [0.2.0] - 2026-12-23

### Security
- `voice-corpus`: other people's text no longer ends up in your corpus in the cases below.
  **If you built a corpus with 0.1.0 from any of these, rebuild it.**
  - WhatsApp exports from phones with a Hungarian, Swedish, Dutch, Turkish, Finnish, Korean,
    Italian or Arabic date format were not recognised, and the whole chat was stored as one
    message of yours. All regional date formats are read now, and a chat log in an unknown
    format is skipped.
  - Replies quoted by Outlook, Gmail, Apple Mail or Thunderbird in a language other than English,
    and quotes in HTML-only mail, were kept as your text.
  - Mail from a namesake was accepted when `--me` held your name as well as your address. It is
    now skipped, and the address is reported so you can add your own aliases. Two matching people
    in one WhatsApp chat stop the run.
  - Text attachments shown inline were read as the message. In a Gmail "All mail" export, unsent
    drafts and spam that forged your address were read as sent mail.
- `voice-corpus` and `voice-calibrate`: redaction now covers phone numbers written with a slash
  (`06-30/123-4567`), whole bank account (IBAN) and card numbers, names with accents ("Kedves
  Éva"), both names in "Hi Anna and Bence", the surname in "Dear Mr. Smith", names of chat
  partners, and names with a case ending ("Péternek").
- `voice-write`: a sample that contains a code block can no longer close the data block it is
  shown in.

### Fixed
- `voice-write` did not run at all on Python 3.14, and `--help` failed on every version.
- `voice-check`: a banned phrase was missed when it was typed with a curly apostrophe, broken
  over two lines, or was a symbol such as an em dash between two words. Invented names with
  accents (Zoltán) are now reported too. A malformed profile exits 2, no longer 1, which means FAIL.
- `voice-corpus`: greetings such as "Hi all" or "hey can you" no longer turn every "all" or "can"
  in the message into `[name]`, and "The Sales Team" as a recipient no longer redacts "the".
- `voice-corpus`: paragraphs that a mail client wrapped at 78 columns are joined again, so a
  wrapped line no longer counts as a sentence. HTML-only mail keeps its real line breaks.
- `voice-corpus`: German, Dutch, French, Spanish and short Hungarian messages were labelled
  English. "as an aid" was flagged as assistant text. Numeric dates such as `2026.03.12.` were
  redacted as phone numbers. "From now on" at the start of a line cut the rest of the message.
- `voice-corpus`: reads the folder Apple Mail exports and Slack Enterprise exports, and no longer
  hangs on a very long pasted blob.
- `voice-profile`: a register map given with `--registers` is remembered, so confirming bans later
  does not undo it. Notes on exemplars survive a rebuild. Sentences, names and sign-offs that
  start with an accented letter are recognised, and common German, French, Spanish and Dutch
  sign-offs are known.
- `voice-profile` and `voice-write`: 28 samples gave four exemplars instead of five.
- `voice-calibrate`: pairs logged with `--metrics-only` were counted as one.
- References: four paper summaries corrected after re-reading the papers, among them a
  figure its authors dropped when they rewrote the paper (arXiv:2608.20344) and a time saving measured
  against the wrong baseline (arXiv:2602.17340).

### Changed
- README rewritten: who it is for, what to type, how to get your messages out, what leaves your
  computer, and the limits.
- `make check` and CI run the self-test of every bundled script, in CI on Python 3.10 and 3.14.
- The repository ignores mail exports and profile folders, so a test run cannot be committed.
- `voice-profile`: its description says "from their sent mail", which the trigger scoring needs.
  Compared live with the old one: no worse, and not claimed as an improvement.
- An icon, one graded quality case per skill, and the skillskit 0.4 tooling: live evals against a
  real agent and stricter checks.

### Added
- One graded quality case per skill, so each can be measured with and without it.
- `docs/example/home/profile.md`, which the example described but did not contain.

## [0.1.0] - 2026-09-05

### Added
- `docs/example/`: a complete synthetic run (corpus, profile, exemplar block, check output,
  calibration entry) with the generator script.
- `voice-corpus`: builds a cleaned, redacted, register-tagged corpus of the user's own sent
  messages from mbox/eml, Slack and WhatsApp exports or pasted samples (`build_corpus.py`,
  stdlib only, self-tested).
- `voice-profile`: measures the corpus into `metrics.json` and the canonical `profile.json`
  (per-message p10/p50/p90 bands, opener/sign-off classes, signature moves, never-candidates,
  user-confirmed bans and keeps, exemplar ids) via `stylometry.py`.
- `voice-write`: drafts in the user's voice from one register slice plus length-stratified
  own samples (`pick_exemplars.py`), under skeleton and length locks, gated by voice-check.
- `voice-check`: detect-only checker (`voice_check.py`) with FAIL/WARN/INCONCLUSIVE verdicts,
  leakage checks against the brief and the samples, and a `--selftest` false-alarm report.
- `voice-calibrate`: draft-vs-sent logging, recurrence report and confirmed promotion of bans
  and keeps with profile snapshots (`delta.py`).
- `docs/setup-prompt.md`: paste-ready `/goal` orchestrating the pipeline on a fresh export.
- Repository scaffolded from the skills template.
