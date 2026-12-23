# FSE 2027 tool demonstration paper (draft)

Status: draft of 2026-12-23. **Not submitted and never compiled**, because no LaTeX is installed on the machine where it was
written. Deadline: 26 January 2027, 23:59:59 AoE. Rules with sources:
[fse2027-demo-requirements.md](../fse2027-demo-requirements.md).

| File | Content |
|---|---|
| `main.tex` | The paper, `acmart` with `sigconf`. `% src:` comments name the file behind each number |
| `walkthrough.tex` | The appendix the call asks for. Not counted, not published |
| `refs.bib` | References, each opened on 2026-12-23 |
| `main.md` | Reading copy, made by `make_md.py` (needs pandoc). Do not edit it |
| `screencast-notes.md` | How the existing video fits, and what to cut again |

## Build

With TeX Live or MacTeX, or by uploading the three source files to Overleaf:

```bash
cd docs/launch/fse2027-demo
latexmk -pdf main.tex
python3 make_md.py
```

Without `latexmk`: `pdflatex main`, `bibtex main`, `pdflatex main` twice.

## Length

An estimate, not a measurement: about 2500 words with two small tables and one figure, so roughly 3.5 to 4 pages. Text up to
the conclusion must end on page 4, and references must fit on one page. If it is too long, shorten the
cost paragraph, the phone half of Table 1 or the related work first.

## Not anonymous, on purpose

The track is single-blind and wants authors visible. If you reuse the text for a double-blind venue, remove the author block,
the repository link, the tool name and the video.

## For the owner before submission

1. Name, affiliation, city, country, e-mail and ORCID.
2. A true statement on AI use in the research (TODO in the evaluation setup).
3. Gate results once `docs/gate-test.md` exists. Then update the abstract and the gate section too.
4. A tagged release. Recipes are not in 2.6.0; the changelog lists them under "Unreleased". An archive with a DOI and a
   container image would help, since the call encourages both.
5. User-base figures with a date. On 2026-12-23 the repository had 16 stars
   ([top1-and-growth.md](../top1-and-growth.md)).
6. A public screencast link.
7. A real architecture figure in place of the text box.
8. The CCS concept, checked at <https://dl.acm.org/ccs>.
9. Every reference opened once more, and every sentence read and agreed with. The authors are responsible for all of it.
10. Money and travel: one author must register and present in Shenzhen, and a publication fee may apply.
