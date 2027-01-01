#!/usr/bin/env python3
"""ポルノグラフィティ ライブ聴いたチェッカー データ自動更新スクリプト。

- ライブセトリ: LiveFans (https://www.livefans.jp/artists/170) の過去公演一覧から
  未登録の公演を探し、各公演ページのセットリストを取り込む。
- 楽曲: iTunes Search API (JP) で新譜を検知し、未登録曲を
  「新着（自動追加）」セクションへ追加する。

既存データ（曲ID・チェック状態に影響するもの）は変更しない。
取得に失敗した場合は何も書き換えずに非ゼロ終了する。

使い方:
    python3 scripts/update_data.py [--dry-run] [--html PATH]
"""

import argparse
import html as html_lib
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

USER_AGENT = (
    "pg-checker-updater/1.0 "
    "(personal fan site data updater; https://github.com/ebizo-gumi/pg-checker)"
)
REQUEST_INTERVAL_SEC = 1.5  # LiveFans への礼儀として間隔を空ける

LIVEFANS_ARTIST_ID = 170
ITUNES_ARTIST_ID = 546978158  # Porno Graffitti (JP store)
# 楽曲データは 56thシングル「THE REVO」(2025-11-19) まで手作業で整備済み。
# それ以前のリリースを走査すると旧曲の表記ゆれを誤って追加しかねないため、
# この日以降のリリースだけを新譜検知の対象にする。
SONG_RELEASE_CUTOFF = date(2025, 11, 20)
# 未登録公演を探す遡り幅。セトリ未投稿の公演を後から拾えるよう広めに取る。
LIVE_LOOKBACK_DAYS = 365
MAX_SEARCH_PAGES = 12

NEW_SONGS_SECTION_TITLE = "新着（自動追加）"


class FetchError(Exception):
    pass


def fetch(url: str) -> str:
    last_err = None
    for attempt in range(3):
        if attempt:
            time.sleep(REQUEST_INTERVAL_SEC * attempt)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError) as e:
            last_err = e
    raise FetchError(f"取得失敗: {url} ({last_err})")


# ── HTML 内データの読み取り ──────────────────────────────

LIVES_RE = re.compile(r"^const livesData = (\[.*\]);$", re.MULTILINE)
SONG_RE = re.compile(
    r"\{id:'((?:[^'\\]|\\.)*)',name:(?:'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\")"
)


def parse_lives(html_text: str) -> list:
    m = LIVES_RE.search(html_text)
    if not m:
        raise ValueError("livesData が見つかりません")
    return json.loads(m.group(1))


def parse_existing_songs(html_text: str) -> list:
    """sections 内の既存曲 (id, name) 一覧。"""
    songs = []
    for m in SONG_RE.finditer(html_text):
        sid = m.group(1)
        name = m.group(2) if m.group(2) is not None else m.group(3)
        name = name.replace("\\'", "'").replace('\\"', '"').replace("\\\\", "\\")
        songs.append((sid, name))
    return songs


# ── 曲名の正規化・照合 ───────────────────────────────────

def norm(name: str) -> str:
    s = unicodedata.normalize("NFKC", name).lower()
    s = re.sub(r"[\s　・。、！？!?～〜\-－_（）()\[\]「」『』【】\"'“”‘’]", "", s)
    return s


def base_name(name: str) -> str:
    """末尾の括弧書き（バージョン表記など）を落とした曲名。"""
    s = name.strip()
    while True:
        m = re.search(r"\s*[（(][^（）()]*[）)]\s*$", s)
        if not m:
            return s
        s = s[: m.start()].strip()


def name_keys(name: str) -> set:
    return {norm(name), norm(base_name(name))}


DERIVATIVE_PATTERNS = [
    r"instrumental", r"カラオケ", r"karaoke", r"off\s*vocal", r"オフボーカル",
    r"tv\s*size", r"tv-size", r"アニメサイズ", r"from the first take",
    r"\(\s*live\s*\)", r"-\s*live\b", r"ライブver", r"弾き語りver",
]


def is_derivative(track_name: str) -> bool:
    low = unicodedata.normalize("NFKC", track_name).lower()
    return any(re.search(p, low) for p in DERIVATIVE_PATTERNS)


# ── LiveFans ─────────────────────────────────────────────

def livefans_search_url(page: int) -> str:
    if page == 1:
        return f"https://www.livefans.jp/search/artist/{LIVEFANS_ARTIST_ID}?year=before&sort=e1"
    return (
        f"https://www.livefans.jp/search/artist/{LIVEFANS_ARTIST_ID}"
        f"/page:{page}?&year=before&sort=e1"
    )


def parse_search_page(page_html: str) -> list:
    """公演一覧ページから [(event_id, date), ...] を新しい順に返す。"""
    found = {}
    for m in re.finditer(r'href="/events/(\d+)"', page_html):
        eid = m.group(1)
        if eid in found:
            continue
        window = page_html[m.end(): m.end() + 800]
        dm = re.search(r"(\d{4})/(\d{2})/(\d{2})", window)
        if dm:
            found[eid] = date(int(dm.group(1)), int(dm.group(2)), int(dm.group(3)))
    return sorted(found.items(), key=lambda kv: kv[1], reverse=True)


def parse_event_page(page_html: str, event_id: str) -> dict:
    def hidden(field):
        vals = re.findall(
            r'name="data\[event\]\[' + field + r'\]" value="([^"]*)"', page_html
        )
        for v in vals:
            v = html_lib.unescape(v).strip()
            if v:
                return v
        return ""

    holding = hidden("holding_date")  # 例: 2026/12/31
    dm = re.match(r"(\d{4})/(\d{2})/(\d{2})", holding)
    if not dm:
        raise ValueError(f"event {event_id}: 開催日が取得できません")
    event_date = f"{dm.group(1)}-{dm.group(2)}-{dm.group(3)}"

    venue = ""
    vm = re.search(r"<address>(?:<a[^>]*>)?＠([^<]+)", page_html)
    if vm:
        venue = html_lib.unescape(vm.group(1)).strip()
    if not venue:
        venue = hidden("place_name")

    tour = hidden("tour")

    setlist = [
        html_lib.unescape(s).strip()
        for s in re.findall(r'<div class="ttl"><a href="/songs/\d+">(.*?)</a></div>', page_html)
    ]
    setlist = [s for s in setlist if s]

    return {
        "id": f"live_{event_id}",
        "date": event_date,
        "venue": venue,
        "tour": tour,
        "url": f"https://www.livefans.jp/events/{event_id}",
        "setlist": setlist,
    }


def fetch_new_lives(existing_lives: list, today: date):
    """未登録公演を取得する。戻り値: (追加する公演リスト, セトリ未投稿で見送った件数)"""
    known_ids = {l["id"] for l in existing_lives}
    latest_known = max((l["date"] for l in existing_lives), default="1970-01-01")
    window_start = date.fromisoformat(latest_known) - timedelta(days=LIVE_LOOKBACK_DAYS)

    candidates = []  # (event_id, date)
    seen = set()
    for page in range(1, MAX_SEARCH_PAGES + 1):
        if page > 1:
            time.sleep(REQUEST_INTERVAL_SEC)
        events = parse_search_page(fetch(livefans_search_url(page)))
        if not events:
            break
        for eid, edate in events:
            if eid in seen:
                continue
            seen.add(eid)
            if f"live_{eid}" in known_ids:
                continue
            if window_start <= edate <= today:
                candidates.append((eid, edate))
        if min(d for _, d in events) < window_start:
            break

    new_lives = []
    skipped_no_setlist = 0
    for eid, _edate in sorted(candidates, key=lambda kv: kv[1], reverse=True):
        time.sleep(REQUEST_INTERVAL_SEC)
        live = parse_event_page(fetch(f"https://www.livefans.jp/events/{eid}"), eid)
        if not live["setlist"]:
            skipped_no_setlist += 1
            continue
        new_lives.append(live)
    return new_lives, skipped_no_setlist


# ── iTunes ───────────────────────────────────────────────

def itunes_lookup(params: str) -> list:
    url = f"https://itunes.apple.com/lookup?{params}&country=JP"
    data = json.loads(fetch(url))
    return data.get("results", [])


def fetch_new_songs(existing_songs: list):
    """新譜の未登録曲を返す。戻り値: [{id,name,type,note}, ...]"""
    existing_keys = set()
    existing_ids = set()
    for sid, name in existing_songs:
        existing_ids.add(sid)
        existing_keys |= name_keys(name)

    albums = itunes_lookup(f"id={ITUNES_ARTIST_ID}&entity=album&limit=200")[1:]
    targets = []
    for alb in albums:
        rel = (alb.get("releaseDate") or "")[:10]
        if not rel or date.fromisoformat(rel) < SONG_RELEASE_CUTOFF:
            continue
        cname = alb.get("collectionName") or ""
        if re.search(r"live|ライブ|best|all time|全書", cname, re.IGNORECASE):
            continue
        targets.append(alb)
    targets.sort(key=lambda a: a.get("releaseDate") or "")

    new_songs = []
    for alb in targets:
        time.sleep(0.5)
        tracks = itunes_lookup(f"id={alb['collectionId']}&entity=song")[1:]
        cname = alb.get("collectionName") or ""
        is_single = cname.endswith("- Single")
        is_ep = cname.endswith("- EP")
        base_collection = re.sub(r"\s*-\s*(Single|EP)$", "", cname)
        for tr in tracks:
            tname = (tr.get("trackName") or "").strip()
            artist = tr.get("artistName") or ""
            if not tname or not artist.startswith("ポルノグラフィティ"):
                continue
            if is_derivative(tname):
                continue
            if name_keys(tname) & existing_keys:
                continue
            sid = f"auto_{tr.get('trackId')}" if tr.get("trackId") else None
            if not sid or sid in existing_ids:
                continue
            if is_single:
                stype = "single" if tr.get("trackNumber") == 1 else "coupling"
            elif is_ep:
                stype = "ep"
            else:
                stype = "album"
            new_songs.append(
                {"id": sid, "name": tname, "type": stype, "note": base_collection}
            )
            existing_ids.add(sid)
            existing_keys |= name_keys(tname)
    return new_songs


# ── HTML への書き戻し ────────────────────────────────────

def js_single_quote(s: str) -> str:
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


def insert_new_songs(html_text: str, new_songs: list) -> str:
    lines = "".join(
        "    {id:%s,name:%s,type:%s,note:%s},\n"
        % (
            js_single_quote(s["id"]),
            js_single_quote(s["name"]),
            js_single_quote(s["type"]),
            js_single_quote(s["note"]),
        )
        for s in new_songs
    )
    title_marker = "{ title:'%s'" % NEW_SONGS_SECTION_TITLE
    idx = html_text.find(title_marker)
    if idx >= 0:
        # 既存の自動追加セクションの末尾（]}, の直前）へ追加
        end = html_text.index("]},", idx)
        return html_text[:end] + lines + html_text[end:]
    # セクションを新規作成して sections の末尾へ
    section = (
        "  { title:%s, meta:'自動更新で追加。振り分けは手動で直せます', songs:[\n"
        "%s"
        "  ]},\n" % (js_single_quote(NEW_SONGS_SECTION_TITLE), lines)
    )
    anchor = "\n];\n\n// ── グループマップ構築 ──"
    if anchor not in html_text:
        raise ValueError("sections の末尾が見つかりません")
    return html_text.replace(anchor, "\n" + section + "];\n\n// ── グループマップ構築 ──", 1)


def replace_lives(html_text: str, lives: list) -> str:
    lives_sorted = sorted(lives, key=lambda l: (l["date"], l["id"]), reverse=True)
    line = "const livesData = " + json.dumps(lives_sorted, ensure_ascii=False) + ";"
    new_text, n = LIVES_RE.subn(lambda _m: line, html_text, count=1)
    if n != 1:
        raise ValueError("livesData の置換に失敗しました")
    return new_text


# ── メイン ───────────────────────────────────────────────

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="書き換えずに差分だけ表示")
    parser.add_argument(
        "--html",
        default=str(Path(__file__).resolve().parent.parent / "porno_live_checker_full.html"),
        help="対象HTMLのパス",
    )
    args = parser.parse_args()

    html_path = Path(args.html)
    html_text = html_path.read_text(encoding="utf-8")
    existing_lives = parse_lives(html_text)
    existing_songs = parse_existing_songs(html_text)
    today = date.today()

    try:
        new_lives, skipped = fetch_new_lives(existing_lives, today)
        new_songs = fetch_new_songs(existing_songs)
    except (FetchError, ValueError, KeyError) as e:
        print(f"エラー: {e}", file=sys.stderr)
        print("HTMLは書き換えていません。", file=sys.stderr)
        return 1

    print(f"既存: {len(existing_songs)}曲 / {len(existing_lives)}公演")
    print(f"追加する公演: {len(new_lives)}件")
    for live in new_lives:
        print(f"  + {live['date']} {live['tour']} ＠{live['venue']}（{len(live['setlist'])}曲）")
    if skipped:
        print(f"  （セトリ未投稿のため見送り: {skipped}件。次回以降に再取得します）")
    print(f"追加する楽曲: {len(new_songs)}件")
    for s in new_songs:
        print(f"  + {s['name']}（{s['note']} / {s['type']}）")

    if not new_lives and not new_songs:
        print("変更なし。")
        return 0
    if args.dry_run:
        print("--dry-run のため書き換えていません。")
        return 0

    new_text = html_text
    if new_songs:
        new_text = insert_new_songs(new_text, new_songs)
    if new_lives:
        new_text = replace_lives(new_text, existing_lives + new_lives)

    # 書き換え後のデータが壊れていないか最低限チェックしてから置換する
    assert len(parse_lives(new_text)) == len(existing_lives) + len(new_lives)
    assert len(parse_existing_songs(new_text)) == len(existing_songs) + len(new_songs)

    tmp_path = html_path.with_suffix(".html.tmp")
    tmp_path.write_text(new_text, encoding="utf-8")
    tmp_path.replace(html_path)
    print(f"更新完了: {html_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
