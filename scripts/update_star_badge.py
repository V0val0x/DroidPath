#!/usr/bin/env python3
"""Regenerate assets/badges/stars.svg from the GitHub API (no shields.io, no Camo timeouts)."""
import html, json, os, subprocess, urllib.request
from pathlib import Path

REPO = "V0val0x/DroidPath"
OUT = Path(__file__).resolve().parent.parent / "assets" / "badges" / "stars.svg"

def width(s):
    narrow, wide = set("ijlI1.,:;!| '"), set("mwMW@%")
    return int(sum(3.8 if c in narrow else 8.6 if c in wide else 7.2 if c.isupper() else 6.4 if c.isdigit() else 6.1 for c in s))

def badge(left, right):
    lw, rw = width(left) + 16, width(right) + 16
    t = lw + rw
    l, r = html.escape(left), html.escape(right)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{t}" height="20" role="img" aria-label="{l}: {r}">
  <title>{l}: {r}</title>
  <clipPath id="r"><rect width="{t}" height="20" rx="3" fill="#fff"/></clipPath>
  <g clip-path="url(#r)"><rect width="{lw}" height="20" fill="#1F242D"/><rect x="{lw}" width="{rw}" height="20" fill="#0969DA"/></g>
  <g text-anchor="middle" font-family="-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif" font-size="11" font-weight="600">
    <text x="{lw/2:.1f}" y="14" fill="#E6EDF3">{l}</text><text x="{lw + rw/2:.1f}" y="14" fill="#FFFFFF">{r}</text>
  </g>
</svg>
'''

def stars():
    headers = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    try:
        with urllib.request.urlopen(urllib.request.Request(f"https://api.github.com/repos/{REPO}", headers=headers), timeout=20) as resp:
            return json.load(resp)["stargazers_count"]
    except Exception:  # local fallback when Python lacks CA certs: use the gh CLI
        out = subprocess.run(["gh", "api", f"repos/{REPO}", "--jq", ".stargazers_count"], capture_output=True, text=True, check=True)
        return int(out.stdout.strip())

OUT.parent.mkdir(parents=True, exist_ok=True)
n = stars()
OUT.write_text(badge("\u2605 stars", str(n)), encoding="utf-8")
print("stars", n)
