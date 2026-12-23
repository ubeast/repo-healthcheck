"""``repo-healthcheck`` CLI: consolidate your GitHub (and optionally GitLab) repos into one health-check view."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from repo_healthcheck import (
    cache,
    demo_data,
    done,
    github_api,
    gitlab_api,
    health,
    render_dashboard,
    render_html,
    render_portfolio,
    render_terminal,
    settings,
)
from repo_healthcheck.images import local_image

app = typer.Typer(add_completion=False, no_args_is_help=False)
DEMO_BANNER = "Sample data: every repo on this page is invented. Real repos, private ones included, are never part of this demo."
_err = Console(stderr=True)


@app.callback(invoke_without_command=True)
def report(
    owner: Annotated[
        str | None,
        typer.Option(help="Only this user/org's public repos, instead of everything the token can see."),
    ] = None,
    token_env: Annotated[
        str, typer.Option(help="Env var holding the GitHub token, checked before `gh auth token`.")
    ] = "GITHUB_TOKEN",
    stale_days: Annotated[
        int, typer.Option(help="Flag repos with no push in this many days as stale.")
    ] = health.DEFAULT_STALE_DAYS,
    gitlab: Annotated[
        bool, typer.Option("--gitlab", help="Also fetch GitLab projects, alongside GitHub.")
    ] = False,
    gitlab_owner: Annotated[
        str | None,
        typer.Option(help="Only this GitLab user's public projects, instead of everything the token can see."),
    ] = None,
    gitlab_url: Annotated[
        str, typer.Option(help="GitLab base URL, for self-managed instances.")
    ] = gitlab_api.GITLAB_DEFAULT_URL,
    gitlab_token_env: Annotated[
        str, typer.Option(help="Env var holding the GitLab token.")
    ] = "GITLAB_TOKEN",
    html: Annotated[
        Path | None, typer.Option(help="Also write a plain static HTML report to this path.")
    ] = None,
    dashboard: Annotated[
        Path | None,
        typer.Option(help="Also write an interactive HTML dashboard to this path (filter + multi-column sort)."),
    ] = None,
    portfolio: Annotated[
        Path | None,
        typer.Option(help="Also write the portfolio dashboard: overview, repos, fix queue and insights, with scores."),
    ] = None,
    images: Annotated[
        Path | None,
        typer.Option(help="Folder of your own card pictures, named <repo name>.png/.jpg/.gif; these win."),
    ] = None,
    no_cache: Annotated[
        bool, typer.Option("--no-cache", help="Neither read nor write the local cache; ask GitHub for everything.")
    ] = False,
    refresh_cache: Annotated[
        bool,
        typer.Option("--refresh-cache", help="Ignore saved answers this run and save fresh ones."),
    ] = False,
    settings_file: Annotated[
        Path,
        typer.Option("--settings", help="TOML file of check exceptions and repo kinds (see repo-healthcheck.example.toml)."),
    ] = settings.DEFAULT_PATH,
    demo: Annotated[
        Path | None,
        typer.Option(help="Write the page from invented sample repos to this path and stop. No network, no real repos."),
    ] = None,
    public_only: Annotated[
        bool, typer.Option("--public-only", help="Leave private repos out entirely (they are never even looked up).")
    ] = False,
    also_show: Annotated[
        list[str], typer.Option("--also-show", help="With --public-only: keep this private repo (owner/name). Repeatable.")
    ] = [],  # noqa: B006 -- typer reads the default, never mutates it
    invented_private: Annotated[
        bool, typer.Option("--invented-private", help="Add invented private repos, to show how private repos look.")
    ] = False,
    name_prefix: Annotated[
        str, typer.Option("--name-prefix", help="For a published page: put this before every repo name, unlink real repos.")
    ] = "",
    quiet: Annotated[bool, typer.Option("--quiet", "-q", help="Suppress fetch progress on stderr.")] = False,
) -> None:
    """Fetch every repo you can see and print a health-check table, worst first."""
    if demo is not None:
        sample = health.check_all(demo_data.sample_repos(date.today()), stale_days=stale_days)
        demo.write_bytes(
            render_portfolio.render(render_portfolio.drop_waived(sample), stale_days=stale_days, banner=DEMO_BANNER).encode()
        )
        _err.print(f"[dim]wrote {demo} (sample data only)[/dim]")
        return

    token = github_api.resolve_token(token_env)
    if not token and not owner:
        _err.print(
            "[red]error:[/red] no GitHub token found -- set GITHUB_TOKEN or run `gh auth login`"
        )
        raise typer.Exit(1)

    repo_cache = cache.RepoCache(enabled=not no_cache, refresh=refresh_cache)
    progress = None if quiet else (lambda msg: _err.print(f"[dim]{msg}[/dim]"))
    try:
        repos = github_api.fetch_repos(
            token=token, owner=owner, progress=progress, cache=repo_cache, public_only=public_only,
            also_show=frozenset(x.lower() for x in also_show),
        )
    except github_api.ApiError as exc:
        _err.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(1) from exc

    if progress and repo_cache.hits:
        progress(f"{repo_cache.hits} of {repo_cache.hits + repo_cache.misses} GitHub repos came from the cache")

    if gitlab:
        gl_token = gitlab_api.resolve_token(gitlab_token_env)
        if not gl_token and not gitlab_owner:
            _err.print(
                "[red]error:[/red] no GitLab token found -- set GITLAB_TOKEN or pass --gitlab-owner"
            )
            raise typer.Exit(1)
        try:
            repos += gitlab_api.fetch_repos(
                token=gl_token, owner=gitlab_owner, base_url=gitlab_url, progress=progress
            )
        except gitlab_api.ApiError as exc:
            _err.print(f"[red]error:[/red] {exc}")
            raise typer.Exit(1) from exc

    if invented_private:
        # Filed under the account with the most repos on the page.
        mine_most = Counter(r.owner for r in repos).most_common(1)
        repos += demo_data.invented_private_repos(date.today(), mine_most[0][0] if mine_most else demo_data.SAMPLE_OWNER)

    if images is not None:
        repos = [replace(r, image=local_image(images, r.name) or r.image) for r in repos]

    done_items = done.DEFAULT_ITEMS
    if settings_file.exists():
        try:
            mine = settings.load_settings(settings_file)
            done_items = mine.done_items
        except ValueError as exc:
            _err.print(f"[red]error:[/red] {exc}")
            raise typer.Exit(1) from exc
        repos = [
            replace(
                r,
                waived=mine.waived.get(r.full_name.lower(), {}),
                kind=mine.kinds.get(r.full_name.lower(), ""),
                marked_finished=mine.finished.get(r.full_name.lower(), ""),
                readme_reviewed=mine.reviewed.get(r.full_name.lower(), ""),
            )
            for r in repos
        ]

    if name_prefix:  # last: settings and card pictures are looked up by the real names
        repos = demo_data.prefix_names(repos, name_prefix)

    results = render_portfolio.drop_waived(health.check_all(repos, stale_days=stale_days))
    render_terminal.render(results)

    if html is not None:
        html.write_text(render_html.render(results), encoding="utf-8")
        _err.print(f"\n[dim]wrote {html}[/dim]")

    if portfolio is not None:
        # Encode before opening the file, so a rendering error cannot leave a half-written page.
        page = render_portfolio.render(results, stale_days=stale_days, done_items=done_items).encode("utf-8")
        portfolio.write_bytes(page)
        _err.print(f"[dim]wrote {portfolio}[/dim]")

    if dashboard is not None:
        page = render_dashboard.render(results).encode("utf-8")  # fail before touching the file
        dashboard.write_bytes(page)
        _err.print(f"[dim]wrote {dashboard}[/dim]")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
