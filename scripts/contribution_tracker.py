import collections
import datetime as dt
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from urllib.error import HTTPError

USER = os.environ['TRACKER_LOGIN'].lower()
TOKEN = os.environ['TRACKER_TOKEN']
PRIVATE = {x.strip().lower() for x in os.getenv('TRACKER_PRIVATE_REPOS', '').split(',') if x.strip()}
TODAY = dt.datetime.now(dt.timezone.utc).date()
START = TODAY - dt.timedelta(days=364)


def pages(path, **params):
    url = 'https://api.github.com' + path + '?' + urlencode({'per_page': 100, **params})
    while url:
        req = Request(url, headers={'Authorization': 'Bearer ' + TOKEN, 'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'})
        try:
            with urlopen(req, timeout=60) as res:
                yield from json.load(res)
                links = res.headers.get('Link', '')
        except HTTPError as exc:
            if exc.code == 409 and path.endswith('/commits'):
                return
            raise RuntimeError(f'GitHub API failed: HTTP {exc.code}') from None
        url = next((p.split(';')[0].strip()[1:-1] for p in links.split(',') if 'rel="next"' in p), None)


def collect():
    seen = set()
    days = collections.Counter()
    for repo in pages('/user/repos', affiliation='owner,collaborator,organization_member', visibility='all'):
        name = repo['full_name']
        if name.lower() == f'{USER}/{USER}' or (repo['private'] and name.lower() not in PRIVATE):
            continue
        base = '/repos/' + name
        heads = {b['commit']['sha'] for b in pages(base + '/branches')}
        for head in heads:
            for c in pages(base + '/commits', sha=head, author=USER, since=START.isoformat()+'T00:00:00Z'):
                if c['sha'] in seen or (c.get('author') or {}).get('login', '').lower() != USER:
                    continue
                seen.add(c['sha'])
                day = dt.datetime.fromisoformat(c['commit']['author']['date'].replace('Z', '+00:00')).date()
                if START <= day <= TODAY:
                    days[day] += 1
    return days


def render(days, dark):
    bg, fg, empty = ('#0d1117','#c9d1d9','#161b22') if dark else ('#ffffff','#24292f','#ebedf0')
    colors = [empty, '#0e4429','#006d32','#26a641','#39d353'] if dark else [empty,'#9be9a8','#40c463','#30a14e','#216e39']
    first = START - dt.timedelta(days=(START.weekday()+1)%7)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="760" height="150" viewBox="0 0 760 150"><rect width="760" height="150" rx="8" fill="{bg}"/>', f'<text x="12" y="20" fill="{fg}" font-size="13" font-family="Arial">All-branch commits: {sum(days.values())} | Last 365 days (UTC)</text>']
    for i in range((TODAY-first).days+1):
        day = first + dt.timedelta(days=i)
        if day < START: continue
        n = days[day]
        level = 0 if not n else 1 if n < 3 else 2 if n < 6 else 3 if n < 10 else 4
        x, y = 38+i//7*13, 44+i%7*13
        if day.day == 1 or day == START:
            parts.append(f'<text x="{x}" y="36" fill="{fg}" font-size="9" font-family="Arial">{day:%b}</text>')
        parts.append(f'<rect x="{x}" y="{y}" width="10" height="10" rx="2" fill="{colors[level]}"><title>{day}: {n} commits</title></rect>')
    parts.append('</svg>')
    return ''.join(parts)


if __name__ == '__main__':
    days = collect()
    Path('assets').mkdir(exist_ok=True)
    for theme in ('dark','light'):
        Path(f'assets/contributions-{theme}.svg').write_text(render(days, theme == 'dark'), encoding='utf-8')

    Path('data').mkdir(exist_ok=True)
    summary = {'start': START.isoformat(), 'end': TODAY.isoformat(), 'total': sum(days.values()), 'days': {d.isoformat(): n for d, n in sorted(days.items())}}
    Path('data/activity-summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
