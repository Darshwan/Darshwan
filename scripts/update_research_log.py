from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "research_log.json"
README_PATH = ROOT / "README.md"
ASSET_DIR = ROOT / "assets"
GRAPHQL_URL = "https://api.github.com/graphql"
LOGIN = "Darshwan"
START_MARKER = "<!-- RESEARCH-ENGINEERING-LOG:START -->"
END_MARKER = "<!-- RESEARCH-ENGINEERING-LOG:END -->"

PALETTES = {
    "light": {
        "background": "#f6f8fa",
        "border": "#d0d7de",
        "text": "#1f2328",
        "muted": "#656d76",
        "accent": "#0969da",
    },
    "dark": {
        "background": "#0d1117",
        "border": "#30363d",
        "text": "#e6edf3",
        "muted": "#8b949e",
        "accent": "#58a6ff",
    },
}

REPOSITORY_QUERY = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    nameWithOwner
    url
    defaultBranchRef {
      target {
        ... on Commit {
          history(first: 1) {
            nodes {
              messageHeadline
              committedDate
              url
            }
          }
        }
      }
    }
  }
}
"""

PULL_REQUEST_QUERY = """
query($login: String!) {
  user(login: $login) {
    pullRequests(
      first: 1
      states: MERGED
      orderBy: { field: UPDATED_AT, direction: DESC }
    ) {
      nodes {
        number
        url
        mergedAt
        repository {
          nameWithOwner
        }
      }
    }
  }
}
"""


def graphql(token: str, query: str, variables: dict[str, str]) -> dict[str, Any]:
    request = urllib.request.Request(
        GRAPHQL_URL,
        data=json.dumps({"query": query, "variables": variables}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/vnd.github+json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub GraphQL request failed ({error.code}): {details}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Could not reach the GitHub GraphQL API: {error.reason}") from error

    if payload.get("errors"):
        messages = "; ".join(error.get("message", "Unknown GraphQL error") for error in payload["errors"])
        raise RuntimeError(f"GitHub GraphQL returned errors: {messages}")
    return payload["data"]


def parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def relative_time(value: str, now: datetime | None = None) -> str:
    timestamp = parse_datetime(value)
    current = now or datetime.now(timezone.utc)
    seconds = max(0, int((current - timestamp).total_seconds()))
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60}m ago"
    if seconds < 86400:
        return f"{seconds // 3600}h ago"
    if seconds < 2592000:
        return f"{seconds // 86400}d ago"
    if seconds < 31536000:
        return f"{seconds // 2592000}mo ago"
    return f"{seconds // 31536000}y ago"


def fetch_activity(token: str, repositories: list[str], stack_shift: str) -> dict[str, Any]:
    latest_push: dict[str, Any] | None = None
    for full_name in repositories:
        owner, separator, name = full_name.partition("/")
        if not separator or not owner or not name:
            raise ValueError(f"Repository must use owner/name format: {full_name}")

        data = graphql(token, REPOSITORY_QUERY, {"owner": owner, "name": name})
        repository = data.get("repository")
        if repository is None:
            raise RuntimeError(f"GitHub repository not found or inaccessible: {full_name}")

        branch = repository.get("defaultBranchRef")
        commits = (
            branch.get("target", {}).get("history", {}).get("nodes", [])
            if branch
            else []
        )
        if not commits:
            continue

        commit = commits[0]
        candidate = {
            "repository": repository["nameWithOwner"],
            "repository_url": repository["url"],
            "message": commit["messageHeadline"],
            "committed_at": commit["committedDate"],
            "url": commit["url"],
        }
        if latest_push is None or parse_datetime(candidate["committed_at"]) > parse_datetime(
            latest_push["committed_at"]
        ):
            latest_push = candidate

    pr_data = graphql(token, PULL_REQUEST_QUERY, {"login": LOGIN})
    user = pr_data.get("user")
    if user is None:
        raise RuntimeError(f"GitHub user not found: {LOGIN}")
    pull_requests = user.get("pullRequests", {}).get("nodes", [])
    recent_pr = pull_requests[0] if pull_requests else None
    return {
        "latest_push": latest_push,
        "recent_pr": recent_pr,
        "stack_shift": stack_shift,
    }


def latest_push_text(activity: dict[str, Any], now: datetime | None = None) -> str:
    push = activity["latest_push"]
    if push is None:
        return "No commits found in tracked repositories yet."
    return (
        f'{push["repository"]} — {push["message"]} '
        f'({relative_time(push["committed_at"], now)})'
    )


def recent_pr_text(activity: dict[str, Any], now: datetime | None = None) -> str:
    pull_request = activity["recent_pr"]
    if pull_request is None:
        return "No merged PRs found yet."
    return (
        f'{pull_request["repository"]["nameWithOwner"]}#{pull_request["number"]} '
        f'merged ({relative_time(pull_request["mergedAt"], now)})'
    )


def render_svg(activity: dict[str, Any], theme: str, now: datetime | None = None) -> str:
    palette = PALETTES[theme]
    rows = (
        ("LATEST PUSH", latest_push_text(activity, now)),
        ("RECENT MERGED PR", recent_pr_text(activity, now)),
        ("STACK SHIFT", activity["stack_shift"]),
    )
    row_markup = []
    for index, (label, value) in enumerate(rows):
        y = 78 + index * 48
        display_value = value if len(value) <= 88 else f"{value[:85].rstrip()}..."
        row_markup.append(
            f'<text x="28" y="{y}" fill="{palette["accent"]}" '
            f'font-size="11" font-weight="700" letter-spacing="1">{escape(label)}</text>'
        )
        row_markup.append(
            f'<text x="190" y="{y}" fill="{palette["text"]}" '
            f'font-size="14">{escape(display_value)}</text>'
        )

    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="860" height="214" '
        'viewBox="0 0 860 214" role="img" aria-labelledby="title description">'
        f'<title id="title">Research &amp; Engineering Log</title>'
        f'<desc id="description">{escape("Recent repository and merged pull request activity.")}</desc>'
        f'<rect x="1" y="1" width="858" height="212" rx="14" '
        f'fill="{palette["background"]}" stroke="{palette["border"]}"/>'
        f'<text x="28" y="38" fill="{palette["text"]}" font-size="18" '
        'font-weight="700">Research &amp; Engineering Log</text>'
        f'<text x="832" y="37" text-anchor="end" fill="{palette["muted"]}" '
        'font-size="10" font-weight="600" letter-spacing="1">GITHUB GRAPHQL</text>'
        f'{"".join(row_markup)}'
        "</svg>\n"
    )


def markdown_escape(value: str) -> str:
    escaped = value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    for character in ("\\", "`", "*", "_", "[", "]"):
        escaped = escaped.replace(character, f"\\{character}")
    return escaped


def build_readme_section(activity: dict[str, Any], now: datetime | None = None) -> str:
    push = activity["latest_push"]
    if push is None:
        push_line = "No commits found in tracked repositories yet."
    else:
        push_line = (
            f'[{push["repository"]}]({push["repository_url"]}) — '
            f'[{markdown_escape(push["message"])}]({push["url"]}) '
            f'({relative_time(push["committed_at"], now)})'
        )

    pull_request = activity["recent_pr"]
    if pull_request is None:
        pr_line = "No merged PRs found yet."
    else:
        pr_name = pull_request["repository"]["nameWithOwner"]
        pr_line = (
            f'[{pr_name}#{pull_request["number"]}]({pull_request["url"]}) '
            f'merged ({relative_time(pull_request["mergedAt"], now)})'
        )

    return "\n".join(
        (
            START_MARKER,
            "![Research & Engineering Log](assets/research-engineering-log-light.svg#gh-light-mode-only)",
            "![Research & Engineering Log](assets/research-engineering-log-dark.svg#gh-dark-mode-only)",
            "",
            f"- **Latest push:** {push_line}",
            f"- **Recent PR:** {pr_line}",
            f'- **Stack shift:** {activity["stack_shift"]}',
            END_MARKER,
        )
    )


def replace_readme_section(readme: str, section: str) -> str:
    if readme.count(START_MARKER) != 1 or readme.count(END_MARKER) != 1:
        raise RuntimeError("README must contain exactly one pair of Research & Engineering Log markers.")
    start = readme.index(START_MARKER)
    end_marker = readme.index(END_MARKER)
    if end_marker < start:
        raise RuntimeError("README Research & Engineering Log markers are out of order.")
    end = end_marker + len(END_MARKER)
    return readme[:start] + section + readme[end:]


def update_readme(section: str) -> None:
    readme = README_PATH.read_text(encoding="utf-8")
    README_PATH.write_text(replace_readme_section(readme, section), encoding="utf-8")


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("GITHUB_TOKEN is required to fetch activity from GitHub GraphQL.")
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    repositories = config.get("repositories")
    stack_shift = config.get("stack_shift")
    if not isinstance(repositories, list) or not repositories:
        raise ValueError("research_log.json must contain at least one tracked repository.")
    if not all(isinstance(repository, str) for repository in repositories):
        raise ValueError("Every tracked repository must be an owner/name string.")
    if not isinstance(stack_shift, str) or not stack_shift.strip():
        raise ValueError("research_log.json must contain a non-empty stack_shift string.")

    activity = fetch_activity(token, repositories, stack_shift)
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    for theme in PALETTES:
        output = ASSET_DIR / f"research-engineering-log-{theme}.svg"
        output.write_text(render_svg(activity, theme), encoding="utf-8")
    update_readme(build_readme_section(activity))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError, json.JSONDecodeError) as error:
        print(f"Research & Engineering Log update failed: {error}", file=sys.stderr)
        raise SystemExit(1) from error
