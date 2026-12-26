#!/usr/bin/env python3
"""Generate the animated, square-based GitHub profile cards."""

import base64
import json
import os
import re
import urllib.error
import urllib.request
from datetime import date
from html import escape
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
USERNAME = "chayan2006"
DISPLAY_NAME = "Chayan Khatua"
OUTPUTS = {
    "dark": ROOT / "assets" / "profile-dark.svg",
    "light": ROOT / "assets" / "profile-light.svg",
}
TOKEN = os.environ.get("GITHUB_TOKEN", "")


class ContributionPageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.days = []
        self.summary = []
        self.in_summary = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "td" and "ContributionCalendar-day" in attributes.get("class", ""):
            self.days.append(
                {
                    "date": attributes["data-date"],
                    "contributionCount": 1 if int(attributes.get("data-level", "0")) else 0,
                    "contributionLevel": int(attributes.get("data-level", "0")),
                }
            )
        if tag == "h2" and attributes.get("id") == "js-contribution-activity-description":
            self.in_summary = True

    def handle_data(self, data):
        if self.in_summary:
            self.summary.append(data)

    def handle_endtag(self, tag):
        if tag == "h2" and self.in_summary:
            self.in_summary = False


def api_json(url, data=None):
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "chayan2006-profile-readme",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_repositories():
    repositories = []
    page = 1
    while True:
        batch = api_json(
            f"https://api.github.com/users/{USERNAME}/repos"
            f"?type=owner&per_page=100&page={page}"
        )
        repositories.extend(batch)
        if len(batch) < 100:
            return [repo for repo in repositories if not repo.get("fork", False)]
        page += 1


def fetch_public_contributions():
    url = f"https://github.com/users/{USERNAME}/contributions"
    request = urllib.request.Request(url, headers={"User-Agent": "chayan2006-profile-readme"})
    with urllib.request.urlopen(request, timeout=30) as response:
        page = response.read().decode("utf-8")
    parser = ContributionPageParser()
    parser.feed(page)
    if not parser.days:
        raise RuntimeError("GitHub's public contribution calendar contained no daily activity data.")
    summary = " ".join(" ".join(parser.summary).split())
    match = re.search(r"([\d,]+)\s+contributions?\s+in\b", summary)
    if not match:
        raise RuntimeError("Could not read the total from GitHub's public contribution calendar.")
    return int(match.group(1).replace(",", "")), sorted(parser.days, key=lambda day: day["date"])


def fetch_contributions():
    if not TOKEN:
        return fetch_public_contributions()
    query = {
        "query": (
            "query($login:String!){user(login:$login){contributionsCollection{"
            "contributionCalendar{totalContributions weeks{contributionDays{"
            "date contributionCount}}}}}}"
        ),
        "variables": {"login": USERNAME},
    }
    try:
        result = api_json(
            "https://api.github.com/graphql",
            json.dumps(query).encode("utf-8"),
        )
    except urllib.error.HTTPError as error:
        print(f"GraphQL contribution query returned HTTP {error.code}; using the public calendar.")
        return fetch_public_contributions()
    if result.get("errors"):
        messages = "; ".join(error.get("message", "GraphQL request failed") for error in result["errors"])
        print(f"GraphQL contribution query failed ({messages}); using the public calendar.")
        return fetch_public_contributions()
    user = result.get("data", {}).get("user")
    if user is None:
        print(f"GraphQL returned no contribution data for {USERNAME}; using the public calendar.")
        return fetch_public_contributions()
    calendar = user["contributionsCollection"]["contributionCalendar"]
    days = [
        day
        for week in calendar["weeks"]
        for day in week["contributionDays"]
        if day["date"] <= date.today().isoformat()
    ]
    return calendar["totalContributions"], days


def compute_longest_streak(days):
    longest = current = 0
    for day in days:
        if day["contributionCount"]:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return longest


def xml_text(value):
    return escape(str(value), quote=True)


def draw_activity(days, palette):
    cells = []
    counts_by_date = {entry["date"]: entry for entry in days}
    if not days:
        raise RuntimeError("Cannot draw an empty contribution calendar.")
    first_day = date.fromisoformat(days[0]["date"])
    start_sunday = date.fromordinal(
        first_day.toordinal() - (first_day.weekday() + 1) % 7
    )
    for week in range(53):
        for weekday in range(7):
            current_date = date.fromordinal(start_sunday.toordinal() + week * 7 + weekday)
            if current_date.isoformat() not in counts_by_date:
                continue
            x, y = 42 + week * 18, 828 + weekday * 16
            day = counts_by_date[current_date.isoformat()]
            count = day["contributionCount"]
            level = day.get("contributionLevel")
            if level is None:
                level = 0 if count == 0 else 1 if count == 1 else 2 if count <= 4 else 3 if count <= 9 else 4
            level = min(level, 4)
            delay = (week * 7 + weekday) * 0.004
            cells.append(
                f'<rect x="{x}" y="{y}" width="12" height="12" rx="2" '
                f'fill="{palette["heat"][level]}" opacity=".15">'
                f'<animate attributeName="opacity" values=".15;1;.15" '
                f'dur="8s" begin="{delay:.3f}s" repeatCount="indefinite"/>'
                "</rect>"
            )
    return "".join(cells)


def featured_repositories(repositories):
    by_name = {repo["name"]: repo for repo in repositories}
    featured_names = ["AI-Blood-Donation", "email-automation-ai"]
    ordered = [by_name[name] for name in featured_names if name in by_name]
    ordered.extend(
        repo
        for repo in sorted(
            repositories,
            key=lambda item: (item.get("stargazers_count", 0), item.get("updated_at", "")),
            reverse=True,
        )
        if repo not in ordered
    )
    return ordered[:4]


def draw_projects(repositories, palette):
    cards = []
    for index, repo in enumerate(repositories):
        x = 42 + (index % 2) * 510
        y = 546 + (index // 2) * 75
        title = repo["name"].replace("-", " ").replace("_", " ")
        if len(title) > 29:
            title = title[:26] + "..."
        description = repo.get("description") or "A project built with curiosity."
        if len(description) > 54:
            description = description[:51] + "..."
        url = xml_text(repo["html_url"])
        cards.append(
            f'<a href="{url}">'
            f'<rect x="{x}" y="{y}" width="490" height="64" rx="8" '
            f'fill="{palette["card"]}" stroke="{palette["line"]}"/>'
            f'<rect x="{x}" y="{y}" width="5" height="64" rx="2" fill="{palette["accent"]}"/>'
            f'<text x="{x+18}" y="{y+25}" fill="{palette["text"]}" '
            f'font-family="monospace" font-size="14" font-weight="bold">{xml_text(title)}</text>'
            f'<text x="{x+18}" y="{y+46}" fill="{palette["muted"]}" '
            f'font-family="monospace" font-size="10">{xml_text(description)}</text>'
            f'<text x="{x+458}" y="{y+37}" text-anchor="end" fill="{palette["accent"]}" '
            'font-family="monospace" font-size="10">OPEN ↗</text>'
            "</a>"
        )
    while len(cards) < 4:
        index = len(cards)
        x = 42 + (index % 2) * 510
        y = 546 + (index // 2) * 75
        cards.append(
            f'<rect x="{x}" y="{y}" width="490" height="64" rx="8" '
            f'fill="{palette["card"]}" stroke="{palette["line"]}" opacity=".55"/>'
        )
    return "".join(cards)


def draw_skill_blocks(palette):
    skills = ["PYTHON", "C++", "JAVASCRIPT", "TYPESCRIPT", "REACT", "PYTORCH", "GIT", "LINUX"]
    blocks = []
    for index, label in enumerate(skills):
        x = 42 + (index % 4) * 255
        y = 436 + (index // 4) * 42
        delay = index * 0.12
        blocks.append(
            f'<rect x="{x}" y="{y}" width="235" height="32" rx="5" '
            f'fill="{palette["card"]}" stroke="{palette["line"]}">'
            f'<animate attributeName="opacity" values=".35;1" dur=".4s" '
            f'begin="{delay:.2f}s" fill="freeze"/>'
            "</rect>"
            f'<rect x="{x+8}" y="{y+8}" width="16" height="16" rx="2" fill="{palette["accent"]}"/>'
            f'<text x="{x+34}" y="{y+21}" fill="{palette["text"]}" '
            f'font-family="monospace" font-size="11" font-weight="bold">{label}</text>'
        )
    return "".join(blocks)


def build_svg(profile, repositories, contribution_total, contribution_days, theme):
    palettes = {
        "dark": {
            "background": "#0d1117",
            "card": "#111923",
            "line": "#263746",
            "text": "#e6edf3",
            "muted": "#8b9aaa",
            "accent": "#36bcf7",
            "heat": ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"],
        },
        "light": {
            "background": "#f6f8fa",
            "card": "#ffffff",
            "line": "#d0d7de",
            "text": "#1f2328",
            "muted": "#59636e",
            "accent": "#0969da",
            "heat": ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"],
        },
    }
    palette = palettes[theme]
    name = xml_text(DISPLAY_NAME)
    bio = xml_text(profile.get("bio") or "AI/ML learner • Software developer • Open source")
    location = xml_text(profile.get("location") or "India")
    avatar_request = urllib.request.Request(
        profile["avatar_url"] + "&s=240",
        headers={"User-Agent": "chayan2006-profile-readme"},
    )
    with urllib.request.urlopen(avatar_request, timeout=30) as response:
        avatar_type = response.headers.get_content_type()
        avatar_bytes = response.read()
    avatar = f"data:{avatar_type};base64,{base64.b64encode(avatar_bytes).decode('ascii')}"
    avatar = xml_text(avatar)
    followers = profile["followers"]
    repo_count = len(repositories)
    stars = sum(repo.get("stargazers_count", 0) for repo in repositories)
    streak = compute_longest_streak(contribution_days)
    repos_svg = draw_projects(featured_repositories(repositories), palette)
    activity_svg = draw_activity(contribution_days, palette)
    skills_svg = draw_skill_blocks(palette)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1100" height="1020" viewBox="0 0 1100 1020">
<defs>
  <linearGradient id="glow" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{palette["accent"]}" stop-opacity=".2"/><stop offset="1" stop-color="{palette["accent"]}" stop-opacity="0"/></linearGradient>
  <pattern id="texture" width="14" height="14" patternUnits="userSpaceOnUse"><rect x="2" y="2" width="3" height="3" fill="{palette["accent"]}" opacity=".08"/></pattern>
  <clipPath id="avatarClip"><rect x="42" y="42" width="190" height="190" rx="8"/></clipPath>
</defs>
<rect width="1100" height="1020" rx="16" fill="{palette["background"]}"/>
<rect width="1100" height="1020" rx="16" fill="url(#texture)"/>
<rect x="1" y="1" width="1098" height="1018" rx="16" fill="none" stroke="{palette["line"]}"/>
<rect x="1" y="1" width="1098" height="250" rx="16" fill="url(#glow)"/>

<image x="42" y="42" width="190" height="190" preserveAspectRatio="xMidYMid slice" clip-path="url(#avatarClip)" href="{avatar}" xlink:href="{avatar}"/>
<g clip-path="url(#avatarClip)" opacity=".22" shape-rendering="crispEdges">
  {''.join(f'<path d="M42 {42+i*4.75:g}h190" stroke="{palette["background"]}" stroke-width=".8"/>' for i in range(1, 40))}
  {''.join(f'<path d="M{42+i*4.75:g} 42v190" stroke="{palette["background"]}" stroke-width=".8"/>' for i in range(1, 40))}
</g>
<rect x="42" y="42" width="190" height="190" rx="8" fill="none" stroke="{palette["accent"]}" stroke-width="2"/>
<text x="270" y="64" fill="{palette["accent"]}" font-family="monospace" font-size="12" letter-spacing="3">GITHUB.COM / {USERNAME.upper()}</text>
<text x="266" y="125" fill="{palette["text"]}" font-family="monospace" font-size="46" font-weight="bold">{name}</text>
<text x="270" y="158" fill="{palette["muted"]}" font-family="monospace" font-size="14">{bio}</text>
<text x="270" y="190" fill="{palette["muted"]}" font-family="monospace" font-size="12">⌖ {location}  •  B.Tech CSE (AI &amp; ML)  •  Class of 2029</text>
<g fill="{palette["accent"]}">
  {''.join(f'<rect x="{270+i*13}" y="211" width="8" height="8" rx="2" opacity="{.2 + (i%4)*.2}"><animate attributeName="opacity" values=".15;1;.15" dur="4s" begin="{i*.09:.2f}s" repeatCount="indefinite"/></rect>' for i in range(26))}
</g>
<text x="42" y="278" fill="{palette["accent"]}" font-family="monospace" font-size="12" letter-spacing="2">01 // ABOUT.LOG</text>
<rect x="42" y="294" width="1016" height="112" rx="8" fill="{palette["card"]}" stroke="{palette["line"]}"/>
<path d="M63 319v65" stroke="{palette["accent"]}" stroke-width="2"/>
<circle cx="63" cy="322" r="4" fill="{palette["accent"]}"/><circle cx="63" cy="350" r="4" fill="{palette["accent"]}"/><circle cx="63" cy="378" r="4" fill="{palette["accent"]}"/>
<text x="82" y="326" fill="{palette["accent"]}" font-family="monospace" font-size="11">commit 1</text>
<text x="190" y="326" fill="{palette["text"]}" font-family="monospace" font-size="12">Computer Science undergraduate focused on AI, ML, and practical software.</text>
<text x="82" y="354" fill="{palette["accent"]}" font-family="monospace" font-size="11">commit 2</text>
<text x="190" y="354" fill="{palette["text"]}" font-family="monospace" font-size="12">Building projects, learning core CS, and contributing to open source.</text>
<text x="82" y="382" fill="{palette["accent"]}" font-family="monospace" font-size="11">HEAD -&gt;</text>
<text x="190" y="382" fill="{palette["muted"]}" font-family="monospace" font-size="12">Dream. Code. Innovate.</text>

<text x="42" y="433" fill="{palette["accent"]}" font-family="monospace" font-size="12" letter-spacing="2">02 // STACK.BLOCKS</text>
{skills_svg}

<text x="42" y="528" fill="{palette["accent"]}" font-family="monospace" font-size="12" letter-spacing="2">03 // FEATURED BUILDS</text>
{repos_svg}

<text x="42" y="704" fill="{palette["accent"]}" font-family="monospace" font-size="12" letter-spacing="2">04 // GITHUB STATS</text>
<g>
  <rect x="42" y="720" width="238" height="66" rx="8" fill="{palette["card"]}" stroke="{palette["line"]}"/>
  <text x="58" y="744" fill="{palette["muted"]}" font-family="monospace" font-size="10">FOLLOWERS</text>
  <text x="58" y="770" fill="{palette["accent"]}" font-family="monospace" font-size="22" font-weight="bold">{followers}</text>
  <rect x="296" y="720" width="238" height="66" rx="8" fill="{palette["card"]}" stroke="{palette["line"]}"/>
  <text x="312" y="744" fill="{palette["muted"]}" font-family="monospace" font-size="10">PUBLIC REPOSITORIES</text>
  <text x="312" y="770" fill="{palette["accent"]}" font-family="monospace" font-size="22" font-weight="bold">{repo_count}</text>
  <rect x="550" y="720" width="238" height="66" rx="8" fill="{palette["card"]}" stroke="{palette["line"]}"/>
  <text x="566" y="744" fill="{palette["muted"]}" font-family="monospace" font-size="10">STARS EARNED</text>
  <text x="566" y="770" fill="{palette["accent"]}" font-family="monospace" font-size="22" font-weight="bold">{stars}</text>
  <rect x="804" y="720" width="254" height="66" rx="8" fill="{palette["card"]}" stroke="{palette["line"]}"/>
  <text x="820" y="744" fill="{palette["muted"]}" font-family="monospace" font-size="10">CONTRIBUTIONS / LAST YEAR</text>
  <text x="820" y="770" fill="{palette["accent"]}" font-family="monospace" font-size="22" font-weight="bold">{contribution_total}</text>
</g>

<text x="42" y="812" fill="{palette["accent"]}" font-family="monospace" font-size="12" letter-spacing="2">05 // CONTRIBUTION GRID</text>
<g>{activity_svg}</g>
<text x="790" y="812" fill="{palette["muted"]}" font-family="monospace" font-size="10">LONGEST STREAK  {streak} DAYS</text>
<g font-family="monospace" font-size="9" fill="{palette["muted"]}">
  <text x="42" y="964">LESS</text>
  <rect x="75" y="955" width="10" height="10" rx="2" fill="{palette["heat"][0]}"/>
  <rect x="89" y="955" width="10" height="10" rx="2" fill="{palette["heat"][1]}"/>
  <rect x="103" y="955" width="10" height="10" rx="2" fill="{palette["heat"][2]}"/>
  <rect x="117" y="955" width="10" height="10" rx="2" fill="{palette["heat"][3]}"/>
  <rect x="131" y="955" width="10" height="10" rx="2" fill="{palette["heat"][4]}"/>
  <text x="146" y="964">MORE</text>
</g>
<text x="1058" y="1002" text-anchor="end" fill="{palette["muted"]}" font-family="monospace" font-size="10">SYNCED DAILY FROM THE GITHUB API  //  {USERNAME}</text>
</svg>'''


def main():
    profile = api_json(f"https://api.github.com/users/{USERNAME}")
    repositories = fetch_repositories()
    contribution_total, contribution_days = fetch_contributions()
    for theme, path in OUTPUTS.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            build_svg(profile, repositories, contribution_total, contribution_days, theme),
            encoding="utf-8",
        )
        print(f"Wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
