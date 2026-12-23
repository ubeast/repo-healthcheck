"""Render health-check results as a standalone HTML report."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from html import escape

from repo_healthcheck.health import RepoHealth

__all__ = ["render"]


def _primary_owner(results: list[RepoHealth]) -> str:
    """The most-represented owner -- see render_dashboard._primary_owner
    for why only non-primary-owner repos keep their owner/ prefix here.
    """
    counts = Counter(h.repo.owner for h in results)
    return counts.most_common(1)[0][0] if counts else ""

_STYLE = """
:root { color-scheme: light dark; }
body { font-family: -apple-system, system-ui, sans-serif; margin: 2rem; background: #fafafa; color: #1a1a1a; }
h1 { font-size: 1.3rem; }
.meta { color: #666; margin-bottom: 1.5rem; }
table { border-collapse: collapse; width: 100%; background: white; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
th, td { padding: 0.5rem 0.75rem; text-align: left; border-bottom: 1px solid #eee; font-size: 0.9rem; }
th { background: #f0f0f0; position: sticky; top: 0; }
tr.archived { opacity: 0.5; }
tr.unhealthy { background: #fff8f0; }
.ok { color: #1a7f37; font-weight: bold; }
.bad { color: #cf222e; font-weight: bold; }
.unknown { color: #8c959f; }
.info-yes { color: #57606a; font-weight: bold; }
.info-no { color: #8c959f; }
.issues { color: #9a6700; }
.healthy { color: #1a7f37; }
td.num { text-align: right; }
td.center { text-align: center; }
a { color: #0969da; text-decoration: none; }
a:hover { text-decoration: underline; }
@media (prefers-color-scheme: dark) {
  body { background: #0d1117; color: #e6edf3; }
  table { background: #161b22; box-shadow: none; }
  th { background: #21262d; }
  th, td { border-bottom-color: #30363d; }
  tr.unhealthy { background: #1c1712; }
  a { color: #4493f8; }
  .unknown { color: #6e7781; }
  .info-yes { color: #adbac7; }
  .info-no { color: #6e7781; }
}
"""


def _flag(ok: bool) -> str:
    return '<span class="ok">✓</span>' if ok else '<span class="bad">✗</span>'


def _flag_tri(ok: bool | None) -> str:
    if ok is None:
        return '<span class="unknown">?</span>'
    return _flag(ok)


def _informational_flag(ok: bool) -> str:
    # Same glyphs as _flag, but neutral color -- for signals that are shown
    # but never counted as an "issue" (e.g. src/ layout, see health.py).
    return '<span class="info-yes">✓</span>' if ok else '<span class="info-no">&mdash;</span>'


def render(results: list[RepoHealth]) -> str:
    """Return a complete, self-contained HTML document as a string."""
    unhealthy = sum(1 for h in results if not h.is_healthy)
    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    primary_owner = _primary_owner(results)

    rows = []
    for h in results:
        r = h.repo
        display_name = r.name if r.owner == primary_owner else r.full_name
        classes = []
        if r.archived:
            classes.append("archived")
        elif not h.is_healthy:
            classes.append("unhealthy")
        row_class = f' class="{" ".join(classes)}"' if classes else ""

        contributors = "?" if r.contributors is None else str(r.contributors)
        if h.is_healthy:
            issue_text = '<span class="healthy">ok</span>'
        else:
            issue_text = f'<span class="issues">{escape("; ".join(h.issues))}</span>'
        archived_note = " (archived)" if r.archived else ""
        platform_note = f" ({r.platform})" if r.platform != "github" else ""

        rows.append(
            f"<tr{row_class}>"
            f'<td><a href="{escape(r.url)}" title="{escape(r.full_name)}">{escape(display_name)}</a>'
            f"{platform_note}{archived_note}</td>"
            f'<td class="center">{_flag(r.has_readme)}</td>'
            f'<td class="center">{_flag(r.has_claude_md) if "Claude" in r.ai_tools or r.has_claude_md else "&mdash;"}</td>'
            f'<td class="center">{_flag_tri(r.branch_protected)}</td>'
            f'<td class="center">{_flag(bool(r.license))}</td>'
            f'<td class="num">{contributors}</td>'
            f'<td class="num">{r.forks}</td>'
            f'<td class="center">{_flag(bool(r.description))}</td>'
            f'<td class="center">{_flag(bool(r.topics))}</td>'
            f'<td class="center" title="informational only, not counted as an issue">{_informational_flag(r.has_src_layout)}</td>'
            f"<td>{escape(r.pushed)}</td>"
            f"<td>{issue_text}</td>"
            f"</tr>"
        )

    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>repo-healthcheck report</title>
<style>{_STYLE}</style>
</head>
<body>
<h1>repo-healthcheck -- repo health report</h1>
<p class="meta">{len(results)} repos, {unhealthy} with at least one issue. Generated {generated}.
{f'Repos owned by <b>{escape(primary_owner)}</b> are shown without the owner prefix.' if primary_owner else ''}</p>
<table>
<thead>
<tr>
<th>repo</th><th>readme</th><th>claude.md</th><th>protected</th><th>license</th><th>contributors</th><th>forks</th>
<th>description</th><th>topics</th><th title="informational only, not counted as an issue">src/</th><th>pushed</th><th>issues</th>
</tr>
</thead>
<tbody>
{"".join(rows)}
</tbody>
</table>
</body>
</html>
"""
