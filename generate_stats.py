"""Generate the light and dark GitHub profile cards from public GitHub data."""

import json
import os
from calendar import monthrange
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from textwrap import wrap
from html import escape
from pathlib import Path
from time import sleep
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

LOGIN = os.environ.get("PROFILE_LOGIN") or "pierrickBERTHE"
OUT = Path(__file__).resolve().parent
HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "profile-stats"}
if token := os.environ.get("GH_TOKEN"):
    HEADERS["Authorization"] = f"Bearer {token}"

# Portrait ASCII réalisé à partir de la photo de profil GitHub.
PORTRAIT = (
    "         .:r5MM#B9SA.",
    "        ih9@@@@@@@&&&Mr",
    "       G@@&BSGAhMSB&@@&H,",
    "      r@SAs;,.. .:isAM&@B:",
    "      #&A;:,.   .,:;r5#@@#",
    "      9&A;,,.  ,iriir2B&@@i",
    "      9@33MH3i,AhM3332S@@@A",
    "      M&2533Ai.sss35Xs2@@@i",
    "      ,M;,,,:::i:,,,,;r9S3",
    "       A:. .:,:i;.  ,;X9hA",
    "       ::,,:rXX2s:,,,;rsXi",
    "        :::iririrr;::;is:",
    "        .;:isi;;ss;:;ir2",
    "         :;;:isr;;;irsX",
    "           ri:::isXXXXX,",
    "           :sXAA22Xsrr,.",
    "            iiiiiiii;..",
    "           ,;;;;;;::,.",
    "          ..s;;;;:,,.",
    "           .:Aii;,,",
)


PALETTES = {
    "dark": ("#101720", "#192430", "#314251", "#f0f5f9", "#a9bed1", "#66e4ce", "#ffd58a", "#ff9c9b"),
    "light": ("#f8fafc", "#e7eef5", "#9eb0c0", "#132438", "#465d70", "#006e61", "#814400", "#a32737"),
}


def api(path, headers=HEADERS):
    request = Request(f"https://api.github.com/{path}", headers=headers)
    with urlopen(request, timeout=20) as response:
        if response.status in (202, 204):
            return response.status, None
        return response.status, json.load(response)


def private_repo_count(login):
    token = os.environ.get("PROFILE_PRIVATE_REPOS_TOKEN", "").strip()
    if not token:
        return 12  # Last confirmed count from the authenticated GitHub account.

    headers = {**HEADERS, "Authorization": f"Bearer {token}"}
    _, account = api("user", headers=headers)
    if account["login"].casefold() != login.casefold():
        raise SystemExit("PROFILE_PRIVATE_REPOS_TOKEN must belong to the profile owner.")
    count = account.get("owned_private_repos")
    if not isinstance(count, int):
        raise SystemExit("PROFILE_PRIVATE_REPOS_TOKEN needs the read:user scope.")
    return count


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
    month_end = monthrange(today.year, today.month)[1]
    period = today
    if today.day < min(birth_date.day, month_end):
        period = today.replace(day=1) - timedelta(days=1)

    months_elapsed = (period.year - birth_date.year) * 12 + period.month - birth_date.month
    years, months = divmod(months_elapsed, 12)
    last_month_end = monthrange(period.year, period.month)[1]
    anchor = period.replace(day=min(birth_date.day, last_month_end))
    days = (today - anchor).days
    year_unit = "an" if years == 1 else "ans"
    day_unit = "jour" if days == 1 else "jours"
    return f"{years} {year_unit}, {months} mois et {days} {day_unit}"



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
        details["uptime"] = uptime(birthday, today)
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


def card(theme, profile, repos, history, details, contacts, private_repos):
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
            for index, line in enumerate(wrap(value, width=50)):
                rows.append(text(304, y, label if index == 0 else "", muted, 16))
                rows.append(text(988, y, line, fg, 16, anchor="end"))
                y += 26
        return "".join(rows), y

    def row(y, label, value, value_color=fg):
        value = str(value)
        if len(value) > 42:
            value = value[:41] + "…"
        return text(304, y, label, muted) + text(988, y, value, value_color, anchor="end")

    def section(y, title):
        return (
            f'<line x1="304" y1="{y-21}" x2="988" y2="{y-21}" stroke="{border}"/>'
            + text(304, y, title, accent, 15, 700)
        )

    art = [
        text(36, 106 + index * 12.8, line.replace(" ", "\u00a0"), accent, 13, 600)
        for index, line in enumerate(PORTRAIT)
    ]

    details_rows, details_end = formatted_rows(
        126,
        (
            ("Uptime", details["uptime"]),
            ("Langages.Code", top_languages),
            ("Langages.Réels", details["languages"]),
            ("Hobbies.Sport", details["sport"]),
            ("Hobbies.Culture", details["culture"]),
        ),
    )
    tool_rows, details_end = formatted_rows(
        details_end + 26,
        (
            ("OS", "Windows 11"),
            ("IDE", details["ide"]),
            ("Tools", "Docker · Git · GitHub Actions · uv · Poetry"),
            ("Data & OCR", "pandas · Jupyter · EasyOCR"),
            ("Machine Learning", "ML supervisé · Clustering · NLP · Computer Vision"),
            ("Testing & Writing", "pytest · Ruff"),
            ("Media", "FFmpeg · FFprobe"),
        ),
    )
    created_at = date.fromisoformat(profile["created_at"][:10]).strftime("%d/%m/%Y")
    account_row, details_end = formatted_rows(details_end + 26, (("Compte créé le", created_at),))
    stats_y = details_end + 28
    public_repos = len(repos)
    stars = sum(repo["stargazers_count"] for repo in repos)
    forks = sum(repo["forks_count"] for repo in repos)
    total_repos = number(public_repos + private_repos)
    repo_split = f"{total_repos} total · {number(public_repos)} public · {number(private_repos)} private"
    net_lines = f"{added - removed:+,}".replace(",", " ")
    metrics = (
        row(stats_y + 38, "Repositories", repo_split)
        + row(stats_y + 66, "Stars / forks received", f"{number(stars)} / {number(forks)}")
        + row(stats_y + 94, "Followers / following",
              f"{number(profile['followers'])} / {number(profile['following'])}")
        + row(stats_y + 122, "Repositories with commits / commits",
              f"{number(active)} / {number(commits)}" if repo_count else "Unavailable")
        + row(stats_y + 150, "Lines of Code on GitHub (net)", net_lines if repo_count else "Unavailable")
        + row(stats_y + 178, "Lines added across commits", f"+{number(added)}" if repo_count else "Unavailable", accent)
        + row(stats_y + 206, "Lines deleted across commits", f"−{number(removed)}" if repo_count else "Unavailable", red)
    )
    scope = f"Commits and lines · default branches of {repo_count}/{len(own)} public non-fork repos"
    contact_rows = [
        f'<line x1="48" y1="490" x2="254" y2="490" stroke="{border}"/>',
        text(48, 515, "CONTACT", accent, 15, 700),
    ]
    contact_y = 545
    for label, value, href in contacts:
        contact_rows.append(text(48, contact_y, label, muted, 13))
        display = urlsplit(href).path.rstrip("/").rsplit("/", 1)[-1] if label == "LinkedIn" else value
        for line in wrap(display, width=26, break_on_hyphens=False):
            contact_y += 19
            contact_rows.append(text(48, contact_y, line, fg, 13))
        contact_y += 30

    height = max(stats_y + 276, contact_y + 72)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="{height}" viewBox="0 0 1024 {height}" '
        'role="img" aria-labelledby="title description">',
        f'<title id="title">Profil GitHub de {escape(login)}</title>',
        f'<desc id="description">Portrait ASCII. {len(repos)} dépôts publics, {stars} étoiles reçues, '
        f'{profile["followers"]} abonnés. {escape(scope)}.</desc>',
        f'<rect x="1" y="1" width="1022" height="{height - 2}" rx="20" fill="{bg}" stroke="{border}"/>',
        f'<rect x="24" y="24" width="254" height="{height - 48}" rx="14" fill="{panel}" stroke="{border}"/>',
        '<g font-family="Consolas, Menlo, monospace" xml:space="preserve">',
        *art,
        text(48, 390, "PIERRICK", fg, 24, 700),
        text(48, 420, "BERTHE", fg, 24, 700),
        text(48, 463, f"@{login}", muted, 15),
        *contact_rows,
        f'<line x1="48" y1="{height - 75}" x2="254" y2="{height - 75}" stroke="{border}"/>',
        text(48, height - 46, f"GitHub depuis {profile['created_at'][:4]}", muted, 14),
        text(304, 59, f"{login}@github", fg, 25, 700),
        text(304, 88, "Data Scientist", accent, 18, 700),
        details_rows,
        tool_rows,
        account_row,
        section(stats_y, "GITHUB STATS"),
        metrics,
        text(304, stats_y + 237, scope, muted, 13),
        "</g>",
        "</svg>",
    ]
    return "\n".join(parts) + "\n"


def main():
    details, contacts = profile_details()
    user_path = f"users/{quote(LOGIN, safe='')}"
    _, profile = api(user_path)
    repos = public_repos(user_path)
    private_repos = private_repo_count(profile["login"])
    own = [repo for repo in repos if not repo["fork"]]
    with ThreadPoolExecutor(max_workers=4) as pool:
        history = list(pool.map(lambda repo: activity(repo, profile["id"]), own))
    for theme in PALETTES:
        (OUT / f"stats-{theme}.svg").write_text(card(theme, profile, repos, history, details, contacts, private_repos), encoding="utf-8")
    update_readme_links(contacts)
    print(f"Images générées. Historique disponible pour {sum(row is not None for row in history)}/{len(own)} dépôts.")


if __name__ == "__main__":
    main()
