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
    counts = Counter(s.hour // 6 for s in dates)
    total = len(dates)
    day_count = counts[1] + counts[2]
    night_count = total - day_count
    label = ("Daytime" if day_count > night_count else "Night owl" if night_count > day_count
             else "Even split" if total else "No commits yet")
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 365" width="840" height="365">',
           f'<title>{total} public project commits over 365 days · {label} · UTC+8</title>',
           '<style>text{font-family:system-ui,sans-serif;fill:#526780;font-size:14px}.lead{font-size:19px;font-weight:600;fill:#223e59}.sub{font-size:13px}.value{font-weight:600;font-variant-numeric:tabular-nums;fill:#304d6a}.paper{fill:#f7f9fc}.empty{fill:#e2e9f1}.line{stroke:#d5dfeb}@media(prefers-color-scheme:dark){text{fill:#afc0d2}.lead,.value{fill:#deebfa}.paper{fill:#101a26}.empty{fill:#223143}.line{stroke:#324357}}</style>',
           '<rect class="paper" width="840" height="365" rx="16"/>']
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
    out.append('<path d="M24 205H816" class="line"/>')
    text(24, 235, label, "lead")
    text(815, 235, f"06–18 h  ·  {day_count} daytime     /     18–06 h  ·  {night_count} nighttime    (UTC+8)", "sub", "end")
    for i, (key, name, hour) in enumerate(((1, "Morning", "06–12"), (2, "Afternoon", "12–18"),
                                            (3, "Evening", "18–24"), (0, "Late night", "00–06"))):
        y = 263 + i * 26
        text(24, y, name, "value")
        text(137, y, hour)
        pct = counts[key] / max(1, total)
        out.append(f'<rect x="217" y="{y-10}" width="465" height="10" rx="5" class="empty"/>')
        if pct:
            color = "#558ab4" if key in (1, 2) else "#817cba"
            out.append(f'<rect x="217" y="{y-10}" width="{465*pct:.2f}" height="10" rx="5" fill="{color}"/>')
        text(726, y, counts[key], "value", "end")
        text(814, y, f"{pct:.1%}", "value", "end")
    return "\n".join(out + ["</svg>", ""])


if __name__ == "__main__":
    now = datetime.now(TZ)
    start = (now - DAY * 364).replace(hour=0, minute=0, second=0, microsecond=0)
    Path("assets/activity.svg").write_text(render(public_commits(start, now), now.date()), encoding="utf-8")
