"""Generate a rolling calendar and local-time histogram from public project commits."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import json
import os

OWNER = "Polaris-RY"
TZ = timezone(timedelta(hours=8))
DAY = timedelta(days=1)


def pages(endpoint, **params):
    for page in range(1, 1001):
        query = urlencode(dict(params, page=page, per_page=100))
        req = Request("https://api.github.com/" + endpoint + "?" + query, headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + os.environ["GH_TOKEN"],
            "User-Agent": "Polaris-profile"
        })
        with urlopen(req, timeout=30) as response:
            rows = json.load(response)
        yield from rows
        if len(rows) < 100:
            return
    raise RuntimeError("Pagination limit reached")


def public_commits(start, end):
    seen = set()
    for repo in pages(f"users/{OWNER}/repos", type="owner"):
        if repo["private"] or repo["name"].lower() == OWNER.lower():
            continue
        try:
            for item in pages(f"repos/{repo['full_name']}/commits", author=OWNER,
                              sha=repo["default_branch"], since=start.isoformat(),
                              until=end.isoformat()):
                if item["sha"] in seen or (item.get("author") or {}).get("login", "").lower() != OWNER.lower():
                    continue
                seen.add(item["sha"])
                stamp = item["commit"]["committer"]["date"]
                yield datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(TZ)
        except HTTPError as error:
            if error.code != 409:  # Empty repository
                raise


def render(stamps, today):
    first = today - 364 * DAY
    dates = [s for s in stamps if first <= s.date() <= today]
    days = Counter(s.date() for s in dates)
    total = len(dates)
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 205" width="840" height="205">',
           f'<title>{total} public project commits over 365 days · UTC+8</title>',
           '<style>text{font-family:system-ui,sans-serif;fill:#526780;font-size:14px}.lead{font-size:19px;font-weight:600;fill:#223e59}.sub{font-size:13px}.value{font-weight:600;font-variant-numeric:tabular-nums;fill:#304d6a}.paper{fill:#f7f9fc}.empty{fill:#e2e9f1}.line{stroke:#d5dfeb}@media(prefers-color-scheme:dark){text{fill:#afc0d2}.lead,.value{fill:#deebfa}.paper{fill:#101a26}.empty{fill:#223143}.line{stroke:#324357}}</style>',
           '<rect class="paper" width="840" height="205" rx="16"/>']
    def text(x, y, value, cls="sub", anchor="start"):
        out.append(f'<text x="{x}" y="{y}" class="{cls}" text-anchor="{anchor}">{value}</text>')

    text(24, 34, f"{total} commits · {len(days)} active days", "lead")
    text(815, 34, f"{first:%d %b %Y} – {today:%d %b %Y}", "sub", "end")
    monday = first - first.weekday() * DAY
    last_label = -4
    paths = [""] * 5
    scale = [None, "#aac5de", "#7da9ce", "#487fac", "#245881"]
    for n in range(365):
        d = first + n * DAY
        week = (d - monday).days // 7
        x, y = 72 + week * 14, 68 + d.weekday() * 14
        if d.day == 1 and week - last_label >= 3 and week <= 50:
            text(x, 58, d.strftime("%b"))
            last_label = week
        k = sum(days[d] >= level for level in (1, 2, 4, 8))
        paths[k] += f"M{x} {y}h11v11h-11Z"
    for k, path in enumerate(paths):
        if path:
            fill = f'fill="{scale[k]}"' if k else 'class="empty"'
            out.append(f'<path {fill} d="{path}"/>')
    for i, name in enumerate(("Mon", "Wed", "Fri", "Sun")):
        text(24, 79 + i * 28, name)
    text(24, 188, "Public projects · default branches")
    text(620, 188, "Less")
    for i, color in enumerate(scale):
        fill = f'fill="{color}"' if i else 'class="empty"'
        out.append(f'<rect x="{660+i*20}" y="177" width="12" height="12" rx="2" {fill}/>')
    text(767, 188, "More")
    return "\n".join(out + ["</svg>", ""])


START = "<!-- commit-rhythm:start -->"
END = "<!-- commit-rhythm:end -->"


def rhythm(dates):
    counts = Counter(s.hour // 6 for s in dates)
    weekdays = Counter(s.weekday() for s in dates)
    total = len(dates)
    daytime = counts[1] + counts[2]
    heading = ("I'm a Night Owl 🦉" if daytime * 2 < total else
               "I'm an Early Bird 🐤" if daytime * 2 > total else
               "Day and night are tied 🌓" if total else "No commits yet")
    names = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
    peaks = [name for i, name in enumerate(names) if weekdays[i] == max(weekdays.values(), default=0)]
    peak = ("I'm Most Productive on " + " and ".join(peaks) if total and len(peaks) <= 2
            else "Commits by weekday")

    def row(name, n, icon=""):
        fraction = n / max(total, 1)
        filled = int(25 * fraction + 0.5)
        bar = "█" * filled + "░" * (25 - filled)
        label = (icon + " " if icon else "") + name.ljust(17 if icon else 20)
        unit = "commit" if n == 1 else "commits"
        return f"{label}{n:>4} {unit:<7}      {bar}   {fraction:6.2%}"

    slots = ((1, "Morning", "🌞"), (2, "Daytime", "🌆"),
             (3, "Evening", "🌃"), (0, "Night", "🌙"))
    lines = [START, "", f"**{heading}**", "", "```text"]
    lines.extend(row(name, counts[k], icon) for k, name, icon in slots)
    lines.extend(["```", "", f"**📅 {peak}**", "", "```text"])
    lines.extend(row(name, weekdays[i]) for i, name in enumerate(names))
    return "\n".join(lines + ["```", "", END])


def update_readme(source, dates):
    if source.count(START) != 1 or source.count(END) != 1:
        raise ValueError("Expected one marked stats section")
    before, tail = source.split(START)
    _, after = tail.split(END)
    return before + rhythm(dates) + after


if __name__ == "__main__":
    now = datetime.now(TZ)
    start = (now - DAY * 364).replace(hour=0, minute=0, second=0, microsecond=0)
    dates = [s for s in public_commits(start, now) if start <= s <= now]
    readme = Path("README.md")
    readme.write_text(update_readme(readme.read_text(encoding="utf-8"), dates), encoding="utf-8")
    Path("assets/activity.svg").write_text(render(dates, now.date()), encoding="utf-8")
