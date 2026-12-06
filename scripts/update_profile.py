"""Refresh the public data displayed on HansJack's GitHub profile."""

import base64
import json
from datetime import date, timedelta
from functools import lru_cache
from html import escape
from math import log1p
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[1]
GITHUB_USER = "TGU-HansJack"
AFDIAN_SLUG = "vscn-studio"
PALETTES = {
    "light": ("#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"),
    "dark": ("#212830", "#0e4429", "#006d32", "#26a641", "#39d353"),
}


def fetch(url):
    request = Request(url, headers={"User-Agent": f"{GITHUB_USER}-profile"})
    with urlopen(request, timeout=30) as response:
        return response.read()


def stats_card(endpoint, theme, options, expected_stat):
    params = {
        "username": GITHUB_USER,
        "locale": "cn",
        "theme": "github_dark" if theme == "dark" else "default",
        "bg_color": "00000000",
        "hide_border": "true",
        "disable_animations": "true",
        **options,
    }
    data = fetch(f"https://github-stats-extended.vercel.app/{endpoint}?{urlencode(params)}")
    svg = ElementTree.fromstring(data)
    if svg.find(f".//*[@data-testid='{expected_stat}']") is None:
        raise ValueError(f"Statistics service returned a card without {expected_stat}")
    return data


def contributions():
    url = f"https://github-contributions-api.jogruber.de/v4/{GITHUB_USER}?y=last"
    records = json.loads(fetch(url))["contributions"]
    days = {}
    for record in records:
        day = date.fromisoformat(record["date"])
        count, level = record["count"], record["level"]
        if day in days or count < 0 or level not in range(5):
            raise ValueError(f"Invalid contribution data for {day}")
        days[day] = (count, level)
    if len(days) < 365 or (max(days) - min(days)).days + 1 != len(days):
        raise ValueError("The contribution calendar is incomplete")
    return days


def column_shape(height):
    # One isometric tile. Its two visible sides shade the inherited top color.
    return (
        f'<g id="h{height}">'
        f'<path d="M0 {-height}l12 -3 7 5v{height}l-12 3 -7 -5z"/>'
        f'<path fill="#000" opacity=".22" d="M0 {-height}l7 5v{height}l-7 -5z"/>'
        f'<path fill="#000" opacity=".12" d="M7 {5-height}l12 -3v{height}l-12 3z"/>'
        '</g>'
    )


def calendar_svg(days, theme):
    first, last = min(days), max(days)
    first_sunday = first - timedelta(days=(first.weekday() + 1) % 7)
    weeks = (last - first_sunday).days // 7 + 1
    counts = [count for count, _ in days.values()]
    peak = log1p(max(counts)) or 1
    heights = {count: 2 + round(52 * log1p(count) / peak) for count in set(counts)}
    baseline = 70 + (weeks - 1) * 3
    width, height = weeks * 14 + 100, baseline + 74
    palette = PALETTES[theme]
    ink, muted, background = (
        ("#e6edf3", "#9198a1", "#0d1117") if theme == "dark"
        else ("#1f2328", "#59636e", "#ffffff")
    )
    total = sum(counts)
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" '
        'aria-labelledby="title description" font-family="system-ui, sans-serif">',
        f'<title id="title">{GITHUB_USER} 的 3D 贡献日历</title>',
        f'<desc id="description">{first} 至 {last} 共 {total} 次贡献。每根柱子代表一天，柱高随贡献次数增加。</desc>',
        '<defs>',
        *(column_shape(h) for h in sorted(set(heights.values()))),
        '</defs>',
        f'<rect width="100%" height="100%" rx="8" fill="{background}"/>',
        f'<text x="24" y="34" fill="{ink}" font-size="21" font-weight="600">{total:,} 次贡献</text>',
        f'<text x="24" y="55" fill="{muted}" font-size="13">{first} – {last}</text>',
    ]
    month_labels = []
    # Draw the most distant weeks first so taller columns overlap correctly.
    for week in reversed(range(weeks)):
        for weekday in range(7):
            day = first_sunday + timedelta(weeks=week, days=weekday)
            if day not in days:
                continue
            count, level = days[day]
            x = 24 + week * 14 + weekday * 8
            y = baseline - week * 3 + weekday * 6
            svg.append(
                f'<use xlink:href="#h{heights[count]}" x="{x}" y="{y}" fill="{palette[level]}">'
                f'<title>{day} · {count} 次贡献</title></use>'
            )
            if day.day == 1:
                month_labels.append(
                    f'<text x="{77 + week * 14}" y="{baseline - week * 3 + 55}">{day.month}月</text>'
                )
    svg.extend([f'<g fill="{muted}" font-size="10">', *month_labels, '</g>'])
    legend_x, legend_y = width - 122, height - 19
    svg.append(f'<g transform="translate({legend_x} {legend_y})" fill="{muted}" font-size="11">')
    svg.append('<text x="-5" y="0" text-anchor="end">少</text>')
    for i, color in enumerate(palette):
        svg.append(f'<rect x="{i * 15}" y="-10" width="12" height="12" rx="2" fill="{color}"/>')
    svg.extend(['<text x="78" y="0">多</text>', '</g>', '</svg>'])
    return ("\n".join(svg) + "\n").encode()


def afdian(endpoint, **params):
    url = f"https://afdian.com/api/{endpoint}?{urlencode(params)}"
    result = json.loads(fetch(url))
    if result["ec"] != 200:
        raise ValueError(f"Afdian {endpoint}: {result.get('em')}")
    return result["data"]


def public_sponsors(creator_id):
    people = {}
    page = 1
    while True:
        data = afdian("creator/get-sponsors", user_id=creator_id, page=page)
        previous_count = len(people)
        for person in data["list"]:
            people.setdefault(person["user_id"], person)
        if not int(data["has_more"]):
            return list(people.values())
        if len(people) == previous_count:
            raise ValueError(f"Afdian sponsor pagination stalled on page {page}")
        page += 1


@lru_cache(maxsize=10)
def portrait(url):
    data = fetch(url)
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Afdian did not return a PNG thumbnail")
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def sponsors_svg():
    creator = afdian("user/get-profile-by-slug", url_slug=AFDIAN_SLUG)["user"]
    people = []
    if creator["creator"]["show_sponsor_list"] == 1:
        people = public_sponsors(creator["user_id"])

    columns, cell_width, row_height = 5, 108, 80
    width = columns * cell_width
    rows = (len(people) + columns - 1) // columns
    height = max(1, rows * row_height)
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title">',
        '<title id="title">在爱发电支持 VSCN Studio 的朋友</title>',
        '<style>text { font: 12px system-ui, sans-serif; fill: #59636e } '
        '@media (prefers-color-scheme: dark) { text { fill: #b1bac4 } }</style>',
        '<defs><clipPath id="portrait"><circle r="23"/></clipPath></defs>',
    ]
    for index, person in enumerate(people):
        row, col = divmod(index, columns)
        row_size = min(columns, len(people) - row * columns)
        x = (width - row_size * cell_width) // 2 + col * cell_width + cell_width // 2
        y = row * row_height + 27
        name = escape(person["name"])
        svg.append(f'<g transform="translate({x} {y})" text-anchor="middle"><title>{name}</title>')
        avatar = urlsplit(person.get("avatar") or "")
        if avatar.scheme == "https" and (avatar.hostname or "").endswith(".afdiancdn.com"):
            thumbnail = avatar._replace(query="imageView2/1/w/96/h/96/format/png", fragment="")
            svg.append(
                f'<image x="-23" y="-23" width="46" height="46" clip-path="url(#portrait)" '
                f'xlink:href="{portrait(thumbnail.geturl())}"/>'
            )
        else:
            svg.append('<circle r="23" fill="#e8e2f5"/>')
            svg.append(f'<text y="4">{escape(person["name"][:1])}</text>')
        # A long display name stays inside its cell. The title keeps the full name.
        svg.append(f'<svg x="-52" y="27" width="104" height="20"><text x="52" y="14">{name}</text></svg></g>')
    svg.append('</svg>')
    return ("\n".join(svg) + "\n").encode()


def main():
    days = contributions()
    files = {}
    for theme in PALETTES:
        files[f"assets/calendar-{theme}.svg"] = calendar_svg(days, theme)
        files[f"assets/stats-{theme}.svg"] = stats_card(
            "api", theme, {"show_icons": "true", "include_all_commits": "true"}, "commits"
        )
        files[f"assets/languages-{theme}.svg"] = stats_card(
            "api/top-langs", theme, {"layout": "compact", "langs_count": "6"}, "lang-name"
        )
    files["assets/sponsors.svg"] = sponsors_svg()

    # Publish only after all providers have returned usable data.
    (ROOT / "assets").mkdir(exist_ok=True)
    for name, data in files.items():
        (ROOT / name).write_bytes(data)


if __name__ == "__main__":
    main()
