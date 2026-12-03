"""Generate the light and dark GitHub profile cards from public GitHub data."""

import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from textwrap import wrap
from html import escape
from pathlib import Path
from time import sleep
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

LOGIN = os.environ.get("PROFILE_LOGIN") or "pierrickBERTHE"
PROJECT = "life-dashboard"
OUT = Path(__file__).resolve().parent
HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "profile-stats"}
if token := os.environ.get("GH_TOKEN"):
    HEADERS["Authorization"] = f"Bearer {token}"

MONOGRAM = (
    "#######     ####### ",
    "##    ##    ##    ##",
    "##    ##    ##    ##",
    "#######     ####### ",
    "##          ##    ##",
    "##          ##    ##",
    "##          ####### ",
)

PALETTES = {
    "dark": ("#101720", "#192430", "#314251", "#f0f5f9", "#a9bed1", "#66e4ce", "#ffd58a", "#ff9c9b"),
    "light": ("#f8fafc", "#e7eef5", "#9eb0c0", "#132438", "#465d70", "#006e61", "#814400", "#a32737"),
}


def api(path):
    request = Request(f"https://api.github.com/{path}", headers=HEADERS)
    with urlopen(request, timeout=20) as response:
        if response.status in (202, 204):
            return response.status, None
        return response.status, json.load(response)


def public_repos(user_path):
    repos = []
    page = 1
    while True:
        _, batch = api(f"{user_path}/repos?type=owner&per_page=100&page={page}")
        repos.extend(repo for repo in batch if not repo["private"])
        if len(batch) < 100:
            return repos
        page += 1


def activity(repo, user_id):
    path = f"repos/{quote(repo['full_name'], safe='/')}/stats/contributors"
    for attempt, delay in enumerate((0, 2, 4, 8)):
        if delay:
            sleep(delay)
        try:
            status, contributors = api(path if attempt == 0 else f"{path}?retry={attempt}")
        except HTTPError as error:
            if error.code not in (403, 404, 409, 422, 429):
                raise
            print(f"{repo['full_name']} : historique indisponible (HTTP {error.code}).")
            return None
        if status == 202:
            continue
        author = next(
            (entry for entry in contributors or [] if (entry.get("author") or {}).get("id") == user_id),
            None,
        )
        if author is None:
            return 0, 0, 0
        return (
            author["total"],
            sum(week["a"] for week in author["weeks"]),
            sum(week["d"] for week in author["weeks"]),
        )
    print(f"{repo['full_name']} : historique encore en cours de calcul.")
    return None


def number(value):
    return f"{value:,}".replace(",", " ")


def uptime(birth_date, today):
    return today.year - birth_date.year - (
        (today.month, today.day) < (birth_date.month, birth_date.day)
    )


def profile_details():
    defaults = {
        "birth_date": "",
        "languages": "Français · Anglais",
        "sport": "Course à pied · Trail · Voyage à vélo",
        "culture": "Théâtre d’improvisation",
        "linkedin": "https://www.linkedin.com/in/pierrick-berthe-a0322884/",
        "email": "pierrick.berthe@gmx.fr",
    }
    details = {
        key: os.environ.get(f"PROFILE_{key.upper()}", "").strip() or default
        for key, default in defaults.items()
    }
    details["ide"] = "VS Code " + (os.environ.get("PROFILE_VSCODE_VERSION", "").strip() or "1.149.0")
    if details["birth_date"]:
        try:
            birthday = date.fromisoformat(details["birth_date"])
        except ValueError:
            raise SystemExit("PROFILE_BIRTH_DATE doit suivre le format AAAA-MM-JJ.") from None
        today = date.today()
        if birthday > today:
            raise SystemExit("PROFILE_BIRTH_DATE doit être une date passée.")
        details["uptime"] = f"{uptime(birthday, today)} ans"
    else:
        details["uptime"] = ""

    linkedin = details["linkedin"]
    email = details["email"]
    contacts = []
    if linkedin:
        url = urlsplit(linkedin)
        slug = url.path.removeprefix("/in/").strip("/")
        if (
            url.scheme != "https"
            or url.hostname not in ("linkedin.com", "www.linkedin.com", "fr.linkedin.com")
            or not url.path.startswith("/in/")
            or not slug
            or not all(char.isalnum() or char in "-_%" for char in slug)
        ):
            raise SystemExit("PROFILE_LINKEDIN doit être une URL de profil LinkedIn en HTTPS.")
        public_path = f"www.linkedin.com/in/{slug}/"
        contacts.append(("LinkedIn", public_path.removeprefix("www."), "https://" + public_path))
    if email:
        parts = email.split("@")
        if len(parts) != 2 or not all(parts) or any(character.isspace() for character in email):
            raise SystemExit("PROFILE_EMAIL doit être une adresse e-mail.")
        contacts.append(("E-mail personnel", email, "mailto:" + quote(email, safe="@+.")))
    return details, contacts


def update_readme_links(contacts):
    path = OUT / "README.md"
    if not path.is_file():
        return
    original = path.read_text(encoding="utf-8")
    start = "<!-- profile-contact:start -->"
    end = "<!-- profile-contact:end -->"
    before, marker, remainder = original.partition(start)
    _, closing, after = remainder.partition(end)
    if not marker or not closing:
        return
    headings = {"LinkedIn": "LinkedIn", "E-mail personnel": "M’écrire"}
    links = " · ".join(f"[{headings[label]}](<{href}>)" for label, _, href in contacts)
    body = f"\n{links}\n" if links else "\n"
    updated = before + start + body + end + after
    if updated != original:
        path.write_text(updated, encoding="utf-8")


def card(theme, profile, repos, history, details, contacts):
    bg, panel, border, fg, muted, accent, warm, red = PALETTES[theme]
    login = profile["login"]
    own = [repo for repo in repos if not repo["fork"]]
    languages = Counter(repo["language"] for repo in own if repo["language"])
    top_languages = " · ".join(language for language, _ in languages.most_common(5)) or "—"
    accessible = [stats for stats in history if stats is not None]
    repo_count = len(accessible)
    commits = sum(stats[0] for stats in accessible)
    added = sum(stats[1] for stats in accessible)
    removed = sum(stats[2] for stats in accessible)
    active = sum(stats[0] > 0 for stats in accessible)

    def text(x, y, value, fill=fg, size=17, weight=400, anchor="start"):
        return (
            f'<text x="{x}" y="{y}" fill="{fill}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{escape(str(value))}</text>'
        )

    def formatted_rows(y, fields):
        rows = []
        for label, value in fields:
            for index, line in enumerate(wrap(value, width=47)):
                rows.append(text(304, y, label if index == 0 else "", muted, 16))
                rows.append(text(988, y, line, fg, 16, anchor="end"))
                y += 26
        return "".join(rows), y

    def row(y, label, value):
        value = str(value)
        if len(value) > 42:
            value = value[:41] + "…"
        return text(304, y, label, muted) + text(988, y, value, fg, anchor="end")

    def section(y, title):
        return (
            f'<line x1="304" y1="{y-21}" x2="988" y2="{y-21}" stroke="{border}"/>'
            + text(304, y, title, accent, 15, 700)
        )

    art = []
    for index, pattern in enumerate(MONOGRAM):
        characters = "".join(
            "#%+=:"[(index * 3 + column) % 5] if pixel == "#" else "\u00a0"
            for column, pixel in enumerate(pattern)
        )
        art.append(text(56, 149 + index * 24, characters, accent, 16, 700))

    details_rows, details_end = formatted_rows(
        96,
        (
            ("IDE", details["ide"]),
            ("Uptime", details["uptime"]),
            ("Langages.Code", top_languages),
            ("Langages.Réels", details["languages"]),
            ("Hobbies.Sport", details["sport"]),
            ("Hobbies.Culture", details["culture"]),
            ("Compte créé le", profile["created_at"][:10]),
        ),
    )
    shift = details_end - 148
    stars = sum(repo["stargazers_count"] for repo in repos)
    forks = sum(repo["forks_count"] for repo in repos)
    metrics = (
        row(350 + shift, "Dépôts publics / étoiles reçues", f"{number(len(repos))} / {number(stars)}")
        + row(379 + shift, "Forks reçus / abonnés / abonnements",
              f"{number(forks)} / {number(profile['followers'])} / {number(profile['following'])}")
        + row(408 + shift, "Dépôts avec des commits / commits",
              f"{number(active)} / {number(commits)}" if repo_count else "Indisponible")
    )
    if repo_count:
        metrics += (
            text(304, 437 + shift, "Lignes modifiées", muted)
            + text(708, 437 + shift, f"{added-removed:+,}".replace(",", " "), fg, anchor="end")
            + text(848, 437 + shift, f"+{number(added)}", accent, anchor="end")
            + text(988, 437 + shift, f"−{number(removed)}", red, anchor="end")
        )
    else:
        metrics += row(437 + shift, "Lignes modifiées", "Indisponible")
    scope = f"Historique GitHub · branches par défaut de {repo_count}/{len(own)} dépôts publics hors forks"
    projects = sorted(
        (repo for repo in own if repo["name"].lower() != login.lower()),
        key=lambda repo: (repo["name"] == PROJECT, repo["stargazers_count"], repo["pushed_at"] or ""),
        reverse=True,
    )[:3]
    projects_display = [
        row(213 + shift + index * 24, repo["name"][:42], repo["language"] or "")
        for index, repo in enumerate(projects)
    ]

    contact_rows, contact_end = formatted_rows(
        548 + shift,
        [("GitHub", f"github.com/{login}")] + [(label, value) for label, value, _ in contacts],
    )
    height = contact_end + 4
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="{height}" viewBox="0 0 1024 {height}" '
        'role="img" aria-labelledby="title description">',
        f'<title id="title">Profil GitHub de {escape(login)}</title>',
        f'<desc id="description">{len(repos)} dépôts publics, {stars} étoiles reçues, '
        f'{profile["followers"]} abonnés. {escape(scope)}.</desc>',
        f'<rect x="1" y="1" width="1022" height="{height - 2}" rx="20" fill="{bg}" stroke="{border}"/>',
        f'<rect x="24" y="24" width="254" height="{height - 48}" rx="14" fill="{panel}" stroke="{border}"/>',
        '<g font-family="Consolas, Menlo, monospace" xml:space="preserve">',
        text(48, 61, "$ whoami", accent, 17, 700),
        f'<line x1="48" y1="79" x2="254" y2="79" stroke="{border}"/>',
        *art,
        text(48, 350, "PIERRICK", fg, 24, 700),
        text(48, 380, "BERTHE", fg, 24, 700),
        text(48, 423, f"@{login}", muted, 15),
        f'<line x1="48" y1="{height - 75}" x2="254" y2="{height - 75}" stroke="{border}"/>',
        text(48, height - 46, f"GitHub depuis {profile['created_at'][:4]}", muted, 14),
        text(304, 59, f"{login}@github", fg, 25, 700),
        details_rows,
        section(178 + shift, "PROJETS PUBLICS"),
        *projects_display,
        section(304 + shift, "STATISTIQUES GITHUB"),
        metrics,
        text(304, 469 + shift, scope, muted, 13),
        section(522 + shift, "CONTACT"),
        contact_rows,
        "</g>",
        "</svg>",
    ]
    return "\n".join(parts) + "\n"


def main():
    details, contacts = profile_details()
    user_path = f"users/{quote(LOGIN, safe='')}"
    _, profile = api(user_path)
    repos = public_repos(user_path)
    own = [repo for repo in repos if not repo["fork"]]
    with ThreadPoolExecutor(max_workers=4) as pool:
        history = list(pool.map(lambda repo: activity(repo, profile["id"]), own))
    for theme in PALETTES:
        (OUT / f"stats-{theme}.svg").write_text(card(theme, profile, repos, history, details, contacts), encoding="utf-8")
    update_readme_links(contacts)
    print(f"Images générées. Historique disponible pour {sum(row is not None for row in history)}/{len(own)} dépôts.")


if __name__ == "__main__":
    main()
