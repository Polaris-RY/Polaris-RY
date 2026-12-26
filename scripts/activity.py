"""Refresh time-of-day and weekday summaries for public project commits."""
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
