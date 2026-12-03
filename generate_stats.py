import json
import os
from html import escape
from pathlib import Path
from urllib.request import Request, urlopen

login = os.environ["PROFILE_LOGIN"]
headers = {
    "Accept": "application/vnd.github+json",
    "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
    "User-Agent": "profile-stats",
}


def get(path):
    """ Get JSON data from the GitHub API."""
    request = Request(f"https://api.github.com/{path}", headers=headers)
    with urlopen(request, timeout=30) as response:
        return json.load(response)


profile = get(f"users/{login}")
repos = []
page = 1

while True:
    batch = get(f"users/{login}/repos?type=owner&per_page=100&page={page}")
    repos.extend(batch)
    if len(batch) < 100:
        break
    page += 1

stars = sum(repo["stargazers_count"] for repo in repos)

for theme, bg, fg, accent in (
    ("dark", "#0d1117", "#e6edf3", "#7ee787"),
    ("light", "#f6f8fa", "#1f2328", "#116329"),
):
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="520" height="160"
    viewBox="0 0 520 160" role="img" aria-labelledby="title">
    <title id="title">{escape(login)} — {len(repos)} dépôts publics,
        {stars} étoiles reçues, {profile["followers"]} abonnés</title>
    <rect width="520" height="160" rx="14" fill="{bg}"/>
    <g font-family="monospace" font-size="16" fill="{fg}">
        <text x="24" y="34" fill="{accent}">$ github-stats {escape(login)}</text>
        <text x="24" y="70">Dépôts publics   {len(repos)}</text>
        <text x="24" y="100">Étoiles reçues   {stars}</text>
        <text x="24" y="130">Abonnés          {profile["followers"]}</text>
    </g>
</svg>
"""
    Path(f"stats-{theme}.svg").write_text(svg, encoding="utf-8")
