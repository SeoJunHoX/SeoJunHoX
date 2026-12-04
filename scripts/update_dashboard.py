#!/usr/bin/env python3
"""Render the SeoJunHoX dashboard from this account's own GitHub data."""
import json, os, urllib.request, urllib.parse, urllib.error
from pathlib import Path
from collections import Counter
from PIL import Image, ImageDraw, ImageFont

USER = os.getenv("GH_USERNAME", "SeoJunHoX")
TOKEN = os.getenv("GH_TOKEN", "")
API = "https://api.github.com"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "SeoJunHoX-live-profile-dashboard",
}
if TOKEN:
    HEADERS["Authorization"] = "Bearer " + TOKEN

def api(url, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=HEADERS,
                                 method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=45) as response:
        return json.loads(response.read().decode())

def paged(url):
    rows = []
    for page in range(1, 101):
        sep = "&" if "?" in url else "?"
        batch = api(f"{url}{sep}per_page=100&page={page}")
        if not isinstance(batch, list) or not batch:
            break
        rows.extend(batch)
        if len(batch) < 100:
            break
    return rows

def search_count(query):
    result = api(f"{API}/search/issues?q={urllib.parse.quote(query)}&per_page=1")
    return int(result.get("total_count", 0))

def font(size, bold=False):
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]
    for p in paths:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

def fmt(n):
    if n >= 1_000_000: return f"{n/1_000_000:.1f}M"
    if n >= 10_000: return f"{n/1000:.1f}k"
    return str(n)

def centered(draw, xy, text, fnt, fill, anchor="mm"):
    draw.text(xy, str(text), font=fnt, fill=fill, anchor=anchor, stroke_width=0)

# Only public repositories owned by the requested account; never aggregate other users' profiles.
repos = paged(f"{API}/users/{USER}/repos?type=owner&sort=updated")
repos = [r for r in repos if not r.get("private") and r.get("owner", {}).get("login", "").lower() == USER.lower()]
repo_names = [r["full_name"] for r in repos]
stars = sum(int(r.get("stargazers_count", 0)) for r in repos)
forks = sum(int(r.get("forks_count", 0)) for r in repos)

# Authored commits are filtered by GitHub's author association, not total repository commits.
commit_total = 0
contributors = set()
language_bytes = Counter()
for repo in repos:
    full = repo["full_name"]
    try:
        commits = paged(f"{API}/repos/{full}/commits?author={urllib.parse.quote(USER)}")
        commit_total += sum(1 for c in commits if (c.get("author") or {}).get("login", "").lower() == USER.lower())
    except Exception as exc:
        print(f"Commit lookup skipped for {full}: {exc}")
    try:
        contribs = paged(f"{API}/repos/{full}/contributors")
        contributors.update(c["login"].lower() for c in contribs if c.get("login"))
    except Exception as exc:
        print(f"Contributor lookup skipped for {full}: {exc}")
    try:
        language_bytes.update(api(f"{API}/repos/{full}/languages"))
    except Exception as exc:
        print(f"Language lookup skipped for {full}: {exc}")

prs = search_count(f"author:{USER} type:pr")
issues = search_count(f"author:{USER} type:issue")
language_total = sum(language_bytes.values()) or 1
langs = [(name, round(value * 100 / language_total, 1)) for name, value in language_bytes.most_common(4)]
while len(langs) < 4:
    langs.append(("—", 0.0))

# Pull the actual contribution calendar from this user's GitHub GraphQL data.
# GH_STATS_TOKEN must be a PAT with read:user permission for this GraphQL query.
calendar = []
contribution_total = None
if TOKEN:
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount color } }
          }
        }
      }
    }"""
    try:
        result = api("https://api.github.com/graphql", {"query": query, "variables": {"login": USER}})
        cal = result["data"]["user"]["contributionsCollection"]["contributionCalendar"]
        contribution_total = int(cal["totalContributions"])
        calendar = [day for week in cal["weeks"] for day in week["contributionDays"]]
    except Exception as exc:
        print(f"Contribution calendar unavailable; using authored commit total as fallback: {exc}")

# Use actual commits as a clearly-labelled fallback only if GraphQL calendar is unavailable.
if contribution_total is None:
    contribution_total = commit_total

img = Image.open(Path("assets/dashboard-background.png")).convert("RGB")
draw = ImageDraw.Draw(img)
white = (246, 255, 250)
green = (20, 255, 115)
muted = (180, 220, 199)
black = (0, 8, 5)

# Mask only the embedded demo numbers, preserving the reference artwork and panel borders.
# Top stat values: repository, stars, forks, commits, contributors, PRs, issues.
top_centers = [130, 345, 558, 770, 980, 1190, 1405]
top_values = [fmt(len(repos)), fmt(stars), fmt(forks), fmt(commit_total),
              fmt(len(contributors)), fmt(prs), fmt(issues)]
for x, value in zip(top_centers, top_values):
    draw.rounded_rectangle((x-48, 338, x+48, 375), radius=5, fill=black)
    centered(draw, (x, 356), value, font(27, True), white)

# Lower-left three personal totals.
for x, value in [(145, fmt(commit_total)), (305, fmt(prs)), (465, fmt(issues))]:
    draw.rectangle((x-42, 748, x+42, 784), fill=black)
    centered(draw, (x, 766), value, font(26, True), white)

# Replace the sample language labels/percentages with this account's real language mix.
draw.rectangle((790, 725, 944, 854), fill=(0, 5, 4))
for idx, (name, pct) in enumerate(langs):
    y = 744 + idx * 34
    draw.ellipse((778, y-7, 791, y+6), fill=[(180,70,220),(232,150,35),(45,160,230),(20,220,150)][idx])
    draw.text((802, y-13), name[:14], font=font(16), fill=white)
    draw.text((932, y-13), f"{pct:g}%", font=font(15), fill=white, anchor="ra")

# Replace fake "436 Days" with the actual contribution count for the user's own profile.
draw.rectangle((1055, 716, 1295, 780), fill=black)
centered(draw, (1175, 744), f"{fmt(contribution_total)} contributions", font(27, True), white)
draw.rectangle((1058, 770, 1325, 796), fill=black)
caption = "GitHub contribution calendar" if calendar else "Authored commits (calendar token not set)"
centered(draw, (1185, 784), caption, font(13), muted)

# Rebuild contribution heatmap from actual GitHub contribution days when available.
if calendar:
    # Keep the last 52 weeks and use GitHub's own day intensity/color data.
    recent = calendar[-364:]
    x0, y0, cell_w, cell_h, gap = 1022, 798, 6, 7, 2
    draw.rectangle((1014, 795, 1490, 866), fill=black)
    palette = [(10, 42, 25), (0, 110, 55), (0, 165, 75), (0, 220, 95), (70, 255, 130)]
    for i, day in enumerate(recent):
        col, row = divmod(i, 7)
        count = int(day.get("contributionCount", 0))
        level = 0 if count == 0 else 1 if count < 2 else 2 if count < 5 else 3 if count < 10 else 4
        x, y = x0 + col * (cell_w + gap), y0 + row * (cell_h + gap)
        if x + cell_w < 1490 and y + cell_h < 870:
            draw.rounded_rectangle((x, y, x+cell_w, y+cell_h), radius=2, fill=palette[level])

img.save("assets/dashboard.png", optimize=True)
print(f"Dashboard updated for @{USER}: {len(repos)} owned public repos; {commit_total} authored commits; {prs} PRs; {issues} issues.")
