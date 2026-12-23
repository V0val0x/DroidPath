# FSE 2027 Tool Demonstrations: verified requirements

Checked 2026-12-23 on the official pages. The call is published. Its dates match those in
[research-replay-and-contests.md](research-replay-and-contests.md). Read the pages again before submitting.

Sources:

- **[Call]** [Tool Demonstrations track](https://conf.researchr.org/track/fse-2027/fse-2027-demonstrations)
- **[How]** [How to Submit](https://conf.researchr.org/track/fse-2027/fse-2027-how-to-submit), which the call makes binding
- **[Research]** [Research Papers track](https://conf.researchr.org/track/fse-2027/fse-2027-papers). It holds the only text of the
  submission policies I found. The demo call tells authors to read the "FSE Submission Policies" but does not link them,
  so applying these rules to the demo track is likely, not confirmed.

## Dates

All deadlines are 23:59:59 AoE (UTC-12). [Call]

| Step | Date |
|---|---|
| **Submission** | **Tuesday 26 January 2027**, which is 27 January 11:59:59 UTC or 12:59:59 CET |
| Notification | 17 March 2027 |
| Camera-ready | 2 April 2027 |
| Conference | 12 to 16 July 2027, Shenzhen, China |

Submission site: <https://fse2027-demo.hotcrp.com> (not opened, no account created).

## Rules

| Topic | Rule | Source |
|---|---|---|
| Length | Four pages for all text, figures and tables, plus one page for references only | [Call] |
| Appendix | A walkthrough of the demonstration, as an appendix. Not counted and not published | [Call] |
| Format | PDF, English, two columns, ACM template (`sample-sigconf.tex`). Companion proceedings, with a fixed `\acmBooktitle` | [How] |
| Document class | `\documentclass[sigconf,screen]{acmart}` for tracks without anonymous submission. The page does not list the demo track by name; this follows from its single-blind review | [How], [Call] |
| Review | **Single-blind.** Author identities "should be visible to reviewers" | [Call] |
| Content of the paper | The tool, its intent and relevance for researchers and practitioners; availability, maturity and user base; links to a website and source code if they exist | [Call] |
| Novelty | Unpublished, not under consideration elsewhere, and not previously published as a main contribution in any venue. Differences from earlier publications must be described | [Call] |
| Tool availability | Public and open source strongly encouraged; otherwise the paper must say why. A VM image or Docker container is encouraged | [Call] |
| Screencast | Required. The link is submitted with the paper. Accepted screencasts are linked from the track site | [Call] |
| Criteria | Technical soundness, originality, relevance for the audience, presentation quality, usability | [Call] |
| Attendance | At least one author must register **and present**. A one-day registration does not count | [Call] |
| Who may submit | "Researchers and practitioners". No rule for or against students or single authors | [Call] |
| ORCID | Needed from all authors for publishing | [Research] |

## Use of AI tools

FSE 2027 follows the ACM Policy on Authorship. [Research]

- **Writing help:** ACM no longer requires disclosure, as quoted on the FSE page. The authors answer for every sentence.
- **Research:** use of AI for experiment design, code, data collection or analysis that supports the conclusions
  **must be described in detail in the methods section**. The draft has a TODO for this. It names the model that
  produced the emulator traces. The owner has to add any other use, such as help with benchmark code.
- **References:** submissions are checked. A confirmed made-up reference means rejection without review.
- Hidden instructions to reviewers or their tools are forbidden.
- AI tools cannot be authors, according to a search summary of the ACM FAQ. I could not open the ACM pages
  (HTTP 403), so **unverified** at the source.

## Fees

- **Publication fee (APC):** if no author's institution takes part in ACM Open, the 2027 rate is **USD 500** for ACM or
  SIG members and **USD 750** for others, unless a waiver applies. [Research]
- **Unverified:** whether ACM counts a tool demonstration as an article type that pays the APC, and whether the owner's
  institution takes part. Check the [participant list](https://libraries.acm.org/acmopen/open-participants) and ask the chairs.
- **Registration and student rates:** not found on the FSE 2027 pages. Travel to China and a possible visa come on top.

## What single-blind means for us

- Names, the GitHub account and the public repository can and should appear. The draft is not anonymized.
- The public repository, PyPI and npm packages are no obstacle in themselves. The novelty rule is about earlier
  publication, and the research page limits the double-submission ban to refereed venues.
- **Do not send the same paper to ICST 2027** (ASTA workshop 4 February, tool showcase 12 February) while FSE reviews it
  until 17 March.

## Not found or not verified

- Length, format, narration and hosting of the screencast. The FSE 2026 call uses the same wording and sets no length either.
- Where the screencast link goes. The draft has it in the abstract and in the availability section.
- A limit on the length of the appendix.
- Whether remote presentation is possible.
- Whether authors can be changed after submission. The research page forbids it without the chairs' approval.
- The acceptance rate.

The co-chairs listed in the call are Lei Xue and Matias Martinez. Nobody was contacted.
