"""Render health-check results as a self-contained, interactive HTML dashboard.

Unlike ``render_html.py`` (a plain static table), this is meant to be *used*:
one card per repo saying in words what is wrong, filter buttons, and a sort
menu. All state lives in inline JavaScript against ``data-*`` attributes -- no
build step, no framework, no outside requests; open the file in a browser.

Nothing is signalled by colour alone: every state also has words.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from html import escape

from repo_healthcheck.health import RepoHealth, finished

__all__ = ["render"]


def _primary_owner(results: list[RepoHealth]) -> str:
    """The most-represented owner; its repos show as ``name``, others as ``owner/name``."""
    counts = Counter(h.repo.owner for h in results)
    return counts.most_common(1)[0][0] if counts else ""


# The filter buttons: ``(key, label, test)``. A test returns True (fine),
# False (a problem) or None (not applicable, or could not be checked).
_CheckFn = Callable[[RepoHealth], "bool | None"]
CHECKS: list[tuple[str, str, _CheckFn]] = [
    ("files", "Empty", lambda h: None if h.repo.branches is None else h.repo.branches > 0),
    ("branches", "Extra branches",
     lambda h: None if h.repo.branches is None else not h.repo.stray_branches),
    ("pulls", "Open pull requests",
     lambda h: None if h.repo.open_prs is None else h.repo.open_prs == 0),
    ("issues", "Open issues", lambda h: not h.repo.issue_titles),
    ("jobs", "Jobs broken",
     lambda h: None if h.repo.jobs in ("", "none") else h.repo.jobs == "passing"),
    ("readme", "No README", lambda h: bool(h.repo.has_readme)),
    ("claude_md", "No CLAUDE.md",
     lambda h: bool(h.repo.has_claude_md) if "Claude" in h.repo.ai_tools else None),
    ("agents_md", "No AGENTS.md",
     lambda h: bool(h.repo.has_agents_md) if set(h.repo.ai_tools) - {"Claude"} else None),
    ("license", "No license", lambda h: bool(h.repo.license)),
    ("description", "No description", lambda h: bool(h.repo.description)),
    ("topics", "No topics", lambda h: bool(h.repo.topics)),
    ("gitignore", "No .gitignore", lambda h: bool(h.repo.has_gitignore)),
    ("tests", "No tests", lambda h: bool(h.repo.has_tests_dir)),
    ("ci", "No CI config", lambda h: bool(h.repo.has_ci_config)),
    ("fresh", "Stale", lambda h: not any(i.startswith("stale") for i in h.issues)),
    ("protected", "Not protected", lambda h: h.repo.branch_protected),
    ("pyproject", "No pyproject.toml",
     lambda h: bool(h.repo.has_pyproject) if h.repo.language == "Python" else None),
]


def _license_label(lic: str) -> str:
    if not lic:
        return "missing"
    if lic == "NOASSERTION":
        return "unrecognized"
    return lic


def _sev_class(n: int) -> str:
    if n == 0:
        return "sev-good"
    if n <= 2:
        return "sev-warn"
    return "sev-bad"


# Stars for a card: (most things left to fix, stars earned). More than the last
# limit earns none.
STAR_LEVELS = ((0, 3), (2, 2), (5, 1))


def _stars(n: int) -> str:
    earned = next((stars for limit, stars in STAR_LEVELS if n <= limit), 0)
    return (f'<span class="stars" role="img" aria-label="{earned} of 3 stars">'
            f'{"&#9733;" * earned}{"&#9734;" * (3 - earned)}</span>')


def _protected_badge(value: bool | None) -> str:
    cls, text = {True: ("good", "protected"), False: ("bad", "not protected"), None: ("na", "unknown")}[value]
    return f'<span class="badge-pill {cls}">{text}</span>'


def _jobs_text(h: RepoHealth) -> str:
    repo = h.repo
    if not repo.jobs:
        return "not checked"
    words = {"none": "none set up", "passing": "passing", "failing": "failing", "off": "switched off"}
    text = words[repo.jobs]
    return f"{text}: {', '.join(repo.job_problems)}" if repo.job_problems else text


# Things listed on a card before the rest fold under "show more".
SHOWN_PROBLEMS = 5


def _problem_list(issues: list[str]) -> str:
    def items(part: list[str]) -> str:
        return "<ul>" + "".join(f"<li>{escape(issue)}</li>" for issue in part) + "</ul>"

    extra = issues[SHOWN_PROBLEMS:]
    more = f"<details><summary>Show {len(extra)} more</summary>{items(extra)}</details>" if extra else ""
    return items(issues[:SHOWN_PROBLEMS]) + more


def _card(h: RepoHealth, primary_owner: str) -> str:
    repo = h.repo
    values = {key: fn(h) for key, _label, fn in CHECKS}
    done = finished(repo)
    if done:  # no filter should list a finished project as lacking something
        values = {k: None if v is False else v for k, v in values.items()}
    n = h.issue_count
    name = repo.name if repo.owner == primary_owner else repo.full_name
    notes = [note for note, on in (
        ("fork", repo.is_fork), ("archived", repo.archived), (repo.platform, repo.platform != "github"),
    ) if on]
    desc = escape(repo.description) if repo.description else '<span class="muted">no description</span>'
    problems = (
        _problem_list(h.issues)
        if h.issues
        else '<p class="win">&#127881; Congratulations! Nothing left to fix.</p>'
    )
    unknown = "not checked"
    pulls = unknown if repo.open_prs is None else str(repo.open_prs)
    # GitHub's "open issues" number includes pull requests.
    issues_open = str(max(repo.open_issues - (repo.open_prs or 0), 0))
    site = "no"
    if repo.has_site:
        site = f'<a href="{escape(repo.site_url)}">yes, open it</a>' if repo.site_url else "yes"
    elif repo.platform != "github":
        site = unknown
    facts = [
        ("Branches", unknown if repo.branches is None else str(repo.branches)),
        ("Jobs", escape(_jobs_text(h))),
        ("Pull requests", pulls),
        ("Open issues", issues_open),
        ("Website", site),
        ("License", escape(_license_label(repo.license))),
        ("Protected", "locked" if repo.locked else _protected_badge(repo.branch_protected)),
        ("Last change", escape(repo.pushed or "never")),
        ("AI help", escape(", ".join(repo.ai_tools) or "none seen")),
    ]
    facts_html = "".join(f"<dt>{label}</dt><dd>{value}</dd>" for label, value in facts)
    link_label = "Open on GitHub" if repo.platform == "github" else f"Open on {repo.platform}"
    data = {
        "name": repo.full_name.lower(),
        "gaps": " ".join(k for k, v in values.items() if v is False),
        "excluded": " ".join(k for k, v in values.items() if v is None),
        "fork": "true" if repo.is_fork else "false",
        "visibility": repo.visibility,
        "finished": "true" if done else "false",
        "sort-gaps": str(n),
        # What the search box looks in: not the fact labels, so "license" finds
        # repos missing one rather than every card.
        "search": " ".join([repo.full_name, repo.description, repo.language, repo.visibility,
                            *repo.topics, *h.issues]).lower(),
        "sort-pushed": repo.pushed,
        "sort-branches": str(-1 if repo.branches is None else repo.branches),
        "sort-forks": str(repo.forks),
    }
    picture = (f'<img class="shot" src="{escape(repo.image)}" alt="" loading="lazy">'
               if repo.image else "")
    attrs = " ".join(f'data-{key}="{escape(value)}"' for key, value in data.items())
    visibility = escape(repo.visibility.capitalize())
    count = f"<b>{n}</b> to fix" if n else "&#10003; All clear"
    if done:  # already known to be finished, so there is nothing to mark
        why = "locked on GitHub" if repo.locked else "its notes say nothing is left"
        done_note = f'<p class="locked-note">&#127881; Finished: {why}.</p>'
        finish_button = ""
    else:
        done_note = '<p class="done-note">&#127881; Finished. Congratulations!</p>'
        finish_button = '<button class="finish" type="button" aria-pressed="false">Mark as finished</button>'
    return f"""
<article class="card {_sev_class(n)}" {attrs}>
  {picture}
  <header>
    <h3><a href="{escape(repo.url)}" title="{escape(repo.full_name)}">{escape(name)}</a></h3>
    <p class="tags"><span class="tag vis-{escape(repo.visibility)}">{visibility}</span>
      <span class="tag count">{count}</span> {_stars(n)}{"".join(f' <span class="tag">{escape(x)}</span>' for x in notes)}</p>
  </header>
  <p class="desc">{desc}</p>
  {done_note}
  {problems}
  <dl>{facts_html}</dl>
  {finish_button}
  <a class="button" href="{escape(repo.url)}">{escape(link_label)}</a>
</article>"""


def render(results: list[RepoHealth]) -> str:
    """Return a complete, self-contained HTML document as a string."""
    total = len(results)
    needing = sum(1 for h in results if not h.is_healthy)
    public = sum(1 for h in results if h.repo.visibility == "public")
    forks = sum(1 for h in results if h.repo.is_fork)
    owners = ", ".join(sorted({h.repo.owner for h in results})) or "none"
    primary_owner = _primary_owner(results)
    generated = datetime.now().strftime("%Y-%m-%d %H:%M")

    chips = []
    for key, label, fn in CHECKS:
        values = [fn(h) for h in results]
        missing, has = values.count(False), values.count(True)
        chips.append(
            f'<button class="chip" data-filter="{key}" data-missing="{missing}" data-has="{has}">'
            f'{label} <span class="chip-n">{missing}</span></button>'
        )
    toggles = [
        ("finished", "true", "&#127881; Finished", sum(1 for h in results if finished(h.repo))),
        ("finished", "false", "Not finished", sum(1 for h in results if not finished(h.repo))),
        ("visibility", "public", "Public", public),
        ("visibility", "private", "Private", total - public),
        ("fork", "true", "Forks only", forks),
        ("fork", "false", "Originals only", total - forks),
    ]
    toggle_html = "".join(
        f'<button class="chip toggle" data-toggle="{attr}" data-value="{value}">{label} '
        f'<span class="chip-n">{count}</span></button>'
        for attr, value, label, count in toggles
    )
    cards = "".join(_card(h, primary_owner) for h in results)
    clear = total - needing
    left = sum(h.issue_count for h in results)
    per_count = Counter(h.issue_count for h in results)
    number_html = "".join(
        f'<button class="chip toggle" data-fix="{n}">{n if n else "&#9733; All clear"} '
        f'<span class="chip-n">({per_count[n]})</span></button>'
        for n in sorted(per_count)
    )
    if total and not needing:
        score = ('<p class="trophy" id="score">&#127942; Congratulations! Every repo is all clear.</p>'
                 f'<progress value="{total}" max="{total}" aria-label="Repos all clear"></progress>')
    else:
        score = (f'<p class="score" id="score">&#9733; <b>{clear}</b> of {total} repos all clear &middot; '
                 f'<b>{left}</b> things left to fix</p>'
                 f'<progress value="{clear}" max="{total or 1}" aria-label="Repos all clear"></progress>')

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<base target="_blank">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>repo-healthcheck dashboard</title>
<style>{_STYLE}</style>
</head>
<body>
<div class="wrap">
  <h1>Repo health</h1>
  <p class="meta"><b>{total}</b> repos, <b>{needing}</b> with something to fix &middot;
    {escape(owners)} &middot; checked {generated}</p>
  {score}
  <div class="controls top">
    <label class="search-box">&#128269; Search
      <input id="search" type="search" placeholder="Type a keyword, e.g. license or -private">
    </label>
    <label>Sort <select id="sort">
      <option value="gaps" data-sort-key="gaps">Most problems first</option>
      <option value="fewest" data-sort-key="gaps">Fewest problems first</option>
      <option value="name" data-sort-key="name">Name</option>
      <option value="pushed" data-sort-key="pushed">Last change</option>
      <option value="branches" data-sort-key="branches">Most branches</option>
    </select></label>
    <button id="clear-filter" hidden>✕ Clear all filters (Esc)</button>
    <span id="result-count"></span>
  </div>
  <p class="hint">Every button: click once to show only those repos, again to
    hide them, a third time to clear.</p>
  <div class="controls">{toggle_html}</div>
  <div class="controls">{"".join(chips)}</div>
  <div class="controls"><span class="muted">Number to fix:</span><span class="controls" id="numbers">{number_html}</span></div>
  <p id="cheer" class="trophy" hidden>&#127881; Nice work! Everything shown here is all clear.</p>
  <p id="none" class="muted" hidden>No repo matches.</p>
  <main id="cards">{cards}</main>
  <footer>Made on this computer by repo-healthcheck. It only reads; it changes no repo.</footer>
</div>
<script>{_script()}</script>
</body>
</html>
"""


# The "Lagoon" colours: dark teal with gold and coral; no pure white or black.
_STYLE = """
:root { --bg:#0b2a2f; --panel:#12393f; --line:#1f5158; --text:#ece4d0; --muted:#a9c4c0;
  --gold:#e2b860; --coral:#ec7b57; }
* { box-sizing: border-box; }
body { margin:0; padding:2rem 1.25rem 3rem; background:var(--bg); color:var(--text);
  font-family:system-ui, sans-serif; }
.wrap { max-width:1320px; margin:0 auto; }
h1 { margin:0; color:var(--gold); }
a { color:var(--gold); }
.meta, .hint, footer, .muted { color:var(--muted); }
.hint { font-size:.85rem; }
.controls { display:flex; flex-wrap:wrap; gap:.5rem; align-items:center; margin:.6rem 0; }
button, input, select { font:inherit; font-size:.85rem; color:var(--text); background:var(--panel);
  border:1px solid var(--line); border-radius:999px; padding:.35rem .8rem; }
button { cursor:pointer; }
/* The search box sits above the filters and is outlined in gold: among the pill
   buttons a plain input was hard to spot. */
.search-box { display:flex; flex:1 1 20rem; max-width:36rem; align-items:center; gap:.5rem;
  color:var(--gold); font-weight:700; }
#search { flex:1; min-width:0; font-size:1rem; padding:.6rem 1rem; border:2px solid var(--gold);
  background:var(--bg); }
#search::placeholder { color:var(--muted); opacity:1; }
:focus-visible { outline:2px solid var(--gold); outline-offset:2px; }
.chip.on { background:var(--text); color:var(--bg); font-weight:700; }
.chip.state-missing { border:2px dashed var(--coral); color:var(--coral); font-weight:700; }
.chip.state-missing::before { content:"Only: "; }
.chip.state-has { border:2px solid var(--gold); color:var(--gold); font-weight:700; }
.chip.state-has::before { content:"✕ Not: "; }
#cards { display:grid; grid-template-columns:repeat(auto-fill, minmax(300px, 1fr)); gap:1rem; }
.card { display:flex; flex-direction:column; gap:.7rem; background:var(--panel); padding:1.1rem;
  border:1px solid var(--line); border-left:6px solid var(--line); border-radius:14px;
  overflow-wrap:anywhere; }
.card.sev-bad { border-left-color:var(--coral); }
.card.sev-warn { border-left-color:var(--gold); }
.card[hidden] { display:none; }
h3 { margin:0 0 .4rem; font-size:1.15rem; }
h3 a { text-decoration:none; }
.tags { display:flex; flex-wrap:wrap; gap:.35rem; margin:0; }
.tag { border:1px solid var(--muted); border-radius:999px; padding:.1rem .6rem; font-size:.78rem; }
.vis-public { background:var(--text); color:var(--bg); border-color:var(--text); font-weight:700; }
.desc { margin:0; }
.shot { width:100%; aspect-ratio:2/1; object-fit:contain; background:var(--bg); border-radius:8px; }
ul { margin:0; padding-left:1.1rem; font-size:.9rem; }
summary { cursor:pointer; color:var(--gold); font-size:.85rem; }
.win { margin:0; font-weight:700; border:2px solid var(--gold); border-radius:10px; padding:.7rem; }
.card.sev-good { border:2px solid var(--gold); border-left-width:6px; }
.stars { color:var(--gold); font-size:1.1rem; letter-spacing:.1em; }
.count b { font-size:1.05rem; }
.score { margin:.8rem 0 .3rem; font-size:1.05rem; }
progress { width:100%; height:.7rem; accent-color:var(--gold); }
.trophy { border:2px solid var(--gold); border-radius:12px; padding:1rem; color:var(--gold);
  font-size:1.2rem; font-weight:700; text-align:center; }
.trophy[hidden] { display:none; }
.locked-note ~ .win, .card.finished ul, .card.finished details, .card:not(.finished) .done-note { display:none; }
.done-note, .locked-note { margin:0; font-weight:700; border:2px solid var(--gold); border-radius:10px; padding:.7rem; }
.finish { align-self:flex-start; }
#clear-filter { background:var(--gold); color:var(--bg); border-color:var(--gold); font-weight:700; }
#clear-filter[hidden] { display:none; }
.controls.top { position:sticky; top:0; z-index:2; background:var(--bg); padding:.5rem 0; }
dl { display:grid; grid-template-columns:auto 1fr; gap:.25rem .9rem; margin:auto 0 0;
  border-top:1px solid var(--line); padding-top:.7rem; font-size:.85rem; }
dt { color:var(--muted); }
dd { margin:0; }
.badge-pill.bad { color:var(--coral); font-weight:700; }
.badge-pill.na { color:var(--muted); }
.button { align-self:flex-start; border:1px solid var(--line); border-radius:8px; padding:.4rem .8rem;
  text-decoration:none; font-size:.85rem; }
footer { margin-top:2rem; font-size:.8rem; text-align:center; }
"""

def _script() -> str:
    """The page's JavaScript, with the Python settings written into it."""
    limits = [list(level) for level in STAR_LEVELS]
    return _SCRIPT % json.dumps(limits)


_SCRIPT = """
(function() {
  var cards = Array.prototype.slice.call(document.querySelectorAll('.card'));
  var search = document.getElementById('search');
  var chips = Array.prototype.slice.call(document.querySelectorAll('[data-filter]'));
  var toggles = Array.prototype.slice.call(document.querySelectorAll('[data-toggle]'));
  var sort = document.getElementById('sort');
  var numbers = Array.prototype.slice.call(document.querySelectorAll('[data-fix]'));
  var wanted = {};   // number to fix -> 1 (only; several add up) | 2 (hide)
  var box = document.getElementById('cards');
  var filters = {};  // check key -> 1 (has the problem) | 2 (fine)
  var chosen = {};   // "attr=value" -> 1 (only these) | 2 (hide these)

  function has(card, attr, key) {
    return (' ' + card.getAttribute(attr) + ' ').indexOf(' ' + key + ' ') !== -1;
  }

  function paint(button, state) {
    button.classList.toggle('on', state === 1);
    button.classList.toggle('state-has', state === 2);
    button.setAttribute('aria-pressed', !!state);
  }

  // "Finished" is your own mark, remembered in this browser. Storage can be
  // blocked for local files; the button then lasts until the page is closed.
  var STORE = 'repo-healthcheck-finished';
  var finished = {};
  try { finished = JSON.parse(localStorage.getItem(STORE)) || {}; } catch (e) {}

  function stars(n) {
    var limits = %s, earned = 0;
    for (var i = 0; i < limits.length; i++) if (n <= limits[i][0]) { earned = limits[i][1]; break; }
    return [earned, '\u2605'.repeat(earned) + '\u2606'.repeat(3 - earned)];
  }

  function mark(card) {
    var on = finished[card.getAttribute('data-name')] === true;
    if (!card.hasAttribute('data-all')) {
      card.setAttribute('data-all', card.getAttribute('data-sort-gaps'));
      card.setAttribute('data-all-gaps', card.getAttribute('data-gaps'));
    }
    var n = on ? 0 : Number(card.getAttribute('data-all'));
    var gaps = on ? [] : card.getAttribute('data-all-gaps').split(' ').filter(Boolean);
    card.setAttribute('data-sort-gaps', n);
    card.setAttribute('data-gaps', gaps.join(' '));
    card.classList.toggle('finished', on);
    // Finished by your mark, or already known to be (locked, or its notes say so).
    card.setAttribute('data-finished', on || !!card.querySelector('.locked-note'));
    card.classList.remove('sev-good', 'sev-warn', 'sev-bad');
    card.classList.add(n === 0 ? 'sev-good' : n <= 2 ? 'sev-warn' : 'sev-bad');
    card.querySelector('.count').innerHTML = n ? '<b>' + n + '</b> to fix' : '\u2713 All clear';
    var s = stars(n), star = card.querySelector('.stars');
    star.textContent = s[1];
    star.setAttribute('aria-label', s[0] + ' of 3 stars');
    var win = card.querySelector('.win');
    if (win) win.hidden = on;
    var button = card.querySelector('.finish');
    if (!button) return;
    button.textContent = on ? '\u2713 Finished (click to undo)' : 'Mark as finished';
    button.setAttribute('aria-pressed', on);
  }

  // Totals, the number buttons and the problem counts all follow the cards.
  function recount() {
    var per = {}, clear = 0, left = 0;
    cards.forEach(function(card) {
      var n = Number(card.getAttribute('data-sort-gaps'));
      per[n] = (per[n] || 0) + 1;
      left += n;
      if (!n) clear++;
    });
    toggles.forEach(function(t) {
      if (t.getAttribute('data-toggle') !== 'finished') return;
      var value = t.getAttribute('data-value');
      t.querySelector('.chip-n').textContent =
        cards.filter(function(c) { return c.getAttribute('data-finished') === value; }).length;
    });
    var score = document.getElementById('score');
    score.textContent = clear === cards.length && clear
      ? '🏆 Congratulations! Every repo is all clear.'
      : '\u2605 ' + clear + ' of ' + cards.length + ' repos all clear \u00b7 ' + left + ' things left to fix';
    var bar = document.querySelector('progress');
    bar.value = clear;
    var box = document.getElementById('numbers');
    box.textContent = '';
    Object.keys(per).map(Number).sort(function(a, b) { return a - b; }).forEach(function(n) {
      var b = document.createElement('button');
      b.className = 'chip toggle';
      b.setAttribute('data-fix', n);
      b.textContent = (n ? n : '\u2605 All clear') + ' (' + per[n] + ')';
      b.addEventListener('click', function() { cycle(wanted, String(n)); apply(); });
      box.appendChild(b);
    });
    var any = document.createElement('button');
    any.className = 'chip';
    any.id = 'any-number';
    any.textContent = 'Any';
    any.addEventListener('click', function() { wanted = {}; apply(); });
    box.insertBefore(any, box.firstChild);
    numbers = Array.prototype.slice.call(box.querySelectorAll('[data-fix]'));
    chips.forEach(function(chip) {
      var key = chip.getAttribute('data-filter');
      var missing = cards.filter(function(c) { return has(c, 'data-gaps', key); }).length;
      chip.setAttribute('data-missing', missing);
    });
  }

  function cycle(store, key) {
    var state = ((store[key] || 0) + 1) %% 3;
    if (state) store[key] = state; else delete store[key];
  }

  function pairOf(t) {
    return t.getAttribute('data-toggle') + '=' + t.getAttribute('data-value');
  }

  function apply() {
    // Every word must be found; a word starting with "-" must not be.
    var words = search.value.toLowerCase().split(/\\s+/).filter(function(w) { return w && w !== '-'; });
    var shown = 0, unfinished = 0;
    cards.forEach(function(card) {
      var hay = card.getAttribute('data-search');
      if (card.getAttribute('data-finished') === 'true') hay += ' finished';
      var ok = words.every(function(w) {
        return w.charAt(0) === '-' ? hay.indexOf(w.slice(1)) === -1 : hay.indexOf(w) !== -1;
      });
      var n = card.getAttribute('data-sort-gaps');
      var only = Object.keys(wanted).filter(function(k) { return wanted[k] === 1; });
      ok = ok && wanted[n] !== 2 && (!only.length || wanted[n] === 1);
      ok = ok && Object.keys(chosen).every(function(pair) {
        var p = pair.split('=');
        return (card.getAttribute('data-' + p[0]) === p[1]) === (chosen[pair] === 1);
      });
      ok = ok && Object.keys(filters).every(function(key) {
        if (has(card, 'data-excluded', key)) return false;
        return has(card, 'data-gaps', key) === (filters[key] === 1);
      });
      card.hidden = !ok;
      if (ok) { shown++; if (n !== '0') unfinished++; }
    });
    document.getElementById('result-count').textContent = shown + ' of ' + cards.length + ' shown';
    var narrowed = shown < cards.length;
    var filtering = words.length || Object.keys(filters).length || Object.keys(chosen).length ||
      Object.keys(wanted).length;
    document.getElementById('clear-filter').hidden = !filtering;
    var any = document.getElementById('any-number');
    if (any) any.classList.toggle('on', !Object.keys(wanted).length);
    document.getElementById('cheer').hidden = !(narrowed && shown && !unfinished);
    document.getElementById('none').hidden = shown > 0;
    numbers.forEach(function(b) { paint(b, wanted[b.getAttribute('data-fix')]); });
    chips.forEach(function(chip) {
      var state = filters[chip.getAttribute('data-filter')] || 0;
      chip.classList.toggle('state-missing', state === 1);
      chip.classList.toggle('state-has', state === 2);
      chip.querySelector('.chip-n').textContent = chip.getAttribute(state === 2 ? 'data-has' : 'data-missing');
    });
    toggles.forEach(function(t) { paint(t, chosen[pairOf(t)]); });
  }

  function reorder() {
    var key = sort.value;
    cards.slice().sort(function(a, b) {
      var byName = a.getAttribute('data-name').localeCompare(b.getAttribute('data-name'));
      if (key === 'name') return byName;
      var av = a.getAttribute('data-sort-' + key), bv = b.getAttribute('data-sort-' + key);
      if (key === 'fewest') { av = a.getAttribute('data-sort-gaps'); bv = b.getAttribute('data-sort-gaps'); }
      var diff = key === 'pushed' ? bv.localeCompare(av) : Number(bv) - Number(av);
      if (key === 'fewest') diff = -diff;
      return diff || byName;
    }).forEach(function(card) { box.appendChild(card); });
  }

  chips.forEach(function(chip) {
    chip.addEventListener('click', function() {
      var key = chip.getAttribute('data-filter');
      var state = ((filters[key] || 0) + 1) %% 3;
      if (state) filters[key] = state; else delete filters[key];
      apply();
    });
  });
  toggles.forEach(function(t) {
    t.addEventListener('click', function() {
      cycle(chosen, pairOf(t));
      apply();
    });
  });
  cards.forEach(function(card) {
    mark(card);
    var finish = card.querySelector('.finish');
    if (finish) finish.addEventListener('click', function() {
      var name = card.getAttribute('data-name');
      if (finished[name]) delete finished[name]; else finished[name] = true;
      try { localStorage.setItem(STORE, JSON.stringify(finished)); } catch (e) {}
      mark(card);
      recount();
      apply();
      reorder();
    });
  });
  recount();
  search.addEventListener('input', apply);
  sort.addEventListener('change', reorder);
  function clearAll() {
    filters = {}; chosen = {}; wanted = {}; search.value = '';
    apply();
  }
  document.getElementById('clear-filter').addEventListener('click', clearAll);
  document.addEventListener('keydown', function(e) { if (e.key === 'Escape') clearAll(); });
  apply();
})();
"""
