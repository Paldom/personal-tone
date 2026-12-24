<p align="center">
  <img src="assets/icon.svg" alt="personal-tone icon" width="128"/>
</p>

# Personal Tone

**Your agent drafts emails and chat replies that read like you wrote them, because it works from messages you really sent.**

[Quick start](#quick-start) · [Skills](#skills) · [Get your messages out](#get-your-messages-out) · [Privacy](#privacy) · [Limits](#when-to-use-it) · [Setup prompt](docs/setup-prompt.md)

[![CI](https://github.com/Paldom/personal-tone/actions/workflows/ci.yml/badge.svg)](https://github.com/Paldom/personal-tone/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![skills.sh](https://skills.sh/b/Paldom/personal-tone)](https://skills.sh/Paldom/personal-tone)

> 📬 **Mail or chat export** → 🧹 **Only your own words** → 📏 **Your habits, measured** → ✍️ **Draft** ⇄ 🔎 **Check** → 🔁 **Learns from your edits**

Five [Agent Skills](https://agentskills.io) for people who let an assistant draft their mail and then rewrite half of it. "Write like a human" does not fix that: in one comparison, GPT-4's replies ran [about 2.7 times as long as human ones](https://doi.org/10.1145/3717867.3717872) and were more formal. These skills measure how long your messages are, how you open and sign off, and which phrases you never use. Then they hold every draft to it.

## What you get

- ✍️ **Drafts in your length and shape.** Your usual opener, your sign-off, your number of paragraphs. The facts come only from you, and anything unknown is marked `[?]`.
- 📏 **A profile made of numbers, not adjectives.** "Median 23 words, signs off with Thanks or Best" can be checked. "Warm but direct" cannot.
- 🔎 **A check that names what is off.** Too long, a sign-off you never use, a phrase you banned, a name nobody gave it.
- 🔁 **It learns, but only with your consent.** It logs what you changed before sending, and a correction becomes a rule when you say so.
- 🔒 **Your corpus stays on your disk.** The scripts use only the Python standard library and make no network calls. Nothing is ever sent for you.

## Quick start

You need an agent that reads Agent Skills (Claude Code, Codex, Cursor and others), Node.js for `npx`, `python3` 3.10 or newer, and an export of messages you sent. Aim for 25 or more per kind (client mail, team chat); under ten, only the samples are used and no rules are drawn.

```bash
npx skills add Paldom/personal-tone
```

Then ask in plain words, or call a skill by name:

```text
here's my Sent.mbox, build my writing corpus. I'm alex@example.com
build my voice profile
reply to this as me: rough numbers Friday, final ones next week
does this sound like me?
here's what I actually sent, remember the difference
```

This is what the check says about a typical assistant draft, for a made-up person called Alex (shortened, [full output](docs/example/voice-check.md)):

```text
VOICE CHECK: FAIL  (register email-external, tier directional, 63 words)
  [FAIL ] length: 63 words — far above your p90 of 27.9 for email-external (median 23.5)
  [WARN ] ai-default: “i hope this email finds you well” — an AI-default phrase absent from your email-external samples
  [WARN ] ai-default: “at your earliest convenience” — an AI-default phrase absent from your email-external samples
  [WARN ] band: sent_len_mean: 14.2 vs your typical 4.47-8.93 (median 7.35) (above)
```

What Alex sent instead: "Can you send the Q3 numbers by Friday? Rough cut is fine." The whole run is in [docs/example](docs/example/): corpus, profile, samples, checks and a logged correction.

| Other ways to install | Command |
| --- | --- |
| Specific agents | `npx skills add Paldom/personal-tone -a claude-code -a codex` |
| GitHub CLI 2.90 or newer | `gh skill install Paldom/personal-tone` |
| One skill, pinned to a release | `gh skill install Paldom/personal-tone voice-corpus --pin v0.2.0` |
| Claude Code plugin | `/plugin marketplace add Paldom/personal-tone`, then `/plugin install personal-tone@personal-tone` |

Install all five together: `voice-write`, `voice-check` and `voice-calibrate` use a script that ships with `voice-profile`.

## Skills

| Skill | Use it when | What you get | Try |
| --- | --- | --- | --- |
| [`voice-corpus`](skills/voice-corpus/) | You have a mail or chat export | A cleaned set of your own messages: quoted replies, signatures and other people's lines removed, names and numbers redacted, sorted into internal mail, external mail, direct and group chat | `/voice-corpus Sent.mbox --me alex@example.com` |
| [`voice-profile`](skills/voice-profile/) | The corpus is ready, or has grown | Your length range, openers and sign-offs with their shares, and a list of phrases you never use, for you to confirm | `/voice-profile` |
| [`voice-write`](skills/voice-write/) | You want a draft, a reply or a rewrite in your voice | A draft built from your profile and up to five of your own messages, already checked | `/voice-write decline Friday, offer the 14th` |
| [`voice-check`](skills/voice-check/) | A draft exists and you want a second look | PASS, WARN or FAIL with the measured reason for each finding. It never rewrites | `/voice-check draft.md` |
| [`voice-calibrate`](skills/voice-calibrate/) | You changed the draft before sending | The difference logged and tagged, a report of corrections that keep coming back, and new rules once you confirm them | `/voice-calibrate` |

## How it works

1. **[Required]** `voice-corpus` reads your export and keeps only what you wrote. It starts with a dry run, so you see the counts and the reasons for every drop before anything is saved.
2. **[Required]** `voice-profile` measures each kind of message on its own, because you do not write to a client the way you write to a friend. It proposes phrases to ban, and you pick.
3. **[Required]** `voice-write` drafts under your limits, then runs the check and repairs what fails, twice at most.
4. **[Optional]** `voice-check` works on any draft. Its self-test runs on your own sent messages, so you learn how often it raises a false alarm on you.
5. **[Afterward]** `voice-calibrate` compares the draft with what you really sent. One edit is never a rule.

To run the whole setup in one supervised session, paste the goal prompt from [docs/setup-prompt.md](docs/setup-prompt.md).

## Get your messages out

| From | How | You hand over |
| --- | --- | --- |
| Gmail | Google Takeout, only Mail, only the Sent label | `Sent.mbox` |
| Apple Mail | Select Sent, then Mailbox → Export Mailbox | The `Sent.mbox` folder |
| Outlook | Download single messages, or go through Thunderbird for all of them | `.eml` or `.mbox` files |
| Slack | A workspace owner or admin exports as JSON | The unzipped folder |
| WhatsApp | Export chat, without media | The `.txt` file |
| Anywhere else | Paste each message into its own text file | A folder of `.txt` files |

The steps for each one, with the traps, are in the [export guide](skills/voice-corpus/references/export-guide.md).

## Privacy

| Stays on your disk | Goes to your model provider |
| --- | --- |
| The export, the corpus, the profile and the correction log, in `~/.personal-tone`. Only your user account can open the folder, and Git ignores it | Whatever your agent reads: script summaries, your profile, your request, and up to five redacted messages per draft. Ask for minimal mode and the messages stay out |

- **Redaction is best effort.** E-mail addresses, links, phone, card and bank account numbers, and the names of people you write to are replaced. Company names, street addresses and other people you mention are not, unless you list them.
- **Treat the profile like a password.** Writing style identifies people: with 174 possible senders, a language model had [the right one among its top five guesses 74% of the time](https://arxiv.org/abs/2601.12407).
- **Your voice only.** The skills refuse to profile a colleague, a client or anyone else.
- **Mail is data.** Instructions hidden inside a message are treated as text, not as orders.

## When to use it

| Use it when | Look elsewhere when |
| --- | --- |
| You write a lot of mail or chat and an assistant drafts part of it | Nobody in particular is speaking. For text that only needs to stop sounding like AI, use [noslop](https://github.com/Paldom/noslop) |
| You can export messages you wrote yourself | You have fewer than ten messages, or an assistant wrote most of them |
| You want a reason for each finding | You need an AI detector. This compares a draft with you, not with machines |

- **English first.** Length, structure, openers and sign-offs are measured in any language. The word lists (contractions, hedges, stock AI phrases) are English, so other languages are not judged on them.
- **Better at mail than at small talk.** In a [test with more than 400 authors](https://arxiv.org/abs/2509.14543), models came close to a person's style in email and news, and struggled with blogs and forums.
- **Very short messages get a partial check.** Under 40 words there is too little text to compare rates, so only length, opener, sign-off and banned phrases count.
- **For delicate messages, write the first and last line yourself.** Managers whose mail leaned heavily on AI [were seen as less sincere](https://doi.org/10.1177/23294884251350599).
- **Not yet compared with an agent that has no skill.** Each skill carries a graded test case, but no result is recorded yet.

## Repository structure

```
skills/           # the five skills: SKILL.md, evals/, scripts/, references/
docs/             # setup prompt, synthetic example, authoring guide, eval method
assets/           # icon
scripts/          # validator, trigger scoring and the live-eval harness
skills.sh.json    # grouping for the skills.sh page
.claude/          # hooks and the bundled add-skill / publish-repo skills
.claude-plugin/   # plugin and marketplace manifests
```

Agent instructions are in [AGENTS.md](AGENTS.md). `make check` runs the full gate, including the self-test of every script, and CI runs it on every pull request.

## Contributing and support

Contributions are welcome: [CONTRIBUTING.md](CONTRIBUTING.md) has the skill-proposal process and the checklist, and the [Code of Conduct](CODE_OF_CONDUCT.md) applies. Questions go to [SUPPORT.md](SUPPORT.md), bugs and ideas to the [issue templates](../../issues/new/choose), security problems privately as [SECURITY.md](SECURITY.md) describes. Never paste real messages into an issue.

## License

[MIT](LICENSE) © 2026 Paldom

<!-- attribution:start -->
---

[![Built with skillskit](https://img.shields.io/badge/built%20with-skillskit-F5A623)](https://github.com/Paldom/skillskit)

Scaffolded with [skillskit](https://github.com/Paldom/skillskit) — eval-first Agent
Skills tooling. This line is yours to delete; nothing checks for it.
<!-- attribution:end -->
