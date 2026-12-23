(() => {
  'use strict';

  const RAW = JSON.parse(document.getElementById('repo-data').textContent);
  // Everything below that is a rule or a setting comes from Python (render_portfolio.py), so there
  // is one source of truth: the scores, weights, grade cutoffs, stale limit and the main account.
  const GENERATED = RAW.generated;
  const TODAY = new Date(GENERATED + 'T00:00:00');
  const STALE_DAYS = RAW.stale_days;
  const PRIMARY_OWNER = RAW.primary_owner;
  const GRADE_CUTOFFS = RAW.grade_cutoffs;      // [[90, 'A'], [80, 'B'], ...], best first
  const CHECK_WEIGHTS = RAW.check_weights;      // { readme: 15, ... } by check key
  const OPTIONAL_CHECKS = RAW.optional_checks || [];   // keys that count only when switched on (Checks menu)
  const STORE_OPTIONAL = 'rhc_v2_optional_checks';
  // Which optional checks this person switched on. Kept in the browser; none by default.
  const ENABLED_OPTIONAL = new Set((() => {
    try { return JSON.parse(localStorage.getItem(STORE_OPTIONAL) || '[]'); } catch (e) { return []; }
  })());
  const isOff = key => OPTIONAL_CHECKS.includes(key) && !ENABLED_OPTIONAL.has(key);

  const CHECK_MAP = [
    { key: 'readme', short: 'RDM', label: 'README' },
    { key: 'license', short: 'LIC', label: 'License' },
    { key: 'protected', short: 'PRT', label: 'Branch protected' },
    { key: 'jobs', short: 'JOB', label: 'Jobs passing' },
    { key: 'tests', short: 'TST', label: 'Tests' },
    { key: 'ci', short: 'CI', label: 'CI configured' },
    { key: 'gitignore', short: 'IGN', label: '.gitignore' },
    { key: 'description', short: 'DSC', label: 'Description' },
    { key: 'instructions', short: 'AI', label: 'Instructions file' },
    { key: 'fresh', short: 'ACT', label: 'Recent push' },
    { key: 'branches', short: 'BR', label: 'No stray branches' },
    { key: 'topics', short: 'TOP', label: 'Topics' },
    { key: 'social', short: 'SOC', label: 'Social preview' },
    { key: 'files', short: 'FIL', label: 'Has files' },
  ];

  const MATRIX_COLS = [
    { key: 'readme', short: 'README' },
    { key: 'license', short: 'License' },
    { key: 'protected', short: 'Protect' },
    { key: 'tests', short: 'Tests' },
    { key: 'ci', short: 'CI' },
    { key: 'jobs', short: 'Jobs' },
    { key: 'instructions', short: 'CLAUDE' },
  ];

  const GAP_LABELS = {
    social: 'No social preview image',
    ci: 'No CI config',
    topics: 'No topics',
    claude_md: 'No CLAUDE.md',
    agents_md: 'No AGENTS.md',
    files: 'Empty repo',
    description: 'No description',
    tests: 'No tests',
    license: 'No license',
    gitignore: 'No .gitignore',
    branches: 'Extra branches',
    protected: 'Main branch not protected',
    pyproject: 'No pyproject.toml',
    pypi_name: 'PyPI name conflict',
    readme: 'No README',
    fresh: `No push in ${STALE_DAYS}+ days`,
    jobs: 'Jobs failing',
    pulls: 'Open PRs',
    issues: 'Open issues',
  };

  // State persisted safely in localStorage
  const STORE_THEME = 'rhc_v2_theme';

  // Theme initialization (supports Light, Dark, Sepia, Ocean, Lagoon, and System)
  const themeSelect = document.getElementById('theme-select');
  function resolveTheme(choice) {
    if (choice === 'auto') {
      return (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
    }
    return choice;
  }
  function setTheme(choice) {
    const valid = ['light', 'dark', 'sepia', 'ocean', 'lagoon', 'auto'];
    const safeChoice = valid.includes(choice) ? choice : 'light';
    document.documentElement.dataset.theme = resolveTheme(safeChoice);
    if (themeSelect) themeSelect.value = safeChoice;
    try { localStorage.setItem(STORE_THEME, safeChoice); } catch (e) {}
  }
  let initialTheme = 'light';
  try { initialTheme = localStorage.getItem(STORE_THEME) || 'light'; } catch (e) {}
  setTheme(initialTheme);
  if (window.matchMedia) {
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
      if (themeSelect && themeSelect.value === 'auto') setTheme('auto');
    });
  }

  // Helpers
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  // A repo's picture (an inline data: URI from Python), or a lettered placeholder so cards line up.
  // Only data:image/ is accepted, as the page never loads a picture from anywhere else.
  function mediaHtml(r, cls) {
    const ok = typeof r.image === 'string' && r.image.startsWith('data:image/');
    return ok
      ? `<div class="${cls}"><img src="${esc(r.image)}" alt="Picture of ${esc(r.name)}" loading="lazy"></div>`
      : `<div class="${cls} placeholder" aria-hidden="true">${esc((r.name || '?').replace(/^[a-z]-/i, '').slice(0, 2).toUpperCase())}</div>`;
  }
  // What the page offers for a problem. The tool changes nothing on GitHub, so a fix is either a
  // prompt to paste into the person's own AI assistant (for things that mean writing a file or text),
  // a link to the GitHub page where a setting is changed, or both. The rules live in fix_links.py.
  function fixHtml(f) {
    const fx = f.fix;
    if (!fx || !fx.url || !/^https:\/\/github\.com\//.test(fx.url)) return '';
    return `<span class="fix-actions"><a class="fix-link" href="${esc(fx.url)}" target="_blank" rel="noopener">${esc(fx.label || 'Open')} ↗</a></span>`;
  }
  async function copyText(text, okMessage) {
    try { await navigator.clipboard.writeText(text); toast(okMessage); }
    catch (e) { toast('Could not copy automatically. Your browser blocked it.'); }
  }
  // Several problems -> one prompt, laid out so nothing repeats: each kind of task is defined once,
  // then every repo is listed once with just the names of its tasks. The AI works one repo at a
  // time, so each repo is opened once however many things are wrong with it.
  // `entries` are {repo, item} pairs from the planner.
  // Prompt that asks the user's own AI to mark repos finished on GitHub. This page writes nothing to
  // GitHub: the AI shows each command and the user runs it. "Finished" must be a signal this tool can read
  // back (see health.finished): a ruleset that blocks updates to the default branch, or HANDOFF.md saying
  // nothing is left. The repo list comes from the page data, so no account or repo name is hardcoded here.
  function finishPrompt(list) {
    const lines = list.map((r, n) => `${n + 1}. ${[r.full_name, r.language, r.visibility].filter(Boolean).join(' - ')}`).join('\n');
    return `These ${list.length} GitHub repositor${list.length === 1 ? 'y' : 'ies'} meet my definition of done in my repo health check (all checks pass, no open work, README checked), so I think they are finished. Help me mark each one as finished, one repository at a time.

Rules:
- Never run a gh command that changes a repo yourself: show me the command and I will run it.
- Before anything else, ask me to confirm the repo is really finished. Skip any I say are not.
- Look at the repo first (README, HANDOFF.md, open issues and pull requests) and tell me if something looks unfinished.

How my dashboard recognises a finished repo (do whichever fits, tell me which you chose):
- Lock it: a GitHub ruleset on the default branch that blocks updates, so nothing can be pushed until I turn the ruleset off. Explain in one sentence how I undo it (delete or disable the ruleset). Show me the exact gh command.
- Or, if the repo has a HANDOFF.md: change its "Next steps" section so it starts with "Nothing planned." and show me the change.
Do not archive the repo unless I ask.

Repositories:
${lines}

Start with #1.`;
  }

  function bulkPrompt(entries) {
    // Items the person does on GitHub themselves are not in the prompt: the AI cannot do them.
    const usable = entries.filter(e => e.item.fix && e.item.fix.task && e.item.fix.who !== 'you');
    const tasks = new Map();   // key -> {name, task}
    const perRepo = new Map(); // full_name -> {target, names[]}
    usable.forEach(({ repo, item }) => {
      tasks.set(item.key, { name: item.fix.name, task: item.fix.task });
      const r = perRepo.get(repo.full_name) || { target: item.fix.target, names: [] };
      r.names.push(item.detail ? `${item.fix.name} (${item.detail})` : item.fix.name);
      perRepo.set(repo.full_name, r);
    });
    const defs = [...tasks.values()].map(t => `- **${t.name}:** ${t.task}`).join('\n');
    const queue = [...perRepo.values()].map((r, n) => `${n + 1}. ${r.target}: ${r.names.join(', ')}`).join('\n');
    return `I have ${usable.length} fixes across ${perRepo.size} GitHub repositories. Process them one repository at a time, `
      + 'so each repo is looked at once and all its fixes are done together.\n\n'
      + '### Rules\n'
      + '- Show me the proposed changes before you commit anything, and wait for my go-ahead.\n'
      + '- Never run a `gh` command that changes a repo yourself: show me the command and I will run it.\n'
      + '- If a task does not make sense for a repo (for example CI on static HTML), skip it and tell me why.\n'
      + '- Base everything on the actual code and files in each repo. Do not guess. If you cannot access a repo or do a task, tell me and move on.\n'
      + '- Keep a running checklist of finished and remaining repos.\n\n'
      + `### Task definitions\n${defs}\n\n### Repositories\n${queue}\n\nStart with #1.`;
  }

  // Links inside a clickable row must not also open the repo drawer.
  function bindFixButtons(root) {
    root.querySelectorAll('.fix-link').forEach(a => a.addEventListener('click', ev => ev.stopPropagation()));
  }

  // "Who is using it", in words. Clones and views are the last 14 days (GitHub keeps no more) and are
  // shown as total (unique people/machines). null means GitHub wouldn't say (it needs push access).
  // A short "name . visitors" list for the detail panel; nothing is drawn when GitHub reported none.
  // A finished repo is not scored, but a failing core check stays visible.
  function finishedFlag(r) {
    if (!r.isFinished || !(r.finished_open || []).length) return '';
    const names = r.finished_open.map(k => (CHECK_MAP.find(c => c.key === k) || { label: k }).label).join(', ');
    return `<div class="rc-package"><span class="rc-chip pill-warn" title="Marked finished, but a core check still fails">Finished, but missing: ${esc(names)}</span></div>`;
  }
  // PyPI badge for Python packages; the wording and colour come from Python (_package_badge).
  function packageBadge(r) {
    const p = r.package;
    const type = r.type_label ? `<span class="rc-chip pill-outline" title="What kind of repo this is">${esc(r.type_label)}</span> ` : '';
    if (!p || !p.label) {
      // Apps and other repos with no PyPI badge still show their version, so a release is never invisible.
      const rel = r.release ? `<span class="rc-chip pill-accent" title="Latest GitHub release">Release ${esc(r.release)}</span>` : '';
      return type || rel ? `<div class="rc-package">${type}${rel}</div>` : '';
    }
    const text = `${esc(p.label)}${p.release ? ' · ' + esc(p.release) : ''}`;
    const tone = p.tone === 'ok' ? 'pill-accent' : p.tone === 'warn' ? 'pill-warn' : 'pill-outline';
    const inner = `<span class="rc-chip ${tone}" title="Package ${esc(p.name)}">${text}</span>`;
    return `<div class="rc-package">${type}${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener">${inner}</a>` : inner}</div>`;
  }
  function uniq(n) { return n === null || n === undefined ? '?' : String(n); }
  // Only measures that have a count are shown; zeros and unknowns are left out.
  function audienceLine(r) {
    const a = r.audience || {};
    const bits = [];
    if (a.stars) bits.push(`★ ${a.stars}`);
    if (a.forks) bits.push(`${a.forks} fork${a.forks === 1 ? '' : 's'}`);
    if (a.clones_unique) bits.push(`${a.clones_unique} cloner${a.clones_unique === 1 ? '' : 's'} (14d)`);
    if (a.views_unique) bits.push(`${a.views_unique} visitor${a.views_unique === 1 ? '' : 's'} (14d)`);
    if (a.downloads) bits.push(`${a.downloads} download${a.downloads === 1 ? '' : 's'}`);
    return bits.join(' · ');
  }

  // The live demo / website, when the repo publishes one: a real button that shows the address.
  function demoUrl(r) {
    const site = r.facts && r.facts.Website;
    return site && /^https?:\/\//.test(site) ? site : '';
  }
  function shortUrl(u) { return u.replace(/^https?:\/\//, '').replace(/\/$/, ''); }

  function gradeFor(pct) {
    if (pct === null || pct === undefined) return '';
    const hit = GRADE_CUTOFFS.find(([min]) => pct >= min);
    return hit ? hit[1] : GRADE_CUTOFFS[GRADE_CUTOFFS.length - 1][1];
  }

  function scoreColor(pct) {
    if (pct === null) return 'var(--muted)';
    if (pct >= 90) return 'var(--good)';
    if (pct >= 80) return 'var(--info)';
    if (pct >= 70) return 'var(--warn)';
    if (pct >= 60) return '#ea580c';
    return 'var(--bad)';
  }

  function daysSince(dateStr) {
    if (!dateStr) return 9999;
    const d = new Date(dateStr + 'T00:00:00');
    if (isNaN(d)) return 9999;
    return Math.max(0, Math.round((TODAY - d) / 86400000));
  }

  function relDate(dateStr) {
    if (!dateStr) return 'never';
    const days = daysSince(dateStr);
    if (days === 0) return 'today';
    if (days === 1) return '1d ago';
    if (days < 30) return days + 'd ago';
    if (days < 365) return Math.round(days / 30) + 'mo ago';
    return (days / 365).toFixed(1).replace(/\.0$/, '') + 'y ago';
  }

  // A fix item's id: stable across reloads, so ticks saved in the browser line up with it.
  function itemKey(repoFull, fi, idx) {
    return `${repoFull}::${fi.kind}::${fi.detail || idx}`;
  }

  // Enrich repos with live computed scores reflecting user checkboxes & finished marks
  function computeRepos() {
    return RAW.repos.map(r => {
      // Finished comes only from the repo itself (locked ruleset / HANDOFF.md), never from a browser-only mark.
      const isFinished = r.finished;
      const rawGaps = new Set(r.gaps.filter(g => !isOff(g)));

      // Fix items arrive with their priority (pri), the scored check they belong to (check)
      // and the gap they clear (key) already worked out in Python.
      const fixList = (r.fix_items || []).filter(fi => !isOff(fi.key)).map((fi, idx) => {
        const id = itemKey(r.full_name, fi, idx);
        return { ...fi, id, done: false };
      });
      // The score's pass / fail / not-applicable per check, straight from score.py.
      const resultByKey = {};
      (r.scored_checks || []).forEach(c => { resultByKey[c.key] = c.result; });
      const checks = CHECK_MAP.map(cm => {
        const result = resultByKey[cm.key];
        return {
          ...cm,
          weight: CHECK_WEIGHTS[cm.key],
          passed: result === 'pass' ? true : result === 'fail' ? false : null,
        };
      });

      const checkByKey = {};
      checks.forEach(c => { checkByKey[c.key] = c; });

      let score = null;
      let grade = '';
      let earned = 0;
      let possible = 0;
      if (!r.archived && !isFinished) {
        checks.forEach(c => {
          if (c.passed !== null && !isOff(c.key)) {
            possible += c.weight;
            if (c.passed === true) earned += c.weight;
          }
        });
        if (possible > 0) {
          score = Math.round((100 * earned) / possible);
          grade = gradeFor(score);
        }
      }

      const setupOpen = fixList.filter(f => f.pri !== 'backlog' && !f.done && !isFinished);
      const backlogOpen = fixList.filter(f => f.pri === 'backlog' && !f.done && !isFinished);
      const activeGaps = [...rawGaps];

      return {
        ...r,
        isFinished,
        checks,
        checkByKey,
        score,
        grade,
        earned,
        possible,
        fixList,
        setupGapsCount: setupOpen.length,
        backlogCount: backlogOpen.length,
        activeGaps: isFinished ? [] : activeGaps,
        daysAgo: daysSince(r.pushed),
        searchBlob: [
          r.full_name, r.name, r.owner, r.description, r.language, r.visibility,
          ...(r.fix_items || []).map(x => x.kind + ' ' + x.detail),
          // Words differ on purpose: searching "on pypi" must not also match "not on pypi" (the Features filter is exact).
          r.package && r.package.label ? 'pypi package ' + r.package.name + ' ' + (r.package.on_pypi ? 'on pypi ' + r.package.label : 'unpublished no pypi listing') : '',
          r.finished_open && r.finished_open.length ? 'finished but open' : '',
          demoUrl(r) ? 'live demo demo website' : '',
        ].join(' ').toLowerCase(),
      };
    });
  }

  let repos = computeRepos();

  // Toast helper
  let toastTimer = null;
  function toast(msg) {
    const el = document.getElementById('toast');
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 2200);
  }

  // UI state
  let activeView = 'repos';
  let repoLayout = 'cards';
  let filterState = { search: '', owner: 'all', vis: 'all', grade: 'all', gap: 'all', lang: 'all', has: 'all', hide: [], sort: 'score_asc' };
  let openRepoName = null;

  // Navigation
  function switchView(view) {
    activeView = view;
    document.querySelectorAll('.nav-tab').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.view === view);
    });
    document.querySelectorAll('.view').forEach(sec => {
      sec.classList.toggle('active', sec.id === 'view-' + view);
    });
    if (view === 'overview') renderOverview();
    if (view === 'repos') renderRepos();
    if (view === 'queue') renderQueue();
    if (view === 'insights') renderInsights();
    if (view === 'audience') renderAudience();
    window.scrollTo({ top: 0, behavior: 'instant' });
  }

  function updateHeaderBadges() {
    document.getElementById('nav-repo-count').textContent = repos.length;
    const pendingAll = repos.reduce((s, r) => s + r.setupGapsCount + r.backlogCount, 0);
    document.getElementById('nav-queue-count').textContent = pendingAll;
    const owners = [...new Set(repos.map(r => r.owner))].sort().join(', ');
    document.getElementById('brand-sub').textContent = `${owners} · ${GENERATED}`;
  }

  function svgRing(score, size = 46, stroke = 5) {
    const r = (size - stroke) / 2;
    const c = 2 * Math.PI * r;
    const pct = score === null ? 0 : Math.max(0, Math.min(100, score));
    const dash = (pct / 100) * c;
    const color = scoreColor(score);
    const label = score === null ? '—' : score;
    return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" style="flex-shrink:0;">
      <circle cx="${size/2}" cy="${size/2}" r="${r}" fill="none" stroke="var(--surface-2)" stroke-width="${stroke}"/>
      ${score !== null ? `<circle cx="${size/2}" cy="${size/2}" r="${r}" fill="none" stroke="${color}" stroke-width="${stroke}" stroke-dasharray="${dash.toFixed(1)} ${c.toFixed(1)}" stroke-linecap="round" transform="rotate(-90 ${size/2} ${size/2})"/>` : ''}
      <text x="50%" y="50%" text-anchor="middle" dominant-baseline="central" font-size="${size >= 80 ? 30 : size >= 60 ? 22 : size < 42 ? 11 : 13}" font-weight="700" font-family="var(--mono)" fill="var(--ink)">${label}</text>
    </svg>`;
  }

  // A finished repo is complete, so it gets a full green ring with a tick instead of a score.
  // (It is still left out of averages: see computeRepos, where finished repos have no score.)
  function ringFor(r, size, stroke) {
    if (!r.isFinished) return svgRing(r.score, size, stroke);
    const rad = (size - stroke) / 2;
    return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" style="flex-shrink:0;" role="img" aria-label="Finished">
      <circle cx="${size/2}" cy="${size/2}" r="${rad}" fill="none" stroke="var(--good)" stroke-width="${stroke}"/>
      <text x="50%" y="50%" text-anchor="middle" dominant-baseline="central" font-size="${Math.round(size * 0.42)}" font-weight="700" fill="var(--good)">✓</text>
    </svg>`;
  }

  // Render Overview
  function renderOverview() {
    renderRepoSummary();
    const scored = repos.filter(r => r.score !== null);
    const avg = scored.length ? Math.round(scored.reduce((s, r) => s + r.score, 0) / scored.length) : 0;
    const avgGrade = gradeFor(avg);
    const grades = { A: 0, B: 0, C: 0, D: 0, F: 0 };
    scored.forEach(r => { if (grades[r.grade] !== undefined) grades[r.grade]++; });
    const finishedCount = repos.filter(r => r.isFinished).length;

    const totalSetup = repos.reduce((s, r) => s + r.setupGapsCount, 0);
    const totalBacklog = repos.reduce((s, r) => s + r.backlogCount, 0);
    const totalPRs = repos.reduce((s, r) => s + (r.isFinished ? 0 : r.fixList.filter(f => f.kind === 'pull request waiting' && !f.done).length), 0);
    const totalIssues = repos.reduce((s, r) => s + (r.isFinished ? 0 : r.fixList.filter(f => f.kind === 'open issue' && !f.done).length), 0);

    const failingJobs = repos.filter(r => !r.isFinished && r.checkByKey.jobs && r.checkByKey.jobs.passed === false).length;
    const unprot = repos.filter(r => !r.isFinished && r.checkByKey.protected && r.checkByKey.protected.passed === false).length;
    const noReadme = repos.filter(r => !r.isFinished && r.checkByKey.readme && r.checkByKey.readme.passed === false).length;
    const staleCount = repos.filter(r => !r.isFinished && r.checkByKey.fresh && r.checkByKey.fresh.passed === false).length;

    const owners = [...new Set(repos.map(r => r.owner))].sort();
    document.getElementById('overview-sub').textContent =
      `${repos.length} repositories across ${owners.join(' & ')} · ${scored.length} scored, ${finishedCount} finished/locked · Snapshot ${GENERATED}`;

    const gColors = { A: 'var(--good)', B: 'var(--info)', C: 'var(--warn)', D: '#ea580c', F: 'var(--bad)' };
    const gradeBarHtml = ['A', 'B', 'C', 'D', 'F'].map(g => {
      const pct = scored.length ? (grades[g] / scored.length) * 100 : 0;
      return pct > 0 ? `<button type="button" class="grade-seg" data-grade-jump="${g}" style="width:${pct}%;background:${gColors[g]}" title="Grade ${g}: ${grades[g]} repos"></button>` : '';
    }).join('');
    const gradeLegendHtml = ['A', 'B', 'C', 'D', 'F'].map(g =>
      `<button type="button" class="grade-leg-btn" data-grade-jump="${g}"><span class="dot" style="background:${gColors[g]}"></span>${g} <strong>${grades[g]}</strong></button>`
    ).join('');

    document.getElementById('kpi-grid').innerHTML = `
      <div class="kpi">
        <div class="kpi-label">Portfolio Score</div>
        <div class="kpi-row">
          ${svgRing(avg, 54, 6)}
          <div>
            <div class="kpi-val">${avg}<span style="font-size:15px;color:var(--muted);font-weight:600;">/100</span></div>
            <div class="kpi-foot"><span class="grade-badge grade-${avgGrade}" style="width:22px;height:22px;font-size:11px;">${avgGrade}</span> ${scored.length} scored repos</div>
          </div>
        </div>
      </div>

      <div class="kpi">
        <div class="kpi-label">Grade Distribution</div>
        <div class="kpi-val">${grades.A}<span style="font-size:15px;color:var(--muted);font-weight:500;"> A · ${grades.F} F</span></div>
        <div class="grade-bar">${gradeBarHtml}</div>
        <div class="grade-legend">${gradeLegendHtml}</div>
      </div>

      <div class="kpi">
        <div class="kpi-label">Setup Gaps vs. Backlog</div>
        <div class="kpi-val">${totalSetup}<span style="font-size:15px;color:var(--muted);font-weight:500;"> setup gaps</span></div>
        <div class="kpi-foot">
          <span class="pill pill-info">${totalPRs} open PRs</span>
          <span class="pill pill-neutral">${totalIssues} open issues</span>
        </div>
      </div>

      <div class="kpi">
        <div class="kpi-label">Critical Signals</div>
        <div class="alert-chips">
          <button type="button" class="alert-chip ${failingJobs ? 'bad' : ''}" data-gap-jump="jobs"><strong>${failingJobs}</strong> failing job${failingJobs === 1 ? '' : 's'}</button>
          <button type="button" class="alert-chip ${unprot ? 'bad' : ''}" data-gap-jump="protected"><strong>${unprot}</strong> unprotected</button>
          <button type="button" class="alert-chip" data-gap-jump="readme"><strong>${noReadme}</strong> no README</button>
          <button type="button" class="alert-chip" data-gap-jump="fresh"><strong>${staleCount}</strong> stale ${STALE_DAYS}d+</button>
        </div>
        <div class="kpi-foot">Click any signal to filter matching repos</div>
      </div>
    `;

    // Most common setup gaps
    const gapKeys = ['ci', 'topics', 'claude_md', 'description', 'tests', 'license', 'gitignore', 'branches', 'protected', 'readme', 'fresh', 'jobs'];
    const gapStats = gapKeys.map(k => {
      const count = repos.filter(r => r.activeGaps.includes(k)).length;
      const applicable = repos.filter(r => !r.isFinished && !r.excluded.includes(k)).length;
      return { key: k, label: GAP_LABELS[k] || k, count, applicable };
    }).filter(g => g.count > 0).sort((a, b) => b.count - a.count);

    const maxGap = Math.max(1, ...gapStats.map(g => g.count));
    document.getElementById('gap-bars').innerHTML = gapStats.slice(0, 9).map(g => {
      const pct = Math.round((g.count / maxGap) * 100);
      const color = (g.key === 'jobs' || g.key === 'protected' || g.key === 'readme') ? 'var(--bad)'
        : (g.key === 'license' || g.key === 'tests' || g.key === 'ci') ? 'var(--warn)'
        : 'var(--accent)';
      return `<button type="button" class="bar-row" data-gap-jump="${g.key}">
        <span class="bar-name">${esc(g.label)}</span>
        <span class="bar-track"><span class="bar-fill" style="width:${pct}%;background:${color};"></span></span>
        <span class="bar-val">${g.count}<span style="color:var(--muted);font-weight:400;">/${g.applicable}</span></span>
      </button>`;
    }).join('');

    // Owner & visibility breakdown
    const groupStats = (label, filterFn, color) => {
      const list = scored.filter(filterFn);
      const a = list.length ? Math.round(list.reduce((s, r) => s + r.score, 0) / list.length) : 0;
      const aGrade = gradeFor(a);
      return `<div style="display:flex;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid var(--border);">
        <div style="width:110px;font-weight:600;font-size:13px;">${esc(label)}</div>
        <div class="bar-track" style="flex:1;height:10px;"><div class="bar-fill" style="width:${a}%;background:${color};"></div></div>
        <span class="mono" style="font-size:12.5px;font-weight:700;width:36px;text-align:right;">${a}</span>
        <span class="grade-badge grade-${aGrade}" style="width:24px;height:24px;font-size:11px;">${aGrade}</span>
        <span style="font-size:12px;color:var(--muted);width:54px;text-align:right;">${list.length} repos</span>
      </div>`;
    };
    document.getElementById('owner-breakdown').innerHTML = `
      ${owners.map((o, i) => groupStats(o, r => r.owner === o, i === 0 ? 'var(--accent)' : 'var(--info)')).join('')}
      ${groupStats('Public repos', r => r.visibility === 'public', 'var(--good)')}
      ${groupStats('Private repos', r => r.visibility === 'private', 'var(--warn)')}
      <div style="padding-top:12px;font-size:12.5px;color:var(--muted);">
        Note: Private repositories on free GitHub plans return <span class="mono">unknown</span> for branch protection and are excluded from the denominator instead of penalized.
      </div>
    `;

    // Worst list
    const worst = [...scored].sort((a, b) => a.score - b.score || b.setupGapsCount - a.setupGapsCount).slice(0, 6);
    document.getElementById('worst-list').innerHTML = worst.map(r => {
      const topMissing = r.checks.filter(c => c.passed === false).slice(0, 3).map(c => c.label).join(', ');
      return `<button type="button" class="mini-item" data-open-repo="${esc(r.full_name)}">
        <span class="grade-badge grade-${r.grade}">${r.grade}</span>
        <div class="mini-main">
          <div class="mini-title">${esc(r.name)} <span class="pill pill-outline" style="font-size:10.5px;">${esc(r.visibility)}</span></div>
          <div class="mini-sub">Missing: ${esc(topMissing || 'none')}</div>
        </div>
        <div class="mini-right">
          <div class="mono" style="font-weight:700;font-size:13.5px;color:${scoreColor(r.score)}">${r.score}</div>
          <div style="font-size:11px;color:var(--muted);">${r.setupGapsCount} gaps</div>
        </div>
      </button>`;
    }).join('');

    // Quick wins (75–89)
    const quick = [...scored].filter(r => r.score >= 70 && r.score < 90).sort((a, b) => b.score - a.score).slice(0, 6);
    document.getElementById('quickwins-list').innerHTML = quick.map(r => {
      const missing = r.checks.filter(c => c.passed === false).map(c => c.label).join(', ');
      return `<button type="button" class="mini-item" data-open-repo="${esc(r.full_name)}">
        <span class="grade-badge grade-${r.grade}">${r.grade}</span>
        <div class="mini-main">
          <div class="mini-title">${esc(r.name)} <span class="pill pill-neutral" style="font-size:10.5px;">${esc(r.language)}</span></div>
          <div class="mini-sub">Needs: ${esc(missing)}${r.checks.some(c => c.passed === false && ['tests', 'ci', 'jobs'].includes(c.key)) ? ' · <em>includes real work</em>' : ''}</div>
        </div>
        <div class="mini-right">
          <div class="mono" style="font-weight:700;font-size:13.5px;color:${scoreColor(r.score)}">${r.score}</div>
          <div style="font-size:11px;color:var(--good-ink);">+${90 - r.score} to A</div>
        </div>
      </button>`;
    }).join('') || '<div class="empty-state">Every active repo is already an A or needs deeper setup work.</div>';

    // Bind interactive jumps inside Overview
    document.querySelectorAll('#view-overview [data-gap-jump]').forEach(el => {
      el.addEventListener('click', () => {
        filterState = { ...filterState, search: '', owner: 'all', vis: 'all', grade: 'all', hide: [], lang: 'all', gap: el.dataset.gapJump };
        syncFilterInputs();
        switchView('repos');
      });
    });
    document.querySelectorAll('#view-overview [data-grade-jump]').forEach(el => {
      el.addEventListener('click', () => {
        filterState = { ...filterState, search: '', owner: 'all', vis: 'all', gap: 'all', hide: [], lang: 'all', grade: el.dataset.gradeJump };
        syncFilterInputs();
        switchView('repos');
      });
    });
    document.querySelectorAll('#view-overview [data-open-repo]').forEach(el => {
      el.addEventListener('click', () => openDrawer(el.dataset.openRepo));
    });
  }

  // Filter helpers
  function populateFilterOptions() {
    const owners = [...new Set(repos.map(r => r.owner))].sort();
    const ownerSel = document.getElementById('filter-owner');
    ownerSel.innerHTML = '<option value="all">All owners</option>' + owners.map(o => `<option value="${esc(o)}">${esc(o)}</option>`).join('');

    const langs = [...new Set(repos.map(r => r.language))].sort();
    document.getElementById('filter-lang').innerHTML = '<option value="all">All languages</option>' +
      langs.map(l => `<option value="${esc(l)}">${esc(l)}</option>`).join('');

    const gapSel = document.getElementById('filter-gap');
    gapSel.innerHTML = '<option value="all">Any check</option>' +
      Object.entries(GAP_LABELS)
        // Only checks that some repo really has: no CLAUDE.md row when no repo used Claude, nothing for a
        // switched-off optional check.
        .filter(([k]) => !isOff(k) && repos.some(r => r.activeGaps.includes(k)))
        .map(([k, lbl]) => {
          // Only core checks are "problems"; optional ones and the stale review are suggestions.
          const prefix = k === 'fresh' ? 'Review' : OPTIONAL_CHECKS.includes(k) ? 'Optional' : 'Problem';
          return `<option value="${k}">${prefix}: ${esc(lbl)}</option>`;
        }).join('');
  }

  function syncFilterInputs() {
    document.getElementById('repo-search').value = filterState.search;
    document.getElementById('filter-owner').value = filterState.owner;
    document.getElementById('filter-vis').value = filterState.vis;
    document.getElementById('filter-grade').value = filterState.grade;
    document.getElementById('filter-gap').value = filterState.gap;
    document.getElementById('filter-has').value = filterState.has || 'all';
    document.getElementById('filter-lang').value = filterState.lang;
    document.getElementById('sort-repos').value = filterState.sort;
  }

  // Does a repo belong to one of the pills (grade letter, 'finished' or 'ready')?
  function inPill(r, key) {
    if (key === 'finished') return !!r.isFinished;
    if (key === 'ready') return isReadyToFinish(r);
    return !r.isFinished && r.grade === key;
  }

  // A pill goes: off, show only these, hide these, off. Several can be hidden at once.
  function clickPill(key) {
    if (key === 'all') { filterState.grade = 'all'; filterState.hide = []; }
    else if (filterState.hide.includes(key)) filterState.hide = filterState.hide.filter(k => k !== key);
    else if (filterState.grade === key) { filterState.grade = 'all'; filterState.hide = [...filterState.hide, key]; }
    else filterState.grade = key;
  }

  // ignoreGrade: the grade pills count repos under every OTHER filter, so a pill's number matches what clicking it shows.
  function getFilteredRepos(ignoreGrade = false) {
    const q = filterState.search.trim().toLowerCase();
    const list = repos.filter(r => {
      if (q && !r.searchBlob.includes(q)) return false;
      if (filterState.owner !== 'all' && r.owner !== filterState.owner) return false;
      if (filterState.vis !== 'all' && r.visibility !== filterState.vis) return false;
      const g = ignoreGrade ? 'all' : filterState.grade;
      if (g !== 'all' && !inPill(r, g)) return false;
      if (!ignoreGrade && filterState.hide.some(k => inPill(r, k))) return false;
      if (filterState.gap !== 'all' && !r.activeGaps.includes(filterState.gap)) return false;
      const has = filterState.has || 'all';
      if (has === 'demo' && !demoUrl(r)) return false;
      if (has === 'pypi' && !(r.package && r.package.on_pypi)) return false;
      if (has === 'app' && r.type_label !== 'App') return false;
      if (has === 'package' && !/Package$/.test(r.type_label || '')) return false;
      if (has === 'nopypi' && !(r.package && r.package.tone === 'none')) return false;
      if (filterState.lang !== 'all' && r.language !== filterState.lang) return false;
      return true;
    });

    list.sort((a, b) => {
      const sA = a.score === null ? 999 : a.score;
      const sB = b.score === null ? 999 : b.score;
      switch (filterState.sort) {
        // Finished repos have no number (sA/sB = 999): they count as the best, so "Highest first" starts with Done.
        case 'score_desc': return sB - sA || a.name.localeCompare(b.name);
        case 'stars_desc': return ((b.audience || {}).stars || 0) - ((a.audience || {}).stars || 0) || a.name.localeCompare(b.name);
        case 'clones_unique_desc': return ((b.audience || {}).clones_unique || 0) - ((a.audience || {}).clones_unique || 0) || a.name.localeCompare(b.name);
        case 'views_unique_desc': return ((b.audience || {}).views_unique || 0) - ((a.audience || {}).views_unique || 0) || a.name.localeCompare(b.name);
        case 'backlog_desc': return b.backlogCount - a.backlogCount || sA - sB;
        case 'pushed_desc': return (b.pushed || '').localeCompare(a.pushed || '');
        case 'pushed_asc': return (a.pushed || '').localeCompare(b.pushed || '');
        case 'name_asc': return a.full_name.localeCompare(b.full_name);
        default: return sA - sB || b.setupGapsCount - a.setupGapsCount || a.name.localeCompare(b.name);
      }
    });
    return list;
  }

  function renderCheckIcon(check) {
    if (!check || check.passed === null) return '<span class="check-dot check-na" title="Not applicable / unavailable">—</span>';
    if (check.passed === true) return `<span class="check-dot check-pass" title="${esc(check.label)}: Pass">✓</span>`;
    return `<span class="check-dot check-fail" title="${esc(check.label)}: Missing">✕</span>`;
  }

  // A perfect score that is not yet marked finished: a candidate to declare done (the person decides).
  // Ready to lock = every item of the person's definition of done passes (done.py decides; the page only reads it).
  function isReadyToFinish(r) { return !!r.ready_to_lock && !r.isFinished; }

  // Scorecard-style summary at the top of the Repos tab: average, grade, and the most-missed checks.
  function renderRepoSummary() {
    const scored = repos.filter(r => r.score !== null);
    const avg = scored.length ? Math.round(scored.reduce((t, r) => t + r.score, 0) / scored.length) : 0;
    const missed = CHECK_MAP.map(cm => ({
      label: cm.label, key: cm.key,
      n: scored.filter(r => r.checkByKey[cm.key] && r.checkByKey[cm.key].passed === false).length,
    })).filter(x => x.n).sort((a, b) => b.n - a.n).slice(0, 5);
    const html = `
      <div class="sum-score">${svgRing(avg, 100, 10)}
        <div><div class="muted">Average of ${scored.length} scored repos</div>
        <div class="sum-grade">Grade ${gradeFor(avg)}</div></div></div>
      <div class="sum-missed"><h4>Most-missed checks</h4><ol>${missed.map(m =>
        `<li><button type="button" class="linkish" data-gap-pick="${esc(m.key)}">${esc(m.label)}</button> <span class="muted">· missing in ${m.n} repos</span></li>`).join('')}</ol></div>`;
    ['repo-summary', 'dash-summary'].forEach(id => { document.getElementById(id).innerHTML = html; });
    document.querySelectorAll('[data-gap-pick]').forEach(b => b.addEventListener('click', () => {
      filterState.gap = b.dataset.gapPick; syncFilterInputs();
      if (activeView !== 'repos') switchView('repos'); else renderRepos();
    }));
    const counts = { A: 0, B: 0, C: 0, D: 0, F: 0, finished: 0 };
    const base = getFilteredRepos(true);  // what the other filters leave, before the grade pill is applied
    base.forEach(r => { if (r.isFinished) counts.finished++; else if (counts[r.grade] !== undefined) counts[r.grade]++; });
    const defs = [['all', `All · ${base.length}`], ['A', `Grade A · ${counts.A}`], ['B', `Grade B · ${counts.B}`],
      ['C', `Grade C · ${counts.C}`], ['D', `Grade D · ${counts.D}`], ['F', `Grade F · ${counts.F}`], ['finished', `Finished · ${counts.finished}`],
      ['ready', `Ready to lock? · ${base.filter(isReadyToFinish).length}`]];
    document.getElementById('grade-chips').innerHTML = defs.map(([k, t]) => {
      const hidden = filterState.hide.includes(k);
      const on = k === 'all' ? filterState.grade === 'all' && !filterState.hide.length : filterState.grade === k;
      const tip = k === 'all' ? 'Show everything' : hidden ? 'Hidden. Click to clear' : on ? 'Click again to hide these' : 'Click to show only these';
      return `<button type="button" class="gchip ${on ? 'active' : ''} ${hidden ? 'excluded' : ''}" title="${tip}" data-grade-chip="${k}">${t}</button>`;
    }).join('');
    const ready = base.filter(isReadyToFinish);
    if (filterState.grade === 'ready' && ready.length) {
      document.getElementById('grade-chips').insertAdjacentHTML('beforeend',
        `<button type="button" class="btn-primary" id="finish-all">Copy lock prompt for these ${ready.length}</button>`);
      document.getElementById('finish-all').onclick = () =>
        copyText(finishPrompt(ready), `Lock prompt for ${ready.length} repos copied. Paste it into your AI assistant.`);
    }
    document.querySelectorAll('[data-grade-chip]').forEach(b => b.addEventListener('click', () => {
      clickPill(b.dataset.gradeChip); syncFilterInputs(); renderRepos();
    }));
  }

  function renderRepos() {
    renderRepoSummary();
    const list = getFilteredRepos();
    const filtering = filterState.search || filterState.owner !== 'all' || filterState.vis !== 'all' || filterState.grade !== 'all' || filterState.hide.length || filterState.gap !== 'all' || filterState.lang !== 'all' || (filterState.has || 'all') !== 'all';
    document.getElementById('reset-filters').hidden = !filtering;
    document.getElementById('repos-count').textContent = `${list.length} of ${repos.length}`;

    const container = document.getElementById('repos-container');
    if (!list.length) {
      container.innerHTML = `<div class="panel empty-state">No repositories match the current filters.</div>`;
      return;
    }

    if (repoLayout === 'matrix') {
      const sortArrow = col => filterState.sort === col + '_asc' ? ' ▲' : filterState.sort === col + '_desc' ? ' ▼' : '';
      container.innerHTML = `<div class="table-wrap"><table>
        <thead>
          <tr>
            <th data-sort="name">Repository${sortArrow('name')}</th>
            <th data-sort="score">Score${sortArrow('score')}</th>
            <th class="center">Visibility</th>
            ${MATRIX_COLS.map(c => `<th class="center">${esc(c.short)}</th>`).join('')}
            <th class="center" data-sort="backlog">PR / Issues${sortArrow('backlog')}</th>
            <th data-sort="pushed">Last push${sortArrow('pushed')}</th>
          </tr>
        </thead>
        <tbody>
          ${list.map(r => {
            const gradePill = r.isFinished
              ? `<span class="pill pill-good" title="${esc(r.locked_reason || 'Finished')}">✓ ${esc(r.state_label || 'Finished')}</span>`
              : `<div class="score-cell">
                  <span class="grade-badge grade-${r.grade}">${r.grade}</span>
                  <div>
                    <div class="mono" style="font-weight:700;font-size:12.5px;">${r.score}</div>
                    <div class="score-mini"><span style="width:${r.score}%;background:${scoreColor(r.score)}"></span></div>
                  </div>
                </div>`;
            const backlogHtml = r.backlogCount
              ? `<span class="pill pill-info">${r.prs || 0} PR · ${r.fixList.filter(f => f.kind === 'open issue' && !f.done).length} iss</span>`
              : `<span style="color:var(--muted);font-size:12px;">0</span>`;
            return `<tr data-open-repo="${esc(r.full_name)}">
              <td>
                <div class="repo-cell-name">${esc(r.owner === PRIMARY_OWNER ? r.name : r.full_name)} <span class="pill pill-neutral" style="font-size:10px;">${esc(r.language)}</span>${r.type_label ? ` <span class="pill pill-outline" style="font-size:10px;">${esc(r.type_label)}</span>` : ''}</div>
                <div class="repo-cell-sub">${esc(r.description || 'No description')}</div>
              </td>
              <td>${gradePill}</td>
              <td class="center"><span class="pill ${r.visibility === 'public' ? 'pill-accent' : 'pill-outline'}">${esc(r.visibility)}</span></td>
              ${MATRIX_COLS.map(c => `<td class="center">${renderCheckIcon(r.checkByKey[c.key])}</td>`).join('')}
              <td class="center">${backlogHtml}</td>
              <td class="mono" style="font-size:12px;color:${r.daysAgo > STALE_DAYS ? 'var(--warn-ink)' : 'var(--muted)'};white-space:nowrap;">${relDate(r.pushed)}</td>
            </tr>`;
          }).join('')}
        </tbody>
      </table></div>`;

      container.querySelectorAll('th[data-sort]').forEach(th => {
        th.addEventListener('click', () => {
          const k = th.dataset.sort;
          const next = filterState.sort === k + '_asc' ? k + '_desc' : k + '_asc';
          filterState.sort = next;
          document.getElementById('sort-repos').value = next;
          renderRepos();
        });
      });
    } else {
      container.innerHTML = `<div class="cards-grid">${list.map(r => {
        const mark = c => c.passed === true ? '<span class="ck ck-pass">✓</span>'
          : c.passed === false ? '<span class="ck ck-fail">✗</span>' : '<span class="ck ck-na">–</span>';
        const checksHtml = r.isFinished
          ? `<div class="rc-finished">✓ Finished / locked: not scored</div>`
          : `<div class="rc-checklist">${r.checks.map(c =>
              `<div class="rc-check ${c.passed === false ? 'miss' : c.passed === null ? 'na' : ''}">${mark(c)}<span>${esc(c.label)}</span></div>`
            ).join('')}</div>`;
        const prs = r.fixList.filter(f => f.kind === 'pull request waiting').length;
        const iss = r.fixList.filter(f => f.kind === 'open issue').length;
        const chips = [
          r.facts.Jobs && r.facts.Jobs !== 'not checked' ? `<span class="rc-chip pill-neutral">Jobs: ${esc(r.facts.Jobs)}</span>` : '',
          isReadyToFinish(r) ? `<span class="rc-chip pill-good" title="Meets your definition of done but is not locked yet">Ready to lock?</span><button type="button" class="rc-finish" data-finish="${esc(r.full_name)}" title="Nothing is left to fix. This copies a prompt that asks your AI to lock the repo on GitHub, the last step">Copy lock prompt</button>` : '',
          prs ? `<span class="rc-chip pill-warn">${prs} pull request${prs > 1 ? 's' : ''}</span>` : '',
          iss ? `<span class="rc-chip pill-warn">${iss} open issue${iss > 1 ? 's' : ''}</span>` : '',
        ].join('');
        const todo = r.isFinished ? [] : r.fixList;
        const todoHtml = todo.length
          ? `<details class="rc-todo"><summary>${todo.length} to fix</summary><ul>${todo.map(f =>
              `<li>${esc(f.kind)}${f.detail ? ` <span class="muted">— ${esc(f.detail)}</span>` : ''} ${fixHtml(f)}</li>`).join('')}</ul></details>`
          : '';
        return `<article class="repo-card" data-open-repo="${esc(r.full_name)}">
          ${mediaHtml(r, 'rc-media')}
          <div class="rc-top">
            ${ringFor(r, 66, 7)}
            <div class="rc-title-wrap">
              <div class="rc-name">${esc(r.owner === PRIMARY_OWNER ? r.name : r.full_name)}</div>
              <div class="rc-owner">
                <span>${esc(r.visibility)}</span> · <span>${esc(r.language)}</span> · <span>pushed ${esc(r.pushed || 'never')}</span>
              </div>
            </div>
            ${r.isFinished ? `<span class="rc-grade grade-A" title="Finished" aria-label="Finished">✓</span>` : r.grade ? `<span class="rc-grade grade-${r.grade}">${r.grade}</span>` : ''}
          </div>
          ${packageBadge(r)}${finishedFlag(r)}
          <p class="rc-desc ${r.description ? '' : 'empty'}">${esc(r.description || 'No description provided')}</p>
          ${checksHtml}
          <div class="rc-checks">${chips}</div>
          ${audienceLine(r) ? `<div class="rc-audience" title="Stars, forks, downloads: all time. Cloners and visitors: different people or machines in the last 14 days.">${esc(audienceLine(r))}</div>` : ''}
          <div class="rc-foot">
            ${todoHtml || '<span>Nothing to fix</span>'}
          </div>
          ${demoUrl(r) ? `<a class="demo-btn rc-demo" href="${esc(demoUrl(r))}" target="_blank" rel="noopener"><span class="demo-label">▶ Live demo</span><span class="demo-url">${esc(shortUrl(demoUrl(r)))} ↗</span></a>` : ''}
        </article>`;
      }).join('')}</div>`;
    }

    container.querySelectorAll('[data-open-repo]').forEach(el => {
      el.addEventListener('click', () => openDrawer(el.dataset.openRepo));
    });
    // The Demo link sits inside a clickable card: follow the link without also opening the drawer.
    bindFixButtons(container);
    container.querySelectorAll('.rc-demo, .rc-todo').forEach(a => a.addEventListener('click', ev => ev.stopPropagation()));
    container.querySelectorAll('[data-finish]').forEach(b => b.addEventListener('click', ev => {
      ev.stopPropagation();   // the button sits inside a card that opens the drawer
      const r = repos.find(x => x.full_name === b.dataset.finish);
      if (r) copyText(finishPrompt([r]), `Lock prompt for ${r.name} copied. Paste it into your AI assistant.`);
    }));
  }

  // Fix planner. Step 1: tick the kinds of problem to fix. Step 2: one card per repo with that
  // problem, all ticked; untick any repo to leave it out. Then copy one prompt for the lot.
  // Nothing is written to GitHub: the prompt is for the person's own AI assistant.
  const plan = { step: 1, kinds: new Set(), skip: new Set(), vis: new Set(), who: new Set() };  // vis / who: ticked choices, empty = no filter. skip: "kind|repo" pairs unticked in step 2

  // One standard for every heading: sentence case, whatever wording the health check used.
  const upperFirst = s => s.charAt(0).toUpperCase() + s.slice(1);

  function planKinds() {
    const byKey = new Map();
    repos.forEach(r => {
      if (r.isFinished) return;
      if (plan.vis.size && !plan.vis.has(r.visibility)) return;   // any of Private / Public ticked; none = both
      // (the who filter below is applied per fix, since one repo can have fixes of every kind)
      r.fixList.forEach(f => {
        if (f.pri === 'backlog' || !f.fix || !f.fix.task) return;   // PRs and issues are work, not setup fixes
        if (plan.who.size && !plan.who.has(f.fix.who)) return;   // any of AI does it / AI drafts / You do it ticked; none = all
        const k = byKey.get(f.key) || { key: f.key, label: upperFirst((f.fix && f.fix.title) || f.kind.replace(/\s*\(.*\)$/, '')), what: f.fix.what, why: f.fix.why, who: f.fix.who, whoLabel: f.fix.who_label, entries: [] };
        k.entries.push({ repo: r, item: f });
        byKey.set(f.key, k);
      });
    });
    return [...byKey.values()].sort((a, b) => b.entries.length - a.entries.length || a.label.localeCompare(b.label));
  }

  // Two independent groups of toggles, shown in both steps. Tick any number in each group; a group with
  // nothing ticked does not filter. A repo/fix must match one tick in EACH group that has any:
  // e.g. Private + Public with "You do it" shows the "You do it" fixes of every repo.
  function toggleGroup(label, attr, options, chosen) {
    return `<div class="seg-ctrl" role="group" aria-label="${esc(label)}"><span class="seg-label">${esc(label)}</span>${options
      .map(([v, t]) => `<button type="button" class="seg-btn ${chosen.has(v) ? 'active' : ''}" aria-pressed="${chosen.has(v)}" ${attr}="${v}">${t}</button>`).join('')}</div>`;
  }
  function visSeg() {
    return toggleGroup('Repos:', 'data-vis', [['private', 'Private'], ['public', 'Public']], plan.vis);
  }
  // Who does the fix: lets a person see only what the copied prompt can really get done.
  function whoSeg() {
    return toggleGroup('Fixed by:', 'data-who', [['ai', 'AI does it'], ['draft', 'AI drafts, you apply'], ['you', 'You do it on GitHub']], plan.who);
  }
  function bindVis(box) {
    const flip = (set, v) => { if (set.has(v)) set.delete(v); else set.add(v); renderQueue(); };
    box.querySelectorAll('[data-who]').forEach(b => b.onclick = () => flip(plan.who, b.dataset.who));
    box.querySelectorAll('[data-vis]').forEach(b => b.onclick = () => flip(plan.vis, b.dataset.vis));
  }
  function visBadge(r) {
    return `<span class="pill ${r.visibility === 'public' ? 'pill-accent' : 'pill-outline'}">${esc(r.visibility)}</span>`;
  }

  function renderQueue() {
    const kinds = planKinds().filter(k => k.entries.length);
    [...plan.kinds].forEach(key => { if (!kinds.some(k => k.key === key)) plan.kinds.delete(key); });
    const total = kinds.reduce((n, k) => n + k.entries.length, 0);
    document.getElementById('queue-meta').textContent = `${kinds.length} kinds of problem · ${total} fixes`;
    const box = document.getElementById('queue-container');

    if (plan.step === 1 || !plan.kinds.size) {
      plan.step = 1;
      box.innerHTML = `<div class="panel plan-panel">
        <div class="plan-vis">${visSeg()} ${whoSeg()}</div>
        <div class="plan-actions">
          <strong>1. Which problems do you want fixed?</strong>
          <span><button type="button" class="linkish" id="plan-all">Select all</button> ·
          <button type="button" class="linkish" id="plan-none">Clear</button></span>
        </div>
        ${kinds.map(k => `<label class="plan-row">
          <input type="checkbox" data-kind="${esc(k.key)}" ${plan.kinds.has(k.key) ? 'checked' : ''}>
          <span class="plan-label">${esc(k.label)}${k.whoLabel ? ` <span class="who who-${esc(k.who)}">${esc(k.whoLabel)}</span>` : ''}${k.what ? `<span class="plan-explain">${esc(k.what)} <em>Why it matters:</em> ${esc(k.why)}</span>` : ''}</span>
          <span class="muted">${k.entries.length} repo${k.entries.length > 1 ? 's' : ''}</span>
        </label>`).join('') || '<div class="empty-state">Nothing to fix.</div>'}
        <div class="plan-foot"><button type="button" class="btn-primary" id="plan-next" ${plan.kinds.size ? '' : 'disabled'}>
          Review ${plan.kinds.size || ''} selected fix${plan.kinds.size === 1 ? '' : 'es'} →</button></div>
      </div>`;
      box.querySelectorAll('[data-kind]').forEach(cb => cb.addEventListener('change', () => {
        if (cb.checked) plan.kinds.add(cb.dataset.kind); else plan.kinds.delete(cb.dataset.kind);
        renderQueue();
      }));
      bindVis(box);
      document.getElementById('plan-all').onclick = () => { kinds.forEach(k => plan.kinds.add(k.key)); renderQueue(); };
      document.getElementById('plan-none').onclick = () => { plan.kinds.clear(); renderQueue(); };
      document.getElementById('plan-next').onclick = () => { plan.step = 2; plan.skip.clear(); renderQueue(); };
      return;
    }

    const chosen = kinds.filter(k => plan.kinds.has(k.key));
    const picked = () => chosen.flatMap(k => k.entries.filter(e => !plan.skip.has(k.key + '|' + e.repo.full_name)));
    const sections = chosen.map(k => `<div class="plan-section">
      <div class="plan-actions"><strong>${esc(k.label)}</strong>${k.who === 'you' ? ' <span class="who who-you">You do it on GitHub: not in the prompt, use the links</span>' : ''}
        <span><button type="button" class="linkish" data-all="${esc(k.key)}">All</button> ·
        <button type="button" class="linkish" data-none="${esc(k.key)}">None</button></span></div>
      <div class="plan-cards">${k.entries.map(e => {
        const id = k.key + '|' + e.repo.full_name;
        return `<label class="plan-card ${plan.skip.has(id) ? 'off' : ''}">
          <input type="checkbox" data-pick="${esc(id)}" ${plan.skip.has(id) ? '' : 'checked'}>
          ${svgRing(e.repo.score, 40, 5)}
          <span class="plan-card-main"><strong>${esc(e.repo.name)}</strong>
            <span class="muted">${esc(e.repo.owner)}${e.item.detail ? ' · ' + esc(e.item.detail) : ''}</span></span>
          ${k.who === 'you' && e.item.fix && e.item.fix.url ? `<a class="fix-link btn-ghost" href="${esc(e.item.fix.url)}" target="_blank" rel="noopener">${esc(e.item.fix.label || 'Open on GitHub')} ↗</a>` : ''}
          ${visBadge(e.repo)}
          ${e.repo.grade ? `<span class="grade-badge grade-${e.repo.grade}">${e.repo.grade}</span>` : ''}
        </label>`;
      }).join('')}</div></div>`).join('');
    box.innerHTML = `<div class="plan-bar">
        <button type="button" class="btn-ghost" id="plan-back">← Change fixes</button>
        ${visSeg()}${whoSeg()}
        <span id="plan-count"></span>
        <button type="button" class="btn-primary" id="plan-copy">Copy AI prompt</button>
      </div>
      <p class="page-sub">2. All repos are ticked. Untick any repo you don't want this fix applied to.</p>${sections}`;
    const refresh = () => {
      const n = picked();
      const prompted = n.filter(e => e.item.fix.who !== 'you');
      const yours = n.length - prompted.length;
      document.getElementById('plan-count').textContent =
        `${prompted.length} fix${prompted.length === 1 ? '' : 'es'} in the prompt` + (yours ? ` · ${yours} for you to do on GitHub` : '');
      document.getElementById('plan-copy').disabled = prompted.length === 0;
    };
    refresh();
    box.querySelectorAll('[data-pick]').forEach(cb => cb.addEventListener('change', () => {
      if (cb.checked) plan.skip.delete(cb.dataset.pick); else plan.skip.add(cb.dataset.pick);
      cb.closest('.plan-card').classList.toggle('off', !cb.checked);
      refresh();
    }));
    const setAll = (key, on) => { chosen.find(k => k.key === key).entries.forEach(e => {
      const id = key + '|' + e.repo.full_name; if (on) plan.skip.delete(id); else plan.skip.add(id); }); renderQueue(); };
    box.querySelectorAll('[data-all]').forEach(b => b.onclick = () => setAll(b.dataset.all, true));
    box.querySelectorAll('[data-none]').forEach(b => b.onclick = () => setAll(b.dataset.none, false));
    bindVis(box);
    bindFixButtons(box);
    document.getElementById('plan-back').onclick = () => { plan.step = 1; renderQueue(); };
    document.getElementById('plan-copy').onclick = () => {
      const n = picked().filter(e => e.item.fix.who !== 'you');
      copyText(bulkPrompt(n), `Prompt for ${n.length} fixes copied. Paste it into your AI assistant.`);
    };
  }

  // Audience view: rank every repo by one measure. Totals first, then the ranked list.
  const AUDIENCE_METRICS = [
    { key: 'clones_unique', label: 'Cloners', note: 'last 14 days, different people or machines' },
    { key: 'views_unique', label: 'Visitors', note: 'last 14 days, different people' },
    { key: 'downloads', label: 'Downloads', note: 'files attached to Releases, all time' },
    { key: 'forks', label: 'Forks', note: 'all time' },
    { key: 'stars', label: 'Stars', note: 'all time' },
  ];
  let passSort = { key: 'pct', dir: 'asc' };  // pass-rate table: click a column name to sort by it
  let audienceMetric = 'clones_unique';

  function renderAudience() {
    const val = (r, k) => (r.audience || {})[k];
    document.getElementById('aud-totals').innerHTML = AUDIENCE_METRICS.map(m => {
      const known = repos.filter(r => val(r, m.key) !== null && val(r, m.key) !== undefined);
      const total = known.reduce((n, r) => n + val(r, m.key), 0);
      return `<div class="kpi"><div class="kpi-label">${esc(m.label)}</div><div class="kpi-val">${total}</div>
        <div class="kpi-foot">${esc(m.note)}${m.key.endsWith('unique') ? ' (a person on several repos counts once per repo)' : ''}</div></div>`;
    }).join('');
    const bar = document.getElementById('aud-metrics');
    bar.innerHTML = AUDIENCE_METRICS.map(m =>
      `<button type="button" class="seg-btn ${m.key === audienceMetric ? 'active' : ''}" data-metric="${m.key}">${esc(m.label)}</button>`).join('');
    bar.querySelectorAll('[data-metric]').forEach(b => b.onclick = () => { audienceMetric = b.dataset.metric; renderAudience(); });

    const m = AUDIENCE_METRICS.find(x => x.key === audienceMetric);
    const ranked = repos.filter(r => (val(r, m.key) || 0) > 0).sort((a, b) => (val(b, m.key) ?? -1) - (val(a, m.key) ?? -1) || a.name.localeCompare(b.name));
    const max = Math.max(1, ...ranked.map(r => val(r, m.key) || 0));
    let rank = 0;
    const none = ranked.length ? '' : '<p class="explain">No repo has any yet.</p>';
    document.getElementById('aud-list').innerHTML = `
      <div class="panel-head"><div><h2 class="panel-title">Ranked by ${esc(m.label.toLowerCase())}</h2>
        <span class="panel-meta">${esc(m.note)}. Click a repo for its details.</span></div></div>
      ${none}<div class="aud-head"><span></span><span>Completion score · Repo</span><span></span><span class="r">${esc(m.label)}</span></div><div class="aud-rows">${ranked.map(r => {
        const v = val(r, m.key);
        const has = v !== null && v !== undefined;
        if (has && v > 0) rank++;
        const w = has ? Math.round(((v || 0) / max) * 100) : 0;
        return `<button type="button" class="aud-row ${has && v > 0 ? '' : 'zero'}" data-open-repo="${esc(r.full_name)}">
          <span class="aud-rank">${has && v > 0 ? rank : '–'}</span>
          <span class="aud-name"><span class="aud-ring" title="Completion score: how finished this repo is">${ringFor(r, 34, 4)}</span>${esc(r.owner === PRIMARY_OWNER ? r.name : r.full_name)} <span class="pill ${r.visibility === 'public' ? 'pill-accent' : 'pill-outline'}">${esc(r.visibility)}</span></span>
          <span class="aud-bar"><span style="width:${w}%"></span></span>
          <span class="aud-val mono">${has ? v : '?'}</span>
        </button>`;
      }).join('')}</div>`;
    document.querySelectorAll('#aud-list [data-open-repo]').forEach(el => el.addEventListener('click', () => openDrawer(el.dataset.openRepo)));
  }

  // Insights View
  function renderInsights() {
    const scored = repos.filter(r => r.score !== null);

    // Scatter plot: X = days since push (capped log-ish scale), Y = health score (0-100)
    const W = 640, H = 300, padL = 44, padR = 20, padT = 20, padB = 42;
    const maxDays = Math.max(200, ...scored.map(r => Math.min(r.daysAgo, 400)));
    const xOf = d => {
      const clamped = Math.min(d, 400);
      return padL + (Math.sqrt(clamped) / Math.sqrt(maxDays)) * (W - padL - padR);
    };
    const yOf = s => padT + (1 - s / 100) * (H - padT - padB);
    const ticksX = [0, 7, 30, 90, 180, 365];
    const ticksY = [0, 25, 50, 75, 100];

    const dots = scored.map(r => {
      const cx = xOf(r.daysAgo);
      const cy = yOf(r.score);
      const rad = Math.min(10, 5 + Math.sqrt(r.backlogCount));
      const fill = r.visibility === 'public' ? 'var(--accent)' : 'var(--muted)';
      return `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${rad.toFixed(1)}"
        fill="${fill}" fill-opacity="0.78" stroke="var(--surface)" stroke-width="1.5"
        style="cursor:pointer;"
        data-open-repo="${esc(r.full_name)}"
        data-tip="${esc(r.name)} · Score ${r.score} (${r.grade}) · ${relDate(r.pushed)} · ${r.visibility}" />`;
    }).join('');

    document.getElementById('scatter-chart').innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;">
        ${ticksY.map(t => `<line x1="${padL}" y1="${yOf(t)}" x2="${W-padR}" y2="${yOf(t)}" stroke="var(--border)" stroke-dasharray="3 3"/>
          <text x="${padL-8}" y="${yOf(t)}" text-anchor="end" dominant-baseline="central" font-size="11" fill="var(--muted)">${t}</text>`).join('')}
        ${ticksX.map(t => `<line x1="${xOf(t)}" y1="${padT}" x2="${xOf(t)}" y2="${H-padB}" stroke="var(--border)" opacity="0.45"/>
          <text x="${xOf(t)}" y="${H-padB+16}" text-anchor="middle" font-size="11" fill="var(--muted)">${t === 0 ? 'today' : t + 'd'}</text>`).join('')}
        <text x="${(padL + W - padR)/2}" y="${H-8}" text-anchor="middle" font-size="11" fill="var(--muted)">Days since last push (sqrt scale, capped at 400d+)</text>
        <line x1="${xOf(STALE_DAYS)}" y1="${padT}" x2="${xOf(STALE_DAYS)}" y2="${H-padB}" stroke="var(--warn)" stroke-dasharray="4 4"/>
        <text x="${xOf(STALE_DAYS)+4}" y="${padT+12}" font-size="10" fill="var(--warn-ink)">${STALE_DAYS}d stale</text>
        ${dots}
      </svg>`;

    const tip = document.getElementById('svg-tooltip');
    document.querySelectorAll('#scatter-chart circle[data-tip]').forEach(c => {
      c.addEventListener('mouseenter', e => {
        tip.textContent = c.dataset.tip;
        tip.classList.add('show');
      });
      c.addEventListener('mousemove', e => {
        tip.style.left = Math.min(window.innerWidth - 250, e.clientX + 12) + 'px';
        tip.style.top = (e.clientY - 34) + 'px';
      });
      c.addEventListener('mouseleave', () => tip.classList.remove('show'));
      c.addEventListener('click', () => openDrawer(c.dataset.openRepo));
    });

    // Language breakdown bars
    const langs = {};
    scored.forEach(r => {
      langs[r.language] = langs[r.language] || [];
      langs[r.language].push(r.score);
    });
    const langRows = Object.entries(langs)
      .map(([lang, scores]) => ({ lang, count: scores.length, avg: Math.round(scores.reduce((a, b) => a + b, 0) / scores.length) }))
      .sort((a, b) => b.count - a.count);

    document.getElementById('lang-bars').innerHTML = langRows.map(l => `
      <div class="bar-row" role="button" tabindex="0" data-lang-jump="${esc(l.lang)}" title="Show the ${esc(l.lang)} repos">
        <span class="bar-name">${esc(l.lang)} <span style="color:var(--muted);font-size:11.5px;">(${l.count})</span></span>
        <span class="bar-track"><span class="bar-fill" style="width:${l.avg}%;background:${scoreColor(l.avg)}"></span></span>
        <span class="bar-val">${l.avg}</span>
      </div>
    `).join('');

    document.querySelectorAll('#lang-bars [data-lang-jump]').forEach(el => {
      const go = () => {
        filterState = { ...filterState, search: '', owner: 'all', vis: 'all', grade: 'all', hide: [], gap: 'all', lang: el.dataset.langJump };
        syncFilterInputs();
        switchView('repos');
      };
      el.addEventListener('click', go);
      el.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
    });

    // Pass rate matrix across all checks
    const rows = CHECK_MAP.map(cm => {
      const app = repos.filter(r => !r.isFinished && r.checkByKey[cm.key].passed !== null);
      const pass = app.filter(r => r.checkByKey[cm.key].passed === true).length;
      const pct = app.length ? Math.round((pass / app.length) * 100) : null;
      return { label: cm.label, weight: CHECK_WEIGHTS[cm.key], pass, app: app.length, pct };
    }).filter(r => r.app > 0);
    rows.forEach(r => { r.missing = r.app - r.pass; });
    const sk = passSort.key, sd = passSort.dir === 'asc' ? 1 : -1;
    rows.sort((a, b) => (typeof a[sk] === 'string' ? a[sk].localeCompare(b[sk]) : a[sk] - b[sk]) * sd || a.label.localeCompare(b.label));
    const th = (key, label, cls) => `<th class="${cls} sortable" data-pass-sort="${key}" tabindex="0" role="button" title="Sort by ${label}">${label}${passSort.key === key ? (passSort.dir === 'asc' ? ' ▲' : ' ▼') : ''}</th>`;

    document.getElementById('passrate-table').innerHTML = `<table style="min-width:540px;">
      <thead>
        <tr>${th('label', 'Check', '')}${th('weight', 'Weight', 'center')}${th('pct', 'Pass rate', '')}${th('pass', 'Passing', 'center')}${th('missing', 'Missing', 'center')}</tr>
      </thead>
      <tbody>
        ${rows.map(r => `<tr>
          <td style="font-weight:600;">${esc(r.label)}</td>
          <td class="center mono">${r.weight} pts</td>
          <td style="width:40%;">
            <div style="display:flex;align-items:center;gap:10px;">
              <div class="bar-track" style="flex:1;"><div class="bar-fill" style="width:${r.pct}%;background:${scoreColor(r.pct)}"></div></div>
              <span class="mono" style="font-weight:700;width:40px;text-align:right;">${r.pct}%</span>
            </div>
          </td>
          <td class="center mono" style="color:var(--good-ink);font-weight:600;">${r.pass}</td>
          <td class="center mono" style="color:${r.app - r.pass > 0 ? 'var(--bad-ink)' : 'var(--muted)'};font-weight:600;">${r.app - r.pass}</td>
        </tr>`).join('')}
      </tbody>
    </table>`;
    document.querySelectorAll('#passrate-table [data-pass-sort]').forEach(h => {
      const go = () => {
        const k = h.dataset.passSort;
        passSort = { key: k, dir: passSort.key === k && passSort.dir === 'asc' ? 'desc' : 'asc' };
        renderInsights();
      };
      h.addEventListener('click', go);
      h.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
    });
  }

  // Drawer
  function openDrawer(fullName) {
    openRepoName = fullName;
    renderDrawerContent(fullName);
    document.getElementById('drawer').classList.add('open');
    document.getElementById('drawer').setAttribute('aria-hidden', 'false');
    document.getElementById('drawer-backdrop').classList.add('open');
  }

  function closeDrawer() {
    openRepoName = null;
    document.getElementById('drawer').classList.remove('open');
    document.getElementById('drawer').setAttribute('aria-hidden', 'true');
    document.getElementById('drawer-backdrop').classList.remove('open');
  }

  function renderDrawerContent(fullName) {
    const r = repos.find(x => x.full_name === fullName);
    if (!r) return;

    document.getElementById('drawer-head').innerHTML = `
      ${ringFor(r, 88, 9)}
      <div style="flex:1;min-width:0;">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <h3 style="margin:0;font-size:18px;letter-spacing:-0.02em;">${esc(r.name)}</h3>
          <span class="pill ${r.visibility === 'public' ? 'pill-accent' : 'pill-outline'}">${esc(r.visibility)}</span>
          ${r.isFinished ? '<span class="pill pill-good">Finished</span>' : ''}
        </div>
        <div style="font-size:12.5px;color:var(--muted);margin-top:2px;">${esc(r.full_name)} · ${esc(r.language)} · Last push ${esc(r.pushed || 'never')} (${relDate(r.pushed)})</div>
      </div>
      <button class="icon-btn" id="drawer-close" type="button" aria-label="Close drawer">✕</button>
    `;

    const setupItems = r.fixList.filter(f => f.pri !== 'backlog');
    const backlogItems = r.fixList.filter(f => f.pri === 'backlog');

    const checklistHtml = (items, emptyText) => items.length
      ? items.map(f => `<div class="queue-row ${f.done ? 'done' : ''}" style="padding:8px 10px;border:1px solid var(--border);border-radius:8px;margin-bottom:6px;">
          <div class="queue-main">
            <span style="font-weight:600;">${esc(f.kind)}</span>
            ${f.detail ? `<span class="queue-detail">— ${esc(f.detail)}</span>` : ''}
          </div>
          ${fixHtml(f)}
        </div>`).join('')
      : `<div style="font-size:13px;color:var(--muted);">${esc(emptyText)}</div>`;

    const demo = demoUrl(r);
    document.getElementById('drawer-body').innerHTML = `
      ${mediaHtml(r, 'drawer-media')}
      ${demo
        ? `<a class="demo-btn" href="${esc(demo)}" target="_blank" rel="noopener"><span class="demo-label">▶ Live demo</span><span class="demo-url">${esc(shortUrl(demo))} ↗</span></a>`
        : `<div class="demo-none">No live demo or website published for this repo.</div>`}
      ${r.description ? `<p style="margin:0;color:var(--ink-2);font-size:13.5px;">${esc(r.description)}</p>` : ''}
      ${r.locked_reason ? `<div class="pill pill-good" style="align-self:flex-start;padding:6px 10px;">${esc(r.locked_reason)}</div>` : ''}

      <div class="drawer-section">
        <h4>Repository metadata</h4>
        <div class="meta-grid">
          <div class="meta-cell"><div class="meta-k">License</div><div class="meta-v">${esc(r.facts.License || 'missing')}</div></div>
          <div class="meta-cell"><div class="meta-k">Branches</div><div class="meta-v mono">${r.branches ?? 'not checked'}</div></div>
          <div class="meta-cell"><div class="meta-k">Jobs</div><div class="meta-v">${esc(r.facts.Jobs || 'not checked')}</div></div>
          <div class="meta-cell"><div class="meta-k">AI tools detected</div><div class="meta-v">${esc(r.facts['AI help'] || 'none seen')}</div></div>
          <div class="meta-cell"><div class="meta-k">Branch protection</div><div class="meta-v">${esc(r.facts.Protected || 'unknown')}</div></div>
        </div>
      </div>

      <div class="drawer-section">
        <h4>Who is using it</h4>
        <div class="meta-grid">
          <div class="meta-cell"><div class="meta-k">Stars (all time)</div><div class="meta-v mono">${(r.audience || {}).stars ?? 0}</div></div>
          <div class="meta-cell"><div class="meta-k">Forks (all time)</div><div class="meta-v mono">${(r.audience || {}).forks ?? 0}</div></div>
          <div class="meta-cell"><div class="meta-k">Unique cloners, last 14 days</div><div class="meta-v mono">${esc(uniq((r.audience || {}).clones_unique))}</div></div>
          <div class="meta-cell"><div class="meta-k">Unique visitors, last 14 days</div><div class="meta-v mono">${esc(uniq((r.audience || {}).views_unique))}</div></div>
          <div class="meta-cell"><div class="meta-k">Release downloads (all time)</div><div class="meta-v mono">${(r.audience || {}).downloads ?? '?'}</div></div>
        </div>
        <p class="explain">Unique cloners are different people or machines that copied the repo with <code>git clone</code>; unique visitors are different people who opened its pages on GitHub. Cloners include your own computers and automated tools. Downloads count only files attached to a Release. "?" means GitHub only shows this to people with push access to the repo.</p>
      </div>

      ${(r.done || []).length ? `<div class="drawer-section">
        <h4>Ready to lock? ${r.ready_to_lock ? '<span class="who who-ai">yes</span>' : ''}</h4>
        <p class="explain">Your definition of done. A repo is ready to lock when every item below is green or does not apply.</p>
        ${r.done.map(i => `<div class="weight-row"><span style="color:var(--ink-2);font-weight:500;">${esc(i.label)}</span><span></span>
          <span class="mono" style="text-align:right;font-size:12px;font-weight:600;color:${i.result === 'fail' ? 'var(--bad-ink)' : i.result === 'pass' ? 'var(--good-ink)' : 'var(--muted)'};">${i.result === 'pass' ? '✓' : i.result === 'fail' ? '✕ ' + esc(i.note) : 'n/a'}</span></div>`).join('')}
      </div>` : ''}

      <div class="drawer-section">
        <h4>How this score was worked out</h4>
        <p class="explain">${r.possible
          ? `Score ${r.score} = <strong>${r.earned}</strong> points earned out of <strong>${r.possible}</strong> possible. Each row below is one check: <span style="color:var(--good-ink);font-weight:600;">green</span> means the points were earned, <span style="color:var(--bad-ink);font-weight:600;">red</span> means they were missed, and <span style="color:var(--muted);font-weight:600;">n/a</span> means the check doesn't apply to this repo, so it isn't counted for or against it.`
          : 'This repo is not scored (it is finished or archived).'}</p>
        ${r.checks.map(c => {
          const fill = c.passed === true ? 'var(--good)' : c.passed === false ? 'var(--bad)' : 'var(--border-strong)';
          const w = c.passed === true ? 100 : 0;
          const label = c.passed === true ? `+${c.weight} pts` : c.passed === false ? `0 of ${c.weight}` : ((r.waived || {})[c.key] ? 'waived' : 'n/a');
          return `<div class="weight-row">
            <span style="color:var(--ink-2);font-weight:500;">${esc(c.label)}</span>
            <span class="weight-bar"><span class="weight-fill" style="width:${w}%;background:${fill};"></span></span>
            <span class="mono" style="text-align:right;font-size:12px;color:${c.passed === false ? 'var(--bad-ink)' : c.passed === true ? 'var(--good-ink)' : 'var(--muted)'};font-weight:600;">${label}</span>
          </div>`;
        }).join('')}
        ${Object.entries(r.waived || {}).map(([key, why]) => `<p class="explain"><strong>${esc((CHECK_MAP.find(c => c.key === key) || { label: key }).label)} waived:</strong> ${esc(why)}</p>`).join('')}
      </div>

      <div class="drawer-section">
        <h4>Things to fix (${setupItems.length})</h4>
        ${checklistHtml(setupItems, 'Nothing to fix. All setup checks pass.')}
      </div>

      <div class="drawer-section">
        <h4>Open pull requests &amp; issues (${backlogItems.length})</h4>
        <p class="explain">Work in progress. These are listed but don't lower the score.</p>
        ${checklistHtml(backlogItems, 'No open pull requests or issues.')}
      </div>
    `;

    document.getElementById('drawer-foot').innerHTML = `
      <button class="btn-ghost" id="drawer-back-btn" type="button">← Back to list</button>
      <a class="btn-primary" href="${esc(r.url)}" target="_blank" rel="noopener">Open on ${esc(r.platform === 'gitlab' ? 'GitLab' : 'GitHub')} ↗</a>
    `;
    document.getElementById('drawer-back-btn').addEventListener('click', closeDrawer);
    bindFixButtons(document.getElementById('drawer-body'));
    document.getElementById('drawer-close').addEventListener('click', closeDrawer);
  }

  // Command Palette
  let cmdIdx = 0;
  let cmdMatches = [];
  function openCmd() {
    document.getElementById('cmd-backdrop').classList.add('open');
    const inp = document.getElementById('cmd-input');
    inp.value = '';
    cmdIdx = 0;
    renderCmdResults();
    setTimeout(() => inp.focus(), 10);
  }
  function closeCmd() {
    document.getElementById('cmd-backdrop').classList.remove('open');
  }
  function renderCmdResults() {
    const q = document.getElementById('cmd-input').value.trim().toLowerCase();
    cmdMatches = repos.filter(r => !q || r.searchBlob.includes(q)).slice(0, 12);
    if (cmdIdx >= cmdMatches.length) cmdIdx = 0;
    document.getElementById('cmd-results').innerHTML = cmdMatches.map((r, i) => `
      <button type="button" class="cmd-item ${i === cmdIdx ? 'active' : ''}" data-cmd-repo="${esc(r.full_name)}">
        <span class="grade-badge grade-${r.grade || 'N'}" style="width:24px;height:24px;font-size:11px;">${r.grade || '✓'}</span>
        <div style="flex:1;min-width:0;">
          <div style="font-weight:600;font-size:13.5px;">${esc(r.full_name)}</div>
          <div style="font-size:11.5px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(r.description || r.language)}</div>
        </div>
        <span class="mono" style="font-size:12px;color:var(--muted);">${r.score ?? 'done'}</span>
      </button>
    `).join('') || '<div class="empty-state" style="padding:20px;">No matching repositories.</div>';
    document.querySelectorAll('[data-cmd-repo]').forEach(btn => {
      btn.addEventListener('click', () => { closeCmd(); openDrawer(btn.dataset.cmdRepo); });
    });
  }

  // CSV Export
  function exportCsv() {
    const list = getFilteredRepos();
    const header = ['Full Name', 'Owner', 'Visibility', 'Language', 'Score', 'Grade', 'Setup Gaps', 'Backlog PR/Issues', 'Last Push', 'License', 'URL'];
    const lines = [header.join(',')];
    const q = v => '"' + String(v ?? '').replace(/"/g, '""') + '"';
    list.forEach(r => {
      lines.push([
        q(r.full_name), q(r.owner), q(r.visibility), q(r.language),
        r.score ?? '', q(r.isFinished ? 'Finished' : r.grade),
        r.setupGapsCount, r.backlogCount, q(r.pushed), q(r.facts.License || ''), q(r.url)
      ].join(','));
    });
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `repo-healthcheck-${GENERATED}.csv`;
    a.click();
    URL.revokeObjectURL(url);
    toast(`Exported ${list.length} repos to CSV`);
  }

  // Bind global events
  document.querySelectorAll('.nav-tab').forEach(btn => {
    btn.addEventListener('click', () => switchView(btn.dataset.view));
  });
  document.getElementById('see-worst').addEventListener('click', () => {
    filterState = { ...filterState, hide: [], grade: 'all', gap: 'all', sort: 'score_asc' };
    syncFilterInputs();
    switchView('repos');
  });
  document.getElementById('see-quickwins').addEventListener('click', () => {
    filterState = { ...filterState, hide: [], grade: 'B', gap: 'all', sort: 'score_desc' };
    syncFilterInputs();
    switchView('repos');
  });

  document.getElementById('mode-matrix').addEventListener('click', () => {
    repoLayout = 'matrix';
    document.getElementById('mode-matrix').classList.add('active');
    document.getElementById('mode-cards').classList.remove('active');
    renderRepos();
  });
  document.getElementById('mode-cards').addEventListener('click', () => {
    repoLayout = 'cards';
    document.getElementById('mode-cards').classList.add('active');
    document.getElementById('mode-matrix').classList.remove('active');
    renderRepos();
  });

  document.getElementById('repo-search').addEventListener('input', e => { filterState.search = e.target.value; renderRepos(); });
  document.getElementById('filter-owner').addEventListener('change', e => { filterState.owner = e.target.value; renderRepos(); });
  document.getElementById('filter-vis').addEventListener('change', e => { filterState.vis = e.target.value; renderRepos(); });
  document.getElementById('filter-grade').addEventListener('change', e => { filterState.grade = e.target.value; filterState.hide = []; renderRepos(); });
  document.getElementById('filter-lang').addEventListener('change', e => { filterState.lang = e.target.value; renderRepos(); });
  document.getElementById('filter-has').addEventListener('change', e => { filterState.has = e.target.value; renderRepos(); });
  document.getElementById('filter-gap').addEventListener('change', e => { filterState.gap = e.target.value; renderRepos(); });
  document.getElementById('sort-repos').addEventListener('change', e => { filterState.sort = e.target.value; renderRepos(); });
  document.getElementById('reset-filters').addEventListener('click', () => {
    filterState = { search: '', owner: 'all', vis: 'all', grade: 'all', gap: 'all', lang: 'all', has: 'all', hide: [], sort: 'score_asc' };
    syncFilterInputs();
    renderRepos();
    toast('Filters cleared');
  });

  if (themeSelect) {
    themeSelect.addEventListener('change', () => {
      setTheme(themeSelect.value);
      toast(`Theme: ${themeSelect.options[themeSelect.selectedIndex].text}`);
    });
  }
  document.getElementById('export-csv').addEventListener('click', exportCsv);
  document.getElementById('drawer-backdrop').addEventListener('click', closeDrawer);
  document.getElementById('open-cmd').addEventListener('click', openCmd);
  document.getElementById('cmd-backdrop').addEventListener('click', e => { if (e.target.id === 'cmd-backdrop') closeCmd(); });
  document.getElementById('cmd-input').addEventListener('input', () => { cmdIdx = 0; renderCmdResults(); });
  document.getElementById('cmd-input').addEventListener('keydown', e => {
    if (e.key === 'ArrowDown') { e.preventDefault(); cmdIdx = (cmdIdx + 1) % Math.max(1, cmdMatches.length); renderCmdResults(); }
    if (e.key === 'ArrowUp') { e.preventDefault(); cmdIdx = (cmdIdx - 1 + Math.max(1, cmdMatches.length)) % Math.max(1, cmdMatches.length); renderCmdResults(); }
    if (e.key === 'Enter' && cmdMatches[cmdIdx]) { closeCmd(); openDrawer(cmdMatches[cmdIdx].full_name); }
  });

  document.addEventListener('keydown', e => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openCmd(); }
    if (e.key === 'Escape') { closeCmd(); closeDrawer(); }
    if (e.key === '/' && document.activeElement.tagName !== 'INPUT' && document.activeElement.tagName !== 'SELECT') {
      e.preventDefault();
      openCmd();
    }
  });

  // "Checks" menu: tick the optional checks you want counted. Reloads so every number follows.
  const checksPanel = document.getElementById('checks-panel');
  if (checksPanel) {
    const names = Object.fromEntries(CHECK_MAP.map(c => [c.key, c.label]));
    checksPanel.innerHTML = `<p class="muted">Always counted: README, license, tests, CI and the other core checks.
      Tick any of these to count them too (off by default, saved in this browser).</p>` +
      OPTIONAL_CHECKS.map(k => `<label class="check-opt"><input type="checkbox" data-opt="${esc(k)}"
        ${ENABLED_OPTIONAL.has(k) ? 'checked' : ''}> ${esc(names[k] || k)} <span class="muted">(+${CHECK_WEIGHTS[k]} points)</span></label>`).join('');
    checksPanel.querySelectorAll('[data-opt]').forEach(cb => cb.addEventListener('change', () => {
      if (cb.checked) ENABLED_OPTIONAL.add(cb.dataset.opt); else ENABLED_OPTIONAL.delete(cb.dataset.opt);
      try { localStorage.setItem(STORE_OPTIONAL, JSON.stringify([...ENABLED_OPTIONAL])); } catch (e) {}
      location.reload();
    }));
  }

  // Boot
  if (new URLSearchParams(location.search).get('from') === 'deck') {
    const back = document.getElementById('back-link');
    back.hidden = false;
    back.addEventListener('click', () => history.back());
  }
  if (RAW.banner) { const b = document.getElementById('sample-banner'); b.textContent = RAW.banner; b.hidden = false; }
  populateFilterOptions();
  updateHeaderBadges();
  switchView('repos');
})();
