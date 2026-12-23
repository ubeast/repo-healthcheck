"""How to fix each kind of problem: a ready-to-paste AI prompt and/or a GitHub link.

The tool is read-only: it never changes anything on GitHub (and the dashboard is a saved
file with no GitHub login, so it could not). Instead each problem gets:

(No ready-made ``gh`` commands: any command needs real values, such as topics, that only the
repo's own content can supply, and a placeholder that looks runnable would write nonsense to
GitHub. The prompts ask the AI to propose real values and wait for approval.)

* a **prompt** -- a self-contained instruction the person pastes into their favourite AI
  coding assistant ("write a README for this repo ..."), for problems that are fixed by
  writing a file or text; and/or
* a **link** to the GitHub page where the person makes the change themselves, for problems
  that are a setting or a thing to look at (branch protection, a failing run, a PR).

``render_portfolio`` calls ``fix_for`` once per fix item and ships the result in the page
data, so the rules stay in Python and ``dashboard.js`` only draws buttons. Prompts are
built per item; the page joins them for the "all repos missing X" and "everything in this
repo" bulk buttons.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from repo_healthcheck.github_api import RepoInfo

__all__ = ["Fix", "fix_for"]

# "#22 Some title" -> 22. Pull requests and issues arrive as free text with the number first.
_NUMBER = re.compile(r"^#(\d+)")

# What each missing-file problem asks the AI to write. Kept as plain sentences so a person can
# read and tweak them; {repo} is filled in with the repo's context by ``_context``.
# Short names for the checklist under each repo ("ubeast/admin: CLAUDE.md, LICENSE, .gitignore").
NAMES: dict[str, str] = {
    "readme": "README.md", "gitignore": ".gitignore", "claude_md": "CLAUDE.md", "agents_md": "AGENTS.md",
    "tests": "Tests", "ci": "CI workflow", "pyproject": "pyproject.toml", "license": "LICENSE",
    "pypi_name": "PyPI name conflict", "description": "Description", "topics": "Topics", "social": "Social preview image",
    "files": "Empty repo", "fresh": "Stale repo review", "branches": "Stray branches",
    "protected": "Branch protection", "jobs": "Failing job",
}

# For each problem: (what it is, why it is worth fixing), in plain words for someone who has never
# heard the term. Shown under each choice in the Fix Planner so a person can decide what to tick.
EXPLAIN: dict[str, tuple[str, str]] = {
    "ci": ("CI is a robot on GitHub (a GitHub Actions workflow) that re-runs your tests every time someone pushes "
           "a change.",
           "It catches breakage in future changes before you notice it. It only matters while a repo can still "
           "change: a locked repo cannot be pushed to, so the robot would never run."),
    "claude_md": ("A notes file that tells Claude Code how the project is laid out and run. Only asked about "
                  "repos where Claude has worked; if you never use Claude you will not see this.",
                  "Claude then follows your conventions instead of guessing."),
    "agents_md": ("A notes file that tells AI coding tools (Cursor, Codex, ...) how the project is run. Only "
                  "asked about repos those tools worked on.",
                  "Any AI tool you use starts with the right commands and rules."),
    "description": ("The one-line summary shown under the repo name on GitHub.",
                    "GitHub search and lists show it. Without one, people (and search engines) have little to go "
                    "on, so your project is harder to find and easier to skip."),
    "tests": ("A tests/ folder with automated checks of the code.",
              "Lets you change things later without silently breaking them."),
    "gitignore": ("A small file listing what git must never track: caches, virtual environments, editor files "
                  "and secrets such as .env.",
                  "Highly recommended. Without it, passwords and API keys can be committed by accident and, on a "
                  "public repo, are exposed to everyone; junk files also clutter every change you make."),
    "branches": ("Side branches that never became a pull request.",
                 "Often forgotten or already merged work; clearing them keeps the repo easy to read."),
    "protected": ("A GitHub rule that stops direct pushes, force-pushes or deletion of main.",
                  "Protects your working code from accidents."),
    "pyproject": ("pyproject.toml: the standard file describing a Python project and its dependencies.",
                  "Lets anyone (or any tool) install and build the project the same way."),
    "social": ("The picture shown when the repo link is shared on social sites or chat.",
               "A designed image makes the link look finished and gets more clicks."),
    "readme": ("README.md: the front page of the repo.",
               "Without it visitors cannot tell what the project does or how to use it."),
    "fresh": ("A repo nobody has pushed to for a long time. That does not mean it is wrong: it may simply be done.",
              "Nothing is broken, so there is nothing to fix. Ticking this adds a prompt asking the AI to look at "
              "the repo and recommend: leave it (finished), update it (still used), or archive it on GitHub "
              "(Settings > Archive this repository). It does not change the score."),
    "jobs": ("The latest automated run (GitHub Actions) failed.",
             "A red run means something is broken, or the checks no longer work."),
    "pypi_name": ("Another project on PyPI already uses this package's name, and it does not link to this repo.",
                  "You could not publish under that name. If you plan to publish, rename the package in "
                  "pyproject.toml now, before anyone installs it."),
    "topics": ("Keyword tags on the repo, like python or cli.",
               "They make the repo findable in GitHub's topic search."),
    "license": ("A LICENSE file saying what others may do with your code.",
                "With none, the default is 'all rights reserved': nobody can safely reuse it."),
    "files": ("A repo that exists on GitHub but has nothing in it yet.",
              "Either add a first commit or delete/archive it so it does not clutter your list."),
}

# The planner's heading for each problem. Plain words, and says when a problem only applies in
# some repos, so nobody wonders why they are asked about CLAUDE.md without ever having used Claude.
TITLES: dict[str, str] = {
    "claude_md": "No CLAUDE.md (only repos Claude worked on)",
    "agents_md": "No AGENTS.md (only repos other AI tools worked on)",
    "files": "Empty repo - no files",
    "fresh": "Not pushed to in a long time (review, not scored)",
    "social": "No social preview image (optional check)",
    "topics": "No topics (optional check)",
    "pyproject": "No usable pyproject.toml (Python repos)",
    "pypi_name": "Package name already used on PyPI (possible rename)",
}

# Who can actually finish each fix, so the planner is honest about what a prompt can do:
# "ai" = the AI does the whole thing; "draft" = the AI writes it, the person applies or chooses;
# "you" = a settings change or a decision on GitHub (the page gives a link, and the item is left
# out of the copied prompt). Every key in _TASKS needs an entry (a test enforces it).
WHO: dict[str, str] = {
    "readme": "ai", "gitignore": "ai", "claude_md": "ai", "agents_md": "ai", "tests": "ai", "ci": "ai",
    "pyproject": "ai", "jobs": "ai",
    "description": "draft", "topics": "draft", "social": "draft", "license": "draft", "pypi_name": "draft",
    "protected": "you", "branches": "you", "fresh": "you", "files": "you",
}
WHO_LABELS: dict[str, str] = {
    "ai": "AI does it",
    "draft": "AI drafts, you apply",
    "you": "You do it on GitHub",
}

_TASKS: dict[str, str] = {
    "pypi_name": (
        "The package name in these repos' pyproject.toml is already used on PyPI by a different project. Suggest "
        "three alternative names that are free on PyPI (check each at https://pypi.org/project/NAME/), and "
        "explain what else would change with a rename (import name, README, install command). Do not rename "
        "anything until I choose."
    ),
    "jobs": (
        "The latest automated job (GitHub Actions run) fails in these repos; the failing job is in "
        "brackets. Find out why from the run logs or workflow file, explain the cause, and fix it."
    ),
    "readme": (
        "These repos have no README. Read the code, then write a clear README.md at the repo root: what the "
        "project does, how to install and run it, a short usage example, and its license if it has one. "
        "Describe only what the code really does; do not invent features."
    ),
    "gitignore": (
        "These repos have no .gitignore. Look at the languages and tools each one uses and write a .gitignore that "
        "keeps build output, virtual environments, caches, editor files and secrets (.env) out of git."
    ),
    "claude_md": (
        "These repos have no CLAUDE.md. Read the code and write a short CLAUDE.md for AI coding assistants: the "
        "folder layout, the exact commands to run, test and lint it, and the conventions to follow. "
        "Base it on the real code; keep it under about 60 lines."
    ),
    "agents_md": (
        "These repos have no AGENTS.md. Read the code and write a short AGENTS.md for AI coding tools: the folder "
        "layout, the exact commands to run, test and lint it, and the conventions to follow. Base it on "
        "the real code; keep it under about 60 lines."
    ),
    "tests": (
        "These repos have no tests. Read the code and write real tests for its main behaviour in a tests/ folder, "
        "using the standard test tool for its language. Do not add empty or placeholder tests: each test "
        "must check something that could actually fail. If a repo has no runnable code (static HTML, notes), "
        "skip it and tell me why. Run the tests and report the result."
    ),
    "ci": (
        "These repos have no CI. Add a GitHub Actions workflow at .github/workflows/ci.yml that installs the "
        "project and runs its tests (and linter, if it has one) on every push and pull request. If a repo has "
        "no tests, build step or runnable code (static HTML, notes), skip it and tell me why; do not invent a "
        "pointless workflow."
    ),
    "pyproject": (
        "These repos have no usable pyproject.toml (missing, invalid TOML, or without the standard "
        "[project] table). Create or repair one for this Python project (src/ layout if it fits): name, "
        "version, description, requires-python, dependencies read from the code, and a console script if "
        "it has a command-line entry point. Use uv conventions."
    ),
    "license": (
        "These repos have no license. Ask me once which license I want (suggest MIT if I want it permissive), then add "
        "a LICENSE file with the correct year and my name, and mention it in the README. Flag any "
        "private or internal repo where an open license may not make sense before adding it."
    ),
    "description": (
        "These repos have no description. Read the README and code and suggest a one-line description under 100 "
        "characters. After I approve it, show me the command to set it: gh repo edit OWNER/REPO "
        "--description \"...\""
    ),
    "topics": (
        "These repos have no topics. Read the README and code and suggest 5 to 8 lowercase GitHub topics. After I "
        "approve them, show me the command to add them: gh repo edit OWNER/REPO --add-topic a,b,c"
    ),
    "social": (
        "These repos have no social preview image (the picture shown when the repo link is shared). Design a "
        "1280x640 px PNG or JPG under 1 MB: the repo name large, its one-line purpose, a simple clean "
        "background. Save it in the repo as docs/social-preview.png. Then tell me to upload it at "
        "Settings > General > Social preview on GitHub, because GitHub has no way to upload it automatically."
    ),
    "files": (
        "These repos have no files. Ask me what it was meant for. Then either help me add a first commit "
        "(a README and the starting code) or tell me whether it should be deleted or archived."
    ),
    "fresh": (
        "These repos have not been pushed to in a long time. Look at each and tell me whether it looks "
        "finished, abandoned or still useful, and whether archiving it on GitHub makes sense. Do not "
        "change anything; just give me your recommendation."
    ),
    "branches": (
        "These repos have extra branches. List them with their last commit dates, say which look merged or "
        "abandoned, and which are safe to delete. Do not delete anything without asking me."
    ),
    "protected": (
        "The main branch of each is not protected. Explain, step by step, how to protect it in each repo's "
        "GitHub settings (Settings > Branches, or Settings > Rules > Rulesets): require a pull request "
        "and block force pushes and deletion. Keep it short and concrete."
    ),
}

# Problems that are a setting or a thing to look at, so a link to the GitHub page is the fix.
_LINKS: dict[str, tuple[str, str]] = {
    "protected": ("Open branch settings", "/settings/branches"),
    "jobs": ("See failing run", "/actions"),
    "branches": ("Review branches", "/branches"),
    "social": ("Open settings (upload here)", "/settings#social-preview-upload"),
    "fresh": ("Open settings (archive is at the bottom)", "/settings#danger-zone"),
    "files": ("Open the repo", ""),
}


@dataclass(frozen=True)
class Fix:
    """What the page offers for one problem.

    ``task`` is the instruction for this *kind* of problem and ``name`` its short label; ``target``
    is the one line naming this repo. The page defines each task once, then lists each repo with
    just the names of its tasks, so a prompt for 15 repos is not 15 copies of one paragraph.
    """

    task: str = ""
    name: str = ""  # short label for the per-repo checklist
    target: str = ""
    link_label: str = ""
    url: str = ""
    who: str = ""  # "ai", "draft" or "you" (see WHO)
    who_label: str = ""  # the words the planner shows for it
    title: str = ""  # the planner's heading (see TITLES); blank = derive from the issue sentence
    what: str = ""  # plain-words explanation of the problem (see EXPLAIN)
    why: str = ""  # why it is worth fixing

    def to_dict(self) -> dict[str, str]:
        return {"task": self.task, "name": self.name, "target": self.target, "label": self.link_label,
                "url": self.url, "who": self.who, "who_label": self.who_label,
                "title": self.title, "what": self.what, "why": self.why}


def _target(repo: RepoInfo) -> str:
    """One line naming a repo: ``owner/name - language``.

    No URL: ``owner/name`` is all ``gh`` and ``git`` need, and the address just repeats it.
    """
    parts = [repo.full_name]
    if repo.language:
        parts.append(repo.language)
    return " - ".join(parts)


def fix_for(repo: RepoInfo, gap: str, detail: str = "") -> Fix | None:
    """The fix offered for one problem on one repo, or ``None`` when there is nothing useful.

    Only GitHub repos get fixes: the links are GitHub's, and tasks name GitHub commands.
    """
    if repo.platform != "github" or not repo.full_name:
        return None
    base = f"https://github.com/{repo.full_name}"
    task = _TASKS.get(gap, "")

    label, url = "", ""
    if gap in _LINKS:
        label, path = _LINKS[gap]
        url = base + path
    elif gap in ("pulls", "issues"):
        number = _NUMBER.match(detail)
        kind = "pull" if gap == "pulls" else "issues"
        label = "Open on GitHub"
        url = f"{base}/{kind}/{number.group(1)}" if number else f"{base}/{'pulls' if gap == 'pulls' else 'issues'}"

    if not (task or url):
        return None
    what, why = EXPLAIN.get(gap, ("", ""))
    return Fix(task=task, name=NAMES.get(gap, gap), target=_target(repo) if task else "", link_label=label, url=url,
               title=TITLES.get(gap, ""), what=what, why=why,
               who=WHO.get(gap, ""), who_label=WHO_LABELS.get(WHO.get(gap, ""), ""))
