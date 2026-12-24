# -*- coding: utf-8 -*-
"""おじレンジャー名簿。note の公開情報を読むだけ。投稿・ログインはしない。
使い方: python -I build.py  → index.html を作る。戦士を足すときは members.json に1行。
合言葉: 環境変数 OJI_PASS、なければ passphrase.txt(なければ自動で作る。公開の置き場には入れない)。
巡回リストは合言葉で暗号にしてページに入れる(AES-GCM)。
"""
import base64, datetime, html, json, os, re, secrets, time, urllib.request
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

HERE = os.path.dirname(os.path.abspath(__file__))
ME = 'forty_new_life'  # ナタさん
ITER = 600000
ANNOUNCED = 17  # 2026-12-25 時点でナタさんが発表済みの番号
JST = datetime.timezone(datetime.timedelta(hours=9))


def get(u):
    for _ in range(3):
        try:
            req = urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'})
            d = json.load(urllib.request.urlopen(req, timeout=30))
            time.sleep(.3)
            return d['data']
        except Exception:
            time.sleep(1.5)
    print('取得できず:', u)
    return None


def recent(u):
    d = get(f'https://note.com/api/v2/creators/{u}/contents?kind=note&page=1')
    ns = [n for n in (d or {}).get('contents', []) if n.get('publishAt')]
    return sorted(ns, key=lambda n: n['publishAt'], reverse=True)


def comments(key):
    """記事の公開コメント(返信は読まない)。取れなければ None"""
    out, p = [], 1
    while p and p < 20:
        for _ in range(3):
            try:
                req = urllib.request.Request(
                    f'https://note.com/api/v3/notes/{key}/note_comments?page={p}',
                    headers={'User-Agent': 'Mozilla/5.0'})
                r = json.load(urllib.request.urlopen(req, timeout=30))
                break
            except Exception:
                time.sleep(1.5)
        else:
            return None
        time.sleep(.3)
        out += r.get('data') or []
        p = r.get('next_page')
    return out


def text_of(n):
    if isinstance(n, str):
        return n
    if n.get('type') == 'text':
        return n.get('value', '')
    return ''.join(text_of(c) for c in n.get('children', []))


def announced():
    """ナタさんの記事の題名の「第N の戦士」「N番目の戦士」から、発表済みの番号を拾う"""
    out = set(range(1, ANNOUNCED + 1))
    for page in range(1, 30):
        d = get(f'https://note.com/api/v2/creators/{ME}/contents?kind=note&page={page}')
        if d is None:
            raise SystemExit('ナタさんの記事が取れないので、今回は更新しません')
        for n in d.get('contents', []):
            title = n.get('name') or ''
            if 'おじレンジャー' in title or 'リスペクト企画' in title:
                out |= {int(a or b) for a, b in re.findall(r'第\s*(\d+)\s*の戦士|(\d+)\s*番目の戦士', title)}
        old = [n for n in d.get('contents', []) if (n.get('publishAt') or '9') < '2026-12-24']
        if d.get('isLastPage') or old:
            return out
    return out


def passphrase():
    if os.environ.get('OJI_PASS'):
        return os.environ['OJI_PASS']
    if os.environ.get('GITHUB_ACTIONS'):
        raise SystemExit('合言葉(Secrets の OJI_PASS)が設定されていません')
    path = os.path.join(HERE, 'passphrase.txt')
    if not os.path.exists(path):
        words = 'あさひ こかげ ほしぞら まどべ こうちゃ しおかぜ たんぽぽ ゆうやけ こみち はなび'.split()
        kana = '-'.join(secrets.choice(words) for _ in range(3))
        open(path, 'w', encoding='utf-8').write(f'{kana}-{secrets.randbelow(9000) + 1000}\n')
    return open(path, encoding='utf-8').read().strip()


def encrypt(obj, pw):
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(hashes.SHA256(), 32, salt, ITER).derive(pw.encode('utf-8'))
    ct = AESGCM(key).encrypt(iv, json.dumps(obj, ensure_ascii=False).encode('utf-8'), None)
    b = lambda x: base64.b64encode(x).decode()
    return {'salt': b(salt), 'iv': b(iv), 'ct': b(ct), 'iter': ITER}


e = html.escape
now = datetime.datetime.now(JST)
members = json.load(open(os.path.join(HERE, 'members.json'), encoding='utf-8'))
# 発表前の戦士は、置き場で名前が丸見えにならないように文字を変えてしまってある
members = [json.loads(base64.b64decode(m['hidden'])) if 'hidden' in m else m for m in members]
names = {m['urlname'] for m in members}
out = announced()
members = [m for m in members if m['no'] in out]
cards, patrol, missing = [], [], 0

for m in members:
    u = m['urlname']
    c = get(f'https://note.com/api/v2/creators/{u}') or {}
    ns = recent(u)
    last = ns[0] if ns else None
    missing += not c or not last
    follow = ''
    if c.get('showFollowCount'):
        follow = f"フォロワー {c.get('followerCount', 0):,}　フォロー {c.get('followingCount', 0):,}"
    latest, ts, new = '<p class="who">最新記事が取れませんでした</p>', '', ''
    if last:
        at = datetime.datetime.fromisoformat(last['publishAt'])
        ts = last['publishAt']
        url = f"https://note.com/{u}/n/{last['key']}"
        if now - at < datetime.timedelta(hours=24):
            new = '<span class="new">新着</span>'
        latest = (f'<a class="read" href="{url}" target="_blank" rel="noopener">{e(last.get("name") or "(題名なし)")}</a>'
                  f'<p class="who">{at.month}/{at.day} {at:%H:%M}　スキ {last.get("likeCount", 0)}　コメント {last.get("commentCount", 0)}</p>')
        if u != ME:
            cs = comments(last['key'])
            done = None if cs is None else any(x.get('user', {}).get('urlname') == ME for x in cs)
            patrol.append({'urlname': u, 'name': c.get('nickname') or m['name'],
                           'icon': c.get('profileImageUrl', ''), 'likes': last.get('likeCount', 0), 'title': last.get('name') or '(題名なし)',
                           'url': url, 'at': ts, 'done': done})
    cards.append(f'''<li class="card" data-u="{e(u)}" data-at="{ts}" data-no="{m['no']}">
 <span class="no">第{m['no']}の戦士 {new}</span>
 <img src="{e(c.get('profileImageUrl', ''))}" alt="" loading="lazy">
 <h2>{e(m['name'])}</h2>
 <p class="who">{e(c.get('nickname', u))}</p>
 <p class="who">{follow}</p>
 <span class="label">最新記事</span>
 {latest}
 <a class="prof" href="https://note.com/{u}" target="_blank" rel="noopener">noteのページへ ↗</a>
</li>''')

cards.append(f'''<li class="card empty" data-at="" data-no="{len(members) + 1}"><span class="no">第{len(members) + 1}の戦士</span>
 <div class="seat">？</div></li>''')

# 「入る！」: ナタさんの最近の記事5本のコメントから、まだ戦士でない人
join, seen = [], set()
for n in recent(ME)[:5]:
    for x in comments(n['key']) or []:
        u = x.get('user', {}).get('urlname')
        body = text_of(x.get('comment') or {})
        if u and u not in names and u not in seen and ('入る！' in body or '入る!' in body):
            seen.add(u)
            join.append({'name': x['user'].get('nickname', u), 'text': body[:80],
                         'url': f"https://note.com/{ME}/n/{n['key']}"})

if missing > 3:
    raise SystemExit(f'{missing}人分の情報が取れないので、今回は更新しません')

secret = encrypt({'patrol': sorted(patrol, key=lambda p: p['at'], reverse=True), 'join': join}, passphrase())

page = open(os.path.join(HERE, 'template.html'), encoding='utf-8').read()
page = (page.replace('__UPDATED__', now.strftime('%Y-%m-%d %H:%M'))
            .replace('__SECRET__', json.dumps(secret))
            .replace('__CARDS__', '\n'.join(cards)))
open(os.path.join(HERE, 'index.html'), 'w', encoding='utf-8').write(page)
done = sum(p['done'] is True for p in patrol)
print('戦士', len(members), '/ 巡回対象', len(patrol), '/ コメント済み', done,
      '/ 不明', sum(p['done'] is None for p in patrol), '/ 入る候補', len(join))
