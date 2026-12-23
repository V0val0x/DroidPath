#!/usr/bin/env python3
"""Write main.md, a plain reading copy of main.tex and walkthrough.tex. Needs pandoc."""
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
tex = (HERE / "main.tex").read_text(encoding="utf-8")
title = re.search(r"\\title\{(.+?)\}", tex).group(1)
abstract = re.search(r"\\begin\{abstract\}(.+?)\\end\{abstract\}", tex, re.S).group(1)
body = tex.split("\\maketitle", 1)[1].split("\\bibliographystyle", 1)[0]
walkthrough = (HERE / "walkthrough.tex").read_text(encoding="utf-8")
macros = "\\newcommand{\\todo}[1]{\\textbf{[TODO: #1]}}\n\\newcommand{\\tool}{DroidPath}\n"
# Pandoc drops the layout box of the placeholder figure, so describe it in words.
body = re.sub(
    r"\\begin\{figure\}.*?\\caption\{(.+?)\}\n.*?\\end\{figure\}",
    lambda m: "\\textbf{Figure 1.} " + m.group(1),
    body,
    flags=re.S,
)
for label, number in (("fig:arch", "1"), ("tab:replay", "1"), ("tab:size", "2")):
    body = body.replace("\\ref{" + label + "}", number)
source = (
    macros + "\\section*{Abstract}\n" + abstract + body
    + "\\section*{Appendix (not counted, not published)}\n" + walkthrough
)
command = ["pandoc", "-f", "latex", "-t", "gfm", "--wrap=none", "--citeproc",
           "--bibliography", str(HERE / "refs.bib"), "-M", "link-citations=false"]
text = subprocess.run(command, input=source, text=True, capture_output=True, check=True).stdout
# Pandoc puts the references last and in div blocks. Move them before the appendix.
text = re.sub(r"</?(?:div|span)[^>]*>\n?", "", text)
main_part, appendix = text.split("# Appendix (not counted", 1)
appendix, _, references = appendix.partition("Appium contributors. 2026.")
text = (main_part + "# References\n\nAppium contributors. 2026." + references.rstrip()
        + "\n\n# Appendix (not counted" + appendix.rstrip() + "\n")
text = re.sub(r"\n{3,}", "\n\n", text).replace("$`\\times`$", "x")
head = (
    f"# {title}\n\n"
    "> Reading copy made from `main.tex` by `make_md.py`. Edit the `.tex` file, not this one. "
    "Draft, not submitted, LaTeX not compiled yet.\n\n"
    "Author: TODO name, TODO affiliation, TODO e-mail\n\n"
)
(HERE / "main.md").write_text(head + text, encoding="utf-8")
