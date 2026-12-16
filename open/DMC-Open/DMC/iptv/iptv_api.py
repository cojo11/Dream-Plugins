# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import base64
import calendar
import gc
import gzip
import hashlib
import io
import json
import os
import re
import ssl
import threading
import time
import zlib

try:
    from urllib2 import Request, urlopen
    from urllib import quote_plus
except ImportError:
    from urllib.request import Request, urlopen
    from urllib.parse import quote_plus

try:
    import xml.etree.cElementTree as ET
except ImportError:
    import xml.etree.ElementTree as ET

from . import i18n
from . import speicher

TMP_CACHE_ROOT = "/tmp/dmc_cache"
LOGO_DIR = os.path.join(TMP_CACHE_ROOT, "iptv_logos")
EPG_DIR = os.path.join(TMP_CACHE_ROOT, "epg")
USER_AGENT = "LineaIPTV/1.1 (DreamOS)"


def _ssl_ctx():
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    except Exception:
        return None


def fetch_bytes(url, timeout=20):
    raw_url = i18n.u8(url).strip()
    req = Request(raw_url, headers={
        "User-Agent": USER_AGENT,
        "Accept-Encoding": "gzip",
    })
    ctx = _ssl_ctx()
    resp = urlopen(req, timeout=timeout, context=ctx) if ctx else urlopen(req, timeout=timeout)
    try:
        data = resp.read()
        enc = (resp.headers.get("Content-Encoding") or "").lower()
        if enc == "gzip" or (len(data) >= 2 and data[:2] == b"\x1f\x8b"):
            try:
                data = gzip.GzipFile(fileobj=io.BytesIO(data)).read()
            except Exception:
                pass
        return data
    finally:
        try:
            resp.close()
        except Exception:
            pass


def fetch_json(url, timeout=20):
    data = fetch_bytes(url, timeout=timeout)
    return json.loads(data.decode("utf-8", "replace"))


def normalize_base(srv):
    s = (srv or "").strip().rstrip("/")
    if not s:
        return ""
    if not s.lower().startswith(("http://", "https://")):
        s = "http://" + s
    return s


# ---------------------------------------------------------------- M3U Parser
_ATTR_RE = re.compile(r'([a-zA-Z0-9_-]+)\s*=\s*"([^"]*)"')


def _guess_type(url, group_title):
    u = (url or "").lower().split("?")[0]
    g = (group_title or "").lower()
    if "/series/" in u or "series" in g or "serien" in g:
        return "series"
    if u.endswith((".mp4", ".mkv", ".avi", ".mov", ".m4v")) or "/movie/" in u or "vod" in g or "film" in g or "movie" in g:
        return "vod"
    return "live"


VOD_SORT_ORDER = ("added", "az", "za", "default")
_SORT_PREFIX_RE = re.compile(
    r'^(?:\s*(?:\[[^\]]{1,10}\]|\([^\)]{1,6}\)|┃[^┃]{1,10}┃|\|[^\|]{1,10}\||'
    r'(?:DE|GER|AT|CH|EN|US|UK|TR|NL|FR|IT|ES|PL|RU|AR|4K|UHD|FHD|HD|SD|HEVC|VIP|NEU|NEW)\s*[-|:•»]+\s*))+',
    re.IGNORECASE,
)
_SORT_LEAD_SYM_RE = re.compile(r'^[\s"\'„“”«»•\*\#\-–—_:|\.]+')


def _parse_ts(val):
    if not val:
        return 0
    if isinstance(val, (int, float)):
        return int(val)
    s = i18n.to_unicode(val).strip()
    if not s or s == "0":
        return 0
    try:
        return int(float(s))
    except Exception:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%d.%m.%Y"):
        try:
            return int(calendar.timegm(time.strptime(s[:len(fmt) + 2].strip()[:19], fmt)))
        except Exception:
            pass
    return 0


def _norm_sort_text(txt):
    u = i18n.to_unicode(txt or "").strip()
    u = _SORT_LEAD_SYM_RE.sub("", u)
    for src, dst in (("ä", "a"), ("ö", "o"), ("ü", "u"), ("Ä", "a"), ("Ö", "o"), ("Ü", "u"), ("ß", "ss")):
        u = u.replace(src, dst)
    return u.lower().strip()


def _alpha_sort_key(item):
    raw_nm = i18n.to_unicode(item.get("name") or "")
    stripped = _SORT_PREFIX_RE.sub("", raw_nm).strip() or raw_nm
    k1 = _norm_sort_text(stripped)
    k2 = _norm_sort_text(raw_nm)
    return (k1 or k2, k2)


def vod_sort_short(mode):
    m = mode if mode in VOD_SORT_ORDER else "added"
    return {
        "added": "Hinzugefügt",
        "az": "A–Z",
        "za": "Z–A",
        "default": "Standard",
    }[m]


def vod_sort_long(mode):
    m = mode if mode in VOD_SORT_ORDER else "added"
    return {
        "added": "Hinzugefügt (Neueste zuerst)",
        "az": "Alphabetisch (A–Z)",
        "za": "Alphabetisch (Z–A)",
        "default": "Server-Reihenfolge (Standard)",
    }[m]


def vod_sort_choices():
    return [(i18n.u8(vod_sort_long(m)), m) for m in VOD_SORT_ORDER]


def sort_vod_series(items, mode=None):
    lst = list(items or [])
    if len(lst) <= 1:
        return lst
    m = mode or speicher.get_settings().get("vod_sort", "added")
    if m not in VOD_SORT_ORDER:
        m = "added"
    if m == "added":
        lst.sort(
            key=lambda x: (
                int(x.get("added_ts") or 0),
                int(x.get("num_id") or 0),
                int(x.get("orig_idx") or 0),
            ),
            reverse=True,
        )
    elif m == "az":
        lst.sort(key=_alpha_sort_key)
    elif m == "za":
        lst.sort(key=_alpha_sort_key, reverse=True)
    else:
        lst.sort(key=lambda x: int(x.get("orig_idx") or 0))
    return lst


def parse_m3u(text):
    lines = text.splitlines()
    epg_urls = []
    cats_map = {}
    cats_order = []
    cur = None
    orig_idx = 0

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXTM3U"):
            attrs = dict(_ATTR_RE.findall(line))
            for k in ("url-tvg", "x-tvg-url", "tvg-url"):
                val = (attrs.get(k) or "").strip()
                if val:
                    for part in val.split(","):
                        p = part.strip()
                        if p and p not in epg_urls:
                            epg_urls.append(p)
            continue
        if line.startswith("#EXTINF"):
            attrs = dict(_ATTR_RE.findall(line))
            comma = line.rfind(",")
            name = line[comma + 1:].strip() if comma >= 0 else ""
            if not name:
                name = attrs.get("tvg-name", "Channel")
            grp = (attrs.get("group-title") or "Allgemein").strip() or "Allgemein"
            cur = {
                "name": name,
                "epg_id": (attrs.get("tvg-id") or "").strip(),
                "logo": (attrs.get("tvg-logo") or "").strip(),
                "cat_name": grp,
                "url": "",
                "type": "live",
                "stream_id": "",
                "movie_id": "",
                "series_id": "",
                "plot": "",
            }
            continue
        if line.startswith("#"):
            continue
        if cur is not None:
            cur["url"] = line
            t = _guess_type(line, cur["cat_name"])
            cur["type"] = t
            cur["added_ts"] = 0
            cur["num_id"] = 0
            cur["orig_idx"] = orig_idx
            orig_idx += 1
            ck = (t, cur["cat_name"])
            if ck not in cats_map:
                cat_obj = {"id": "%s_%d" % (t, len(cats_order)), "name": cur["cat_name"], "type": t, "items": []}
                cats_map[ck] = cat_obj
                cats_order.append(cat_obj)
            cats_map[ck]["items"].append(cur)
            cur = None
    default_de = GITHUB_EPG_BASE + "epg_de.tsv.gz"
    if not epg_urls:
        epg_urls = [default_de]
    elif default_de not in epg_urls:
        epg_urls.append(default_de)
    return cats_order, epg_urls


# ---------------------------------------------------------------- Xtream API
# ------------------------------------------------- Lazy-On-Demand (Live/VOD)
_LAZY_LOADED_ORDER = []  # begrenzt gleichzeitig im RAM gehaltene Kategorien
_MAX_LAZY_CATS_IN_RAM = 20
_MAX_SHARDS_IN_RAM = 6
_SHARD_LRU = []


def _clean_tsv_field(val):
    if not val:
        return ""
    s = i18n.to_unicode(val)
    if "\t" in s or "\n" in s or "\r" in s:
        s = s.replace("\t", " ").replace("\r", " ").replace("\n", " ")
    return s.strip()


class RamShardList(object):
    """Haelt eine komplette Kategorie zlib-komprimiert als einen Byte-Block im RAM."""

    def __init__(self, raw_bytes, count, cat_name, item_type, live_prefix=""):
        self._zdata = zlib.compress(raw_bytes, 1) if raw_bytes else b""
        self._count = int(count)
        self._cat_name = cat_name
        self._type = item_type
        self._live_prefix = live_prefix

    def __len__(self):
        return self._count

    def __nonzero__(self):
        return self._count > 0

    def __bool__(self):
        return self._count > 0

    def _raw_text(self):
        if not self._zdata:
            return ""
        return zlib.decompress(self._zdata).decode("utf-8", "replace")

    def _row_to_dict(self, ln, orig_i):
        parts = ln.split("\t")
        nm = parts[0] if len(parts) > 0 else "Channel"
        u_or_sid = parts[1] if len(parts) > 1 else ""
        lg = parts[2] if len(parts) > 2 else ""
        eid = parts[3] if len(parts) > 3 else ""
        sid = parts[4] if len(parts) > 4 else ""
        itype = self._type
        if self._live_prefix and not u_or_sid.startswith(("http://", "https://")):
            u_val = "%s%s.ts" % (self._live_prefix, sid or u_or_sid)
        else:
            u_val = u_or_sid
        it = {"name": nm, "type": itype, "url": u_val,
              "cat_name": self._cat_name, "orig_idx": orig_i}
        if lg:
            it["logo"] = lg
        if eid:
            it["epg_id"] = eid
        if sid:
            if itype == "vod":
                it["movie_id"] = sid
                it["num_id"] = int(sid) if sid.isdigit() else 0
            elif itype == "series":
                it["series_id"] = sid
                it["num_id"] = int(sid) if sid.isdigit() else 0
            else:
                it["stream_id"] = sid
        return it

    def _load(self):
        for idx, (inst, lst) in enumerate(_SHARD_LRU):
            if inst is self:
                if idx != len(_SHARD_LRU) - 1:
                    _SHARD_LRU.append(_SHARD_LRU.pop(idx))
                return lst
        items = []
        if self._count > 0 and self._zdata:
            try:
                for orig_i, ln in enumerate(self._raw_text().splitlines()):
                    if ln:
                        items.append(self._row_to_dict(ln, orig_i))
            except Exception:
                pass
        _SHARD_LRU.append((self, items))
        while len(_SHARD_LRU) > _MAX_SHARDS_IN_RAM:
            _SHARD_LRU.pop(0)
        return items

    def __iter__(self):
        return iter(self._load())

    def __getitem__(self, idx):
        return self._load()[idx]


def _xtream_creds(srv):
    base = normalize_base(srv.get("server", ""))
    u = quote_plus(i18n.u8(srv.get("username", "")))
    p = quote_plus(i18n.u8(srv.get("password", "")))
    api = "%s/player_api.php?username=%s&password=%s" % (base, u, p)
    return base, u, p, api


def _open_decompressed_text_chunks(url, timeout=35, chunk_size=131072):
    """Liest eine URL haeppchenweise und entpackt gzip unterwegs (kein Vollpuffer)."""
    raw_url = i18n.u8(url).strip()
    req = Request(raw_url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
    ctx = _ssl_ctx()
    resp = urlopen(req, timeout=timeout, context=ctx) if ctx else urlopen(req, timeout=timeout)
    try:
        enc = (resp.headers.get("Content-Encoding") or "").lower()
        decomp = None
        if enc == "gzip":
            decomp = zlib.decompressobj(16 + zlib.MAX_WBITS)
        utf8_dec = None
        try:
            import codecs
            utf8_dec = codecs.getincrementaldecoder("utf-8")("replace")
        except Exception:
            utf8_dec = None
        while True:
            raw_chunk = resp.read(chunk_size)
            if not raw_chunk:
                break
            b_part = decomp.decompress(raw_chunk) if decomp is not None else raw_chunk
            if not b_part:
                continue
            if utf8_dec is not None:
                txt = utf8_dec.decode(b_part, False)
            else:
                txt = b_part.decode("utf-8", "replace")
            if txt:
                yield txt
        tail_b = decomp.flush() if decomp is not None else b""
        if tail_b and utf8_dec is not None:
            tail_t = utf8_dec.decode(tail_b, True)
        elif tail_b:
            tail_t = tail_b.decode("utf-8", "replace")
        else:
            tail_t = ""
        if tail_t:
            yield tail_t
    finally:
        try:
            resp.close()
        except Exception:
            pass


_XTREAM_BOUNDARY_RE = re.compile(
    r'\{"(?:num|name|stream_id|series_id|category_id|epg_channel_id)"\s*:')


def _decode_objects_fallback(text):
    decoder = json.JSONDecoder()
    ws_re = re.compile(r"[\s,]+")
    pos = 0
    n = len(text)
    while pos < n:
        m = ws_re.match(text, pos)
        if m:
            pos = m.end()
            if pos >= n:
                break
        if text[pos] == "]":
            break
        try:
            obj, pos = decoder.raw_decode(text, pos)
            if isinstance(obj, dict):
                yield obj
        except ValueError:
            nxt = text.find('},{"', pos + 1)
            if nxt < 0:
                break
            pos = nxt + 2


def _iter_json_array_url(url, timeout=35):
    """Stream-Parser fuer riesige Xtream-JSON-Arrays: liefert Objekt fuer Objekt,
    ohne die ganze Liste im RAM zu halten. Puffer bleibt bei ~1 Chunk."""
    buf = ""
    started = False
    for chunk in _open_decompressed_text_chunks(url, timeout=timeout):
        if not chunk:
            continue
        buf += chunk
        if not started:
            buf = buf.lstrip()
            if not buf:
                continue
            if buf[0] != "[":
                return
            started = True
            buf = buf[1:]
        while True:
            cut = buf.find('},{"')
            if cut < 0:
                break
            teil = buf[:cut + 1]
            buf = buf[cut + 2:]
            for obj in _decode_objects_fallback(teil):
                yield obj
    if not started:
        return
    tail = buf.strip()
    if tail.startswith("]"):
        tail = tail[1:].strip()
    if tail.endswith("]"):
        tail = tail[:-1].rstrip()
    if tail.endswith(","):
        tail = tail[:-1].rstrip()
    if tail and not tail.endswith("}"):
        tail += "}"
    if tail:
        for obj in _decode_objects_fallback(tail):
            yield obj


def load_all_live(srv, cats=None):
    """Holt fuer 'Alle Sender' die komplette Live-Liste in einem Rutsch und verteilt sie
    zlib-komprimiert auf die Kategorien (~1 MB RAM fuer 40.000 Sender, kein Flash-Write)."""
    if not srv or (srv.get("m3u_url") or "").strip():
        out = []
        for c in (cats or []):
            if c.get("type") == "live":
                out.append(c.get("items") or [])
        return out
    base, u, p, api = _xtream_creds(srv)
    live_pfx = "%s/live/%s/%s/" % (base, u, p)
    cmap = {}
    metas = []
    for c in (cats or []):
        if c.get("type") != "live":
            continue
        cid = str(c.get("raw_cid") or "")
        if not cid:
            continue
        meta = {"id": c.get("id"), "name": c.get("name") or "Live",
                "cat": c, "buf": bytearray(), "count": 0}
        cmap[cid] = meta
        metas.append(meta)
    other = None
    try:
        for s in _iter_json_array_url(api + "&action=get_live_streams", timeout=60):
            cid = str(s.get("category_id", ""))
            sid = str(s.get("stream_id", ""))
            if not sid:
                continue
            tm = cmap.get(cid)
            if tm is None:
                if other is None:
                    other = {"id": "live_other", "name": "Live", "cat": None,
                             "buf": bytearray(), "count": 0}
                    metas.append(other)
                tm = other
            row_u = "%s\t\t%s\t%s\t%s\n" % (
                _clean_tsv_field(s.get("name") or "Channel"),
                _clean_tsv_field(s.get("stream_icon") or ""),
                _clean_tsv_field(s.get("epg_channel_id") or ""),
                sid,
            )
            tm["buf"].extend(row_u.encode("utf-8", "replace"))
            tm["count"] += 1
    except Exception:
        pass
    out = []
    for m in metas:
        if m["count"] <= 0:
            continue
        raw_b = bytes(m["buf"])
        m["buf"] = None
        shard = RamShardList(raw_b, m["count"], m["name"], "live", live_prefix=live_pfx)
        if m["cat"] is not None:
            m["cat"]["items"] = shard
            m["cat"]["lazy"] = False
            m["cat"]["loaded"] = True
        out.append(shard)
    gc.collect()
    return out


def ensure_category_loaded(srv, cat):
    """Laedt die Sender/Filme/Serien einer einzelnen Xtream-Kategorie bei Auswahl nach."""
    if not cat or not cat.get("lazy") or cat.get("loaded"):
        return cat.get("items") or []
    if not srv or (srv.get("m3u_url") or "").strip():
        cat["loaded"] = True
        return cat.get("items") or []
    base, u, p, api = _xtream_creds(srv)
    raw_cid = quote_plus(i18n.u8(cat.get("raw_cid") or ""))
    ctype = cat.get("type")
    cname = cat.get("name") or ("Filme" if ctype == "vod" else ("Live" if ctype == "live" else "Serien"))
    items = []
    live_pfx = cat.get("live_prefix") or ("%s/live/%s/%s/" % (base, u, p))
    try:
        if ctype == "live":
            act_url = "%s&action=get_live_streams&category_id=%s" % (api, raw_cid)
            for idx, s in enumerate(_iter_json_array_url(act_url, timeout=40)):
                sid = str(s.get("stream_id", ""))
                if not sid:
                    continue
                it = {"name": s.get("name") or "Channel", "type": "live",
                      "url": "%s%s.ts" % (live_pfx, sid), "cat_name": cname,
                      "orig_idx": idx, "stream_id": sid}
                lg = s.get("stream_icon") or ""
                if lg:
                    it["logo"] = lg
                eid = s.get("epg_channel_id") or ""
                if eid:
                    it["epg_id"] = eid
                items.append(it)
        elif ctype == "vod":
            act_url = "%s&action=get_vod_streams&category_id=%s" % (api, raw_cid)
            for idx, s in enumerate(_iter_json_array_url(act_url, timeout=25)):
                sid = str(s.get("stream_id", ""))
                if not sid:
                    continue
                ext = (s.get("container_extension") or "mp4").strip().lstrip(".")
                it = {"name": s.get("name") or "Film", "type": "vod",
                      "url": "%s/movie/%s/%s/%s.%s" % (base, u, p, sid, ext),
                      "cat_name": cname, "movie_id": sid, "series_id": "",
                      "stream_id": sid, "epg_id": "",
                      "num_id": int(sid) if sid.isdigit() else 0, "orig_idx": idx}
                lg = s.get("stream_icon") or ""
                if lg:
                    it["logo"] = lg
                ts = _parse_ts(s.get("added") or s.get("last_modified"))
                if ts:
                    it["added_ts"] = ts
                items.append(it)
        elif ctype == "series":
            act_url = "%s&action=get_series&category_id=%s" % (api, raw_cid)
            for idx, s in enumerate(_iter_json_array_url(act_url, timeout=25)):
                ser_id = str(s.get("series_id", ""))
                if not ser_id:
                    continue
                it = {"name": s.get("name") or "Serie", "type": "series", "url": "",
                      "cat_name": cname, "series_id": ser_id,
                      "num_id": int(ser_id) if ser_id.isdigit() else 0, "orig_idx": idx}
                lg = s.get("cover") or ""
                if lg:
                    it["logo"] = lg
                plot = translate_to_german((s.get("plot") or "").strip())
                if plot:
                    it["plot"] = plot[:1800]
                ts = _parse_ts(s.get("last_modified") or s.get("added"))
                if ts:
                    it["added_ts"] = ts
                items.append(it)
    except Exception:
        pass
    cat["items"] = items
    cat["loaded"] = True
    if cat not in _LAZY_LOADED_ORDER:
        _LAZY_LOADED_ORDER.append(cat)
    while len(_LAZY_LOADED_ORDER) > _MAX_LAZY_CATS_IN_RAM:
        old_cat = _LAZY_LOADED_ORDER.pop(0)
        if old_cat is not cat and old_cat.get("lazy"):
            old_cat["items"] = []
            old_cat["loaded"] = False
    return items


def _load_xtream(srv):
    base = normalize_base(srv.get("server", ""))
    u = quote_plus(i18n.u8(srv.get("username", "")))
    p = quote_plus(i18n.u8(srv.get("password", "")))
    api = "%s/player_api.php?username=%s&password=%s" % (base, u, p)

    # Check Auth + Live/VOD/Series
    info = fetch_json(api, timeout=18)
    user_info = info.get("user_info") or {}
    if isinstance(user_info, dict) and str(user_info.get("auth", "1")) == "0":
        raise RuntimeError("Login fehlgeschlagen (auth=0)")

    out_cats = []

    # 1. Live-TV: nur die Kategorien holen (Lazy-On-Demand)
    #    Start in ~0,2 s statt 4,2 s - Sender kommen beim Oeffnen der Kategorie nach.
    live_pfx = "%s/live/%s/%s/" % (base, u, p)
    try:
        l_cats = fetch_json(api + "&action=get_live_categories", timeout=20) or []
        for c in l_cats:
            cid = str(c.get("category_id", ""))
            if not cid:
                continue
            out_cats.append({
                "id": "live_" + cid,
                "raw_cid": cid,
                "name": c.get("category_name", "Live"),
                "type": "live",
                "lazy": True,
                "loaded": False,
                "live_prefix": live_pfx,
                "items": [],
            })
    except Exception:
        pass

    # 2. VOD-Kategorien (Lazy-On-Demand: kein get_vod_streams beim Start)
    try:
        v_cats = fetch_json(api + "&action=get_vod_categories", timeout=20) or []
        for c in v_cats:
            cid = str(c.get("category_id", ""))
            if not cid:
                continue
            out_cats.append({
                "id": "vod_" + cid,
                "raw_cid": cid,
                "name": c.get("category_name", "Filme"),
                "type": "vod",
                "lazy": True,
                "loaded": False,
                "items": [],
            })
    except Exception:
        pass

    # 3. Serien-Kategorien (Lazy-On-Demand: kein get_series beim Start)
    try:
        s_cats = fetch_json(api + "&action=get_series_categories", timeout=20) or []
        for c in s_cats:
            cid = str(c.get("category_id", ""))
            if not cid:
                continue
            out_cats.append({
                "id": "series_" + cid,
                "raw_cid": cid,
                "name": c.get("category_name", "Serien"),
                "type": "series",
                "lazy": True,
                "loaded": False,
                "items": [],
            })
    except Exception:
        pass

    out_cats = [c for c in out_cats if c.get("items") or c.get("lazy")]
    epg_urls = [
        GITHUB_EPG_BASE + "epg_de.tsv.gz",
    ]
    return out_cats, epg_urls


_PLAYLIST_CACHE = {}  # srv_id -> (ts, cats, epg_urls)
_EPG_URL_CACHE = {}   # url -> (ts, by_id, by_name, by_cc)

GITHUB_EPG_BASE = "https://raw.githubusercontent.com/cojo11/epg/data/"

COUNTRY_EPG_URLS = {
    "AT": [GITHUB_EPG_BASE + "epg_at.tsv.gz"],
    "CH": [GITHUB_EPG_BASE + "epg_ch.tsv.gz"],
    "NL": [GITHUB_EPG_BASE + "epg_nl.tsv.gz"],
    "BE": [GITHUB_EPG_BASE + "epg_be.tsv.gz"],
    "TR": [GITHUB_EPG_BASE + "epg_tr.tsv.gz"],
}

FALLBACK_EPG_URLS = {
    "DE": [
        "https://epgshare01.online/epgshare01/epg_ripper_DE1.xml.gz",
        "https://github.com/matthuisman/i.mjh.nz/raw/master/SamsungTVPlus/de.xml.gz",
        "https://github.com/matthuisman/i.mjh.nz/raw/master/PlutoTV/de.xml.gz",
    ],
    "AT": ["https://epgshare01.online/epgshare01/epg_ripper_AT1.xml.gz"],
    "CH": ["https://epgshare01.online/epgshare01/epg_ripper_CH1.xml.gz"],
    "NL": ["https://epgshare01.online/epgshare01/epg_ripper_NL1.xml.gz"],
    "BE": ["https://epgshare01.online/epgshare01/epg_ripper_BE2.xml.gz"],
    "TR": [
        "https://epgshare01.online/epgshare01/epg_ripper_TR1.xml.gz",
        "https://epgshare01.online/epgshare01/epg_ripper_TR3.xml.gz",
    ],
}


def detect_epg_urls(cats, base_urls):
    """Erkennt automatisch AT / CH / NL / BE / TR in Kategorien & Sendern und hängt passende epgshare01-Feeds an."""
    out = list(base_urls or [])
    flags = set()
    for c in (cats or []):
        if c.get("type") != "live":
            continue
        cu = c.get("name") or ""
        if isinstance(cu, bytes):
            cu = cu.decode("utf-8", "replace")
        cu = cu.upper()
        if any(k in cu for k in ("AUSTRIA", "ÖSTERREICH", "AT-", "AT:", "AT ")):
            flags.add("AT")
        if any(k in cu for k in ("SWISS", "SCHWEIZ", "SUISSE", "CH-", "CH:")):
            flags.add("CH")
        if any(k in cu for k in ("HOLLAND", "NEDERLAND", "NETHERLANDS", "NIEDERLANDE", "NL-", "NL:")):
            flags.add("NL")
        if any(k in cu for k in ("BELGI", "VLAANDEREN", "WALLON", "BE-", "BE:")):
            flags.add("BE")
        if any(k in cu for k in ("TURK", "TÜRK", "TURKEY", "TÜRKIYE", "TR-", "TR:")):
            flags.add("TR")
        for ch in (c.get("items") or [])[:40]:
            nm = (ch.get("name") or "").upper()
            eid = (ch.get("epg_id") or "").lower()
            if nm.startswith(("AT:", "AT ", "AT|", "AT-")) or eid.endswith(".at"):
                flags.add("AT")
            elif nm.startswith(("CH:", "CH ", "CH|", "SWISS:", "SWISS ")) or eid.endswith(".ch"):
                flags.add("CH")
            elif nm.startswith(("NL:", "NL ", "NL|", "NL-")) or eid.endswith(".nl"):
                flags.add("NL")
            elif nm.startswith(("BE:", "BE ", "BE|", "BE-")) or eid.endswith(".be"):
                flags.add("BE")
            elif nm.startswith(("TR:", "TR ", "TR|", "TR-")) or eid.endswith(".tr"):
                flags.add("TR")

    for code in ("AT", "CH", "NL", "BE", "TR"):
        if code in flags:
            for u in COUNTRY_EPG_URLS[code]:
                if u not in out:
                    out.append(u)
    return out


def load_playlist(srv, force_refresh=False):
    if not srv:
        return [], []
    sid = speicher.server_id(srv)
    now = time.time()
    cached = _PLAYLIST_CACHE.get(sid)
    if (not force_refresh) and cached and (now - cached[0] < 600):
        return cached[1], cached[2]

    m3u = (srv.get("m3u_url") or "").strip()
    if m3u:
        data = fetch_bytes(m3u, timeout=30)
        cats, epg_urls = parse_m3u(data.decode("utf-8", "replace"))
    else:
        cats, epg_urls = _load_xtream(srv)

    epg_urls = detect_epg_urls(cats, epg_urls)
    if cats:
        _PLAYLIST_CACHE[sid] = (now, cats, epg_urls)
    return cats, epg_urls


_DE_TRANS_CACHE = {}     # raw_text -> de_text
_DE_TRANS_ORDER = []
_FALLBACK_PLOT_CACHE = {}  # (kind, clean_key) -> dict

_DE_STOPWORDS = set((
    "der", "die", "das", "und", "ein", "eine", "einem", "einer", "eines",
    "mit", "fuer", "für", "auf", "sich", "nach", "ueber", "über", "wird",
    "werden", "als", "durch", "nicht", "auch", "seine", "seiner", "seinem",
    "ihre", "ihrer", "ihrem", "doch", "aber", "oder", "vom", "zum", "zur",
    "bei", "vor", "unter", "gegen", "zwischen", "waehrend", "während", "muss",
    "kann", "hat", "haben", "sind", "ist", "war", "leben", "mann", "frau",
    "welt", "geschichte", "familie", "jahre", "jahren", "seinen", "ihren",
    "dieser", "diese", "dieses", "jedoch", "schon", "noch", "immer", "alles",
))

_FOREIGN_STOPWORDS = set((
    "the", "and", "with", "from", "when", "after", "his", "her", "their",
    "into", "about", "who", "that", "this", "they", "have", "has", "was",
    "were", "are", "for", "not", "but", "while", "where", "between", "against",
    "young", "life", "world", "story", "family", "years", "must", "finds",
    "becomes", "discover", "discovers", "himself", "herself", "during", "before",
    "dans", "avec", "pour", "une", "est", "les", "des", "sur", "qui", "son",
    "bir", "olan", "icin", "için", "ile", "olarak", "kadar", "sonra",
    "una", "con", "por", "para", "del", "los", "las", "como",
))

_DE_GENRE_WORDS = set((
    "komödie", "abenteuer", "krimi", "liebesfilm", "kriegsfilm", "dokumentation",
    "dokumentarfilm", "familie", "familienfilm", "historie", "märchen", "zeichentrick",
))

_GENRE_MAP_DE = {
    "action": "Action",
    "action & adventure": "Action & Abenteuer",
    "adventure": "Abenteuer",
    "animation": "Animation",
    "anime": "Anime",
    "biography": "Biografie",
    "comedy": "Komödie",
    "crime": "Krimi",
    "documentary": "Dokumentation",
    "drama": "Drama",
    "family": "Familie",
    "fantasy": "Fantasy",
    "history": "Historie",
    "horror": "Horror",
    "kids": "Kinder",
    "music": "Musik",
    "musical": "Musical",
    "mystery": "Mystery",
    "news": "Nachrichten",
    "reality": "Reality-TV",
    "romance": "Liebesfilm",
    "sci-fi": "Science-Fiction",
    "sci-fi & fantasy": "Science-Fiction & Fantasy",
    "science fiction": "Science-Fiction",
    "soap": "Soap",
    "sport": "Sport",
    "sports": "Sport",
    "talk": "Talkshow",
    "thriller": "Thriller",
    "tv movie": "TV-Film",
    "war": "Kriegsfilm",
    "war & politics": "Krieg & Politik",
    "western": "Western",
}

_WORD_TOKEN_RE = re.compile(r"[a-zA-ZäöüÄÖÜßğşıİçéèêñ]+")
_CLEAN_TITLE_TAG_RE = re.compile(
    r"(?:\[[^\]]*\]|\([^\)]*\)|┃[^┃]*┃|\|[^\|]{1,12}\||"
    r"\b(?:4k|uhd|fhd|hd|sd|hevc|h265|h264|x264|x265|hdr|dv|dolby|atmos|multi|dual|dl|ml|"
    r"german|deutsch|eng|english|sub|subbed|uncut|extended|remastered|raw|vip|neu|new|"
    r"s\d{1,2}e\d{1,3}|s\d{1,2}|staffel\s*\d+|season\s*\d+)\b)",
    re.IGNORECASE,
)
_CLEAN_TITLE_PREFIX_RE = re.compile(
    r"^(?:\s*(?:de|ger|at|ch|en|us|uk|tr|nl|fr|it|es|pl|ar|ru|ex-yu|lat|br|pt|in|vod|ser|film|serie)\s*[-|:•»/]+\s*)+",
    re.IGNORECASE,
)
_YEAR_FIND_RE = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")


def is_german_text(txt):
    """Erkennt zuverlässig in < 0.2ms, ob eine Film-/Serienbeschreibung bereits auf Deutsch vorliegt."""
    u = i18n.to_unicode(txt or "").strip()
    if not u:
        return True
    # Eindeutig nicht-lateinische Schriften (Arabisch, Kyrillisch, Griechisch, CJK) oder Türkisch/Französisch/Spanisch-Sonderzeichen
    for ch in u:
        cp = ord(ch)
        if cp >= 0x0370 and cp not in (0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x201E, 0x2026, 0x00B7, 0x2022):
            if (0x0370 <= cp <= 0x07FF) or (0x3000 <= cp <= 0x9FFF):
                return False
        if ch in ("ğ", "Ğ", "ş", "Ş", "ı", "İ", "¿", "¡", "ñ", "Ñ", "ç", "Ç", "è", "ê", "à"):
            return False

    low = u.lower()
    if "ß" in low:
        return True
    tokens = [w.lower() for w in _WORD_TOKEN_RE.findall(low)]
    if not tokens:
        return True
    for g_kw in _DE_GENRE_WORDS:
        if g_kw in low:
            return True

    de_hits = 0
    for_hits = 0
    for w in tokens:
        if w in _DE_STOPWORDS:
            de_hits += 1
        if w in _FOREIGN_STOPWORDS:
            for_hits += 1
    if any(c in low for c in ("ä", "ö", "ü")) and de_hits >= 1 and for_hits == 0:
        return True
    if for_hits > de_hits:
        return False
    if de_hits >= 2 and de_hits > for_hits:
        return True
    if len(tokens) <= 5:
        # Kurze Texte / Genres: wenn bekannte englische Wörter auftauchen -> übersetzen
        if for_hits >= 1:
            return False
        for w in tokens:
            if w in _GENRE_MAP_DE and _GENRE_MAP_DE[w].lower() != w:
                return False
    return de_hits >= 1 and for_hits == 0


def _gtx_translate_chunk(chunk_u):
    """Ein Übersetzungs-Request per POST (keine URL-Längenbegrenzung). Liefert (text_de, ok)."""
    body = i18n.u8("client=gtx&sl=auto&tl=de&dt=t&q=" + i18n.to_unicode(quote_plus(i18n.u8(chunk_u))))
    # Python 3: urlopen verlangt bytes als POST-Daten, sonst TypeError -> Uebersetzung fiel still aus
    if not isinstance(body, bytes):
        body = body.encode("utf-8")
    req = Request(
        "https://translate.googleapis.com/translate_a/single",
        data=body,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept-Encoding": "gzip",
            "Content-Type": "application/x-www-form-urlencoded;charset=utf-8",
        },
    )
    ctx = _ssl_ctx()
    resp = urlopen(req, timeout=5, context=ctx) if ctx else urlopen(req, timeout=5)
    try:
        raw = resp.read()
        if (resp.info().get("Content-Encoding") or "").lower() == "gzip" or (len(raw) >= 2 and raw[:2] == b"\x1f\x8b"):
            raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
    finally:
        try:
            resp.close()
        except Exception:
            pass
    arr = json.loads(raw.decode("utf-8", "replace"))
    if isinstance(arr, list) and arr and isinstance(arr[0], list):
        src_lang = (arr[2] if len(arr) > 2 and isinstance(arr[2], (str, type(u""))) else "").lower()
        if src_lang == "de":
            return chunk_u, True
        joined = "".join(i18n.to_unicode(seg[0]) for seg in arr[0] if isinstance(seg, list) and seg and seg[0]).strip()
        if joined:
            return joined, True
    return chunk_u, False


def _split_for_translate(u, limit=1500):
    if len(u) <= limit:
        return [u]
    parts = []
    cur = u""
    for sent in re.split(r"(?<=[\.\!\?])\s+", u):
        if len(cur) + len(sent) + 1 > limit and cur:
            parts.append(cur)
            cur = sent
        else:
            cur = (cur + u" " + sent) if cur else sent
    if cur:
        parts.append(cur)
    return parts


def translate_to_german(txt, max_chars=4000):
    """Übersetzt fremdsprachige Beschreibungen live & kostenlos ins Deutsche (im RAM gecacht, 0 Flash-Writes)."""
    u = i18n.to_unicode(txt or "").strip()
    if not u or len(u) < 3:
        return u
    if len(u) > max_chars:
        u = u[:max_chars].rsplit(" ", 1)[0] + " …"
    if is_german_text(u):
        return u
    cached = _DE_TRANS_CACHE.get(u)
    if cached is not None:
        return cached
    out_parts = []
    all_ok = True
    for chunk in _split_for_translate(u):
        res_c, ok_c = chunk, False
        for attempt in range(2):
            try:
                res_c, ok_c = _gtx_translate_chunk(chunk)
                if ok_c:
                    break
            except Exception:
                ok_c = False
            time.sleep(0.4)
        out_parts.append(res_c)
        all_ok = all_ok and ok_c
    out = u" ".join(out_parts).strip() or u

    # Nur erfolgreiche Übersetzungen merken – bei Netzfehlern wird beim nächsten Anwählen erneut versucht
    if all_ok:
        _DE_TRANS_CACHE[u] = out
        _DE_TRANS_ORDER.append(u)
        while len(_DE_TRANS_ORDER) > 600:
            old_k = _DE_TRANS_ORDER.pop(0)
            _DE_TRANS_CACHE.pop(old_k, None)
    return out


def translate_genre_de(genre_txt):
    u = i18n.to_unicode(genre_txt or "").strip()
    if not u:
        return ""
    parts = [p.strip() for p in re.split(r"[,/|]+", u) if p.strip()]
    if not parts:
        return u
    mapped = []
    unknown = False
    for p in parts:
        pl = p.lower()
        if pl in _GENRE_MAP_DE:
            mapped.append(_GENRE_MAP_DE[pl])
        elif is_german_text(p):
            mapped.append(p)
        else:
            unknown = True
            mapped.append(p)
    res = ", ".join(mapped)
    if unknown:
        res = translate_to_german(res, max_chars=240)
    return res


_VOD_INFO_CACHE = {}  # (srv_id, movie_id) -> dict


def load_vod_info(srv, movie_id):
    if not srv or not movie_id or (srv.get("m3u_url") or "").strip():
        return {}
    ck = (speicher.server_id(srv), str(movie_id))
    if ck in _VOD_INFO_CACHE:
        return _VOD_INFO_CACHE[ck]
    base = normalize_base(srv.get("server", ""))
    u = quote_plus(i18n.u8(srv.get("username", "")))
    p = quote_plus(i18n.u8(srv.get("password", "")))
    url = "%s/player_api.php?username=%s&password=%s&action=get_vod_info&vod_id=%s" % (
        base, u, p, quote_plus(str(movie_id))
    )
    res = {}
    try:
        data = fetch_json(url, timeout=10)
        info = data.get("info") if isinstance(data, dict) else None
        if isinstance(info, dict):
            res = {
                "plot": translate_to_german((info.get("plot") or info.get("description") or "").strip()),
                "genre": (info.get("genre") or "").strip(),
                "year": (info.get("releasedate") or info.get("releaseDate") or "").strip()[:4],
                "releasedate": (info.get("releasedate") or info.get("releaseDate") or "").strip(),
                "duration": (info.get("duration") or "").strip(),
                "rating": str(info.get("rating") or "").strip(),
                "director": (info.get("director") or "").strip(),
                "cast": (info.get("cast") or info.get("actors") or "").strip(),
                "cover": (info.get("movie_image") or info.get("cover_big") or "").strip(),
            }
    except Exception:
        res = {}
    if len(_VOD_INFO_CACHE) > 250:
        _VOD_INFO_CACHE.clear()
    _VOD_INFO_CACHE[ck] = res
    return res


def load_series_episodes(srv, series_id):
    base = normalize_base(srv.get("server", ""))
    u = quote_plus(i18n.u8(srv.get("username", "")))
    p = quote_plus(i18n.u8(srv.get("password", "")))
    url = "%s/player_api.php?username=%s&password=%s&action=get_series_info&series_id=%s" % (
        base, u, p, quote_plus(str(series_id))
    )
    data = fetch_json(url, timeout=20)
    eps_obj = data.get("episodes") or {}
    out = []
    if isinstance(eps_obj, dict):
        keys = sorted(eps_obj.keys(), key=lambda x: int(x) if str(x).isdigit() else 9999)
        for sk in keys:
            for ep in (eps_obj.get(sk) or []):
                ep_id = str(ep.get("id", ""))
                if not ep_id:
                    continue
                ext = (ep.get("container_extension") or "mp4").strip().lstrip(".")
                ep_num = str(ep.get("episode_num", ""))
                title = (ep.get("title") or "").strip() or ("Folge %s" % ep_num)
                info = ep.get("info") or {}
                out.append({
                    "name": "S%sE%s · %s" % (sk, ep_num, title),
                    "type": "series",
                    "season": str(sk),
                    "episode_num": ep_num,
                    "ep_id": ep_id,
                    "series_id": str(series_id),
                    "url": "%s/series/%s/%s/%s.%s" % (base, u, p, ep_id, ext),
                    "plot": translate_to_german((info.get("plot") or "") if isinstance(info, dict) else ""),
                    "duration": (info.get("duration") or "") if isinstance(info, dict) else "",
                    "logo": (info.get("movie_image") or "") if isinstance(info, dict) else "",
                })
    return out


# ---------------------------------------------------------------- EPG Engine
_EPG_ALIASES = {
    "skycinemaspecial": ("skycinemahighlights", "skycinemablockbuster"),
    "skycinemapremieren24": ("skycinemapremiere", "skycinemahighlights", "skycinemablockbuster"),
    "skycinemapremierenplus24": ("skycinemapremiere", "skycinemahighlights"),
    "skycinemapremiereplus24": ("skycinemapremiere", "skycinemahighlights"),
    "skypremierenplus24": ("skycinemapremiere", "skycinemahighlights"),
    "skypremiereplus24": ("skycinemapremiere", "skycinemahighlights"),
    "skypremieren24": ("skycinemapremiere", "skycinemahighlights"),
    "skycinemapremieren": ("skycinemapremiere",),
    "skycinemapremiere": ("skycinemapremieren",),
    "skypremieren": ("skycinemapremiere",),
    "skypremiere": ("skycinemapremiere",),
    "skycinemablockbuster": ("skycinemahighlights",),
    "skycinemahighlights": ("skycinemablockbuster",),
    "skycinemabestof": ("skycinemahighlights", "skycinemablockbuster"),
    "skycinemahits": ("skycinemahighlights", "skycinemablockbuster"),
    "skycinemafeelgood": ("skycinemafamily",),
    "skycinemafamily": ("skycinemafeelgood",),
    "skycinemafun": ("skycinemafamily", "skycomedy"),
    "skycinemacomedy": ("skycinemafamily", "skycomedy"),
    "skycinemathriller": ("skycinemaaction",),
    "skycinemaklassiker": ("skycinemaclassics",),
    "skycinemanostalgie": ("skycinemaclassics",),
    "skycinema": ("skycinemapremiere", "skycinemapremieren"),
    "sky1": ("skyone",),
    "skyone": ("sky1",),
    "skycomedyhd": ("skycinemafun", "skycomedy"),
    "skycrimehd": ("skycrime",),
    "skyshowcasehd": ("skyshowcase",),
    "universal": ("universalchannel", "universaltv"),
    "universalchannel": ("universaltv", "universal"),
    "universaltv": ("universalchannel", "universal"),
    "warnerfilm": ("warnertvfilm", "tntfilm"),
    "warnercomedy": ("warnertvcomedy", "tntcomedy"),
    "warnerserie": ("warnertvserie", "tntserie"),
    "warnertvfilm": ("warnerfilm", "tntfilm"),
    "warnertvcomedy": ("warnercomedy", "tntcomedy"),
    "warnertvserie": ("warnerserie", "tntserie"),
    "tntfilm": ("warnertvfilm", "warnerfilm"),
    "tntcomedy": ("warnertvcomedy", "warnercomedy"),
    "tntserie": ("warnertvserie", "warnerserie"),
    "romance": ("romancetv",),
    "romancetv": ("romance",),
    "kinowelt": ("kinowelttv",),
    "kinowelttv": ("kinowelt",),
    "history": ("thehistorychannel", "historychannel"),
    "historychannel": ("thehistorychannel", "history"),
    "thehistorychannel": ("history", "historychannel"),
    "nationalgeographic": ("natgeo", "nationalgeographicchannel"),
    "natgeo": ("nationalgeographic",),
    "nationalgeographicwild": ("natgeowild",),
    "natgeowild": ("nationalgeographicwild",),
    "discoverychannel": ("discovery",),
    "discovery": ("discoverychannel",),
    "crimeundinvestigation": ("crimeplusinvestigation",),
    "crimeinvestigation": ("crimeplusinvestigation",),
    "crimeplusinvestigation": ("crimeundinvestigation", "crimeinvestigation"),
    "13thstreet": ("13thstreetuniversal",),
    "13thstreetuniversal": ("13thstreet",),
    "anixeserie": ("anixe", "anixeplus"),
    "ard": ("daserste",),
    "daserste": ("ard",),
    "rtl2": ("rtlzwei", "rtlii"),
    "rtlii": ("rtlzwei", "rtl2"),
    "rtlzwei": ("rtl2", "rtlii"),
    "pro7": ("prosieben",),
    "prosieben": ("pro7",),
    "pro7maxx": ("prosiebenmaxx",),
    "prosiebenmaxx": ("pro7maxx",),
    "pro7fun": ("prosiebenfun",),
    "prosiebenfun": ("pro7fun",),
    "kabel1": ("kabeleins",),
    "kabeleins": ("kabel1",),
    "kabel1classics": ("kabeleinsclassics",),
    "kabeleinsclassic": ("kabeleinsclassics",),
    "kabeleinsclassics": ("kabel1classics", "kabeleinsclassic"),
    "kabel1doku": ("kabeleinsdoku",),
    "kabeleinsdoku": ("kabel1doku",),
    "rtlnitro": ("nitro",),
    "nitro": ("rtlnitro",),
    "rtlsuper": ("superrtl",),
    "superrtl": ("rtlsuper",),
    "rtlplus": ("rtlup",),
    "rtlup": ("rtlplus",),
    "orf1": ("orfeins",),
    "orfeins": ("orf1",),
    "srf1": ("sf1",),
    "sf1": ("srf1",),
    "srf2": ("sf2",),
    "sf2": ("srf2",),
    "srfinfo": ("sfinfo",),
    "sfinfo": ("srfinfo",),
    "show": ("showtv",),
    "showtv": ("show",),
    "trt1": ("trt1tv",),
    "kanald": ("kanaldtr",),
    "npo1": ("ned1",),
    "npo2": ("ned2",),
    "npo3": ("ned3",),
}


def _expand_cand_keys(*base_keys):
    cand = []
    for ck in base_keys:
        if not ck:
            continue
        if ck not in cand:
            cand.append(ck)
        for ak in _EPG_ALIASES.get(ck, ()):
            if ak and ak not in cand:
                cand.append(ak)
        if "skybundesliga" in ck:
            sb = ck.replace("skybundesliga", "skysportbundesliga")
            if sb not in cand:
                cand.append(sb)
        elif "skysportbundesliga" in ck:
            sb = ck.replace("skysportbundesliga", "skybundesliga")
            if sb not in cand:
                cand.append(sb)
        for pfx, reg_k in (
            ("wdr", "wdr"),
            ("ndr", "ndr"),
            ("mdr", "mdr"),
            ("rbb", "rbb"),
            ("swr", "swrsr"),
            ("srfernsehen", "swrsr"),
            ("brfernsehen", "br"),
            ("brsued", "br"),
            ("brnord", "br"),
            ("hrfernsehen", "hr"),
        ):
            if ck.startswith(pfx) and reg_k not in cand:
                cand.append(reg_k)
    return cand


def _unescape_html(txt):
    if not txt:
        return ""
    return (
        txt.replace("&amp;", "&")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
        .replace("&apos;", "'")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
    )


_TR_MAP = {
    ord(u"\u0130"): u"i",
    ord(u"\u0131"): u"i",
    ord(u"\u0307"): None,
    ord(u"\u011f"): u"g",
    ord(u"\u015f"): u"s",
    ord(u"\xe4"): u"ae",
    ord(u"\xf6"): u"oe",
    ord(u"\xfc"): u"ue",
    ord(u"\xdf"): u"ss",
    ord(u"\xe7"): u"c",
}
_FAST_SUFFIX_RE = re.compile(r"(?i)\s*(?:-\s*rakuten\s*tv|powered\s+by\s+myspass|x\s+pluto\s*tv)\s*$")


def _url_cc(u):
    ul = (u or "").lower()
    for cc in ("AT", "CH", "NL", "BE", "TR"):
        if ("_" + cc.lower()) in ul or ("/" + cc.lower() + ".") in ul:
            return cc
    return "DE"


def _cid_cc(cid, default_cc=""):
    c = (cid or "").lower().strip()
    for suf, cc in ((".at", "AT"), (".ch", "CH"), (".nl", "NL"), (".be", "BE"), (".tr", "TR"), (".de", "DE")):
        if c.endswith(suf):
            return cc
    if "." in c:
        tld = c.rsplit(".", 1)[-1]
        if len(tld) == 2 and tld.isalpha():
            return tld.upper()
    return default_cc


def _chan_cc(ch):
    nm = ch.get("name") or ""
    if isinstance(nm, bytes):
        nm = nm.decode("utf-8", "replace")
    nm = nm.upper().strip()
    for pfx, cc in (
        (("AT:", "AT ", "AT|", "AT-"), "AT"),
        (("CH:", "CH ", "CH|", "CH-", "SWISS:", "SWISS "), "CH"),
        (("NL:", "NL ", "NL|", "NL-"), "NL"),
        (("BE:", "BE ", "BE|", "BE-"), "BE"),
        (("TR:", "TR ", "TR|", "TR-"), "TR"),
        (("DE:", "DE ", "DE|", "DE-"), "DE"),
    ):
        if nm.startswith(pfx):
            return cc
    eid = (ch.get("epg_id") or "").lower().strip()
    eid_cc = _cid_cc(eid, "")
    if eid_cc:
        return eid_cc
    cat = ch.get("cat_name") or ""
    if isinstance(cat, bytes):
        cat = cat.decode("utf-8", "replace")
    cat = cat.upper().strip()
    if "( AT )" in nm or "(AT)" in nm or "AUSTRIA" in cat or "ÖSTERREICH" in cat or "OESTERREICH" in cat:
        return "AT"
    if "( CH )" in nm or "(CH)" in nm or "SWISS" in cat or "SCHWEIZ" in cat:
        return "CH"
    if any(k in cat for k in ("HOLLAND", "NEDERLAND", "NETHERLANDS", "NIEDERLANDE", "NL-", "NL:")):
        return "NL"
    if any(k in cat for k in ("BELGI", "VLAANDEREN", "WALLON", "BE-", "BE:")):
        return "BE"
    if any(k in cat for k in ("TURK", "TÜRK", "TURKEY", "TÜRKIYE", "TR-", "TR:")):
        return "TR"
    if any(k in cat for k in ("DE ", "DE:", "DE-", "DEUTSCH", "SKY", "GERMAN")):
        return "DE"
    return ""


def _norm_chan(name):
    if not name:
        return ""
    s = name
    try:
        if isinstance(s, bytes):
            s = s.decode("utf-8", "ignore")
        s = _FAST_SUFFIX_RE.sub("", s.strip())
        s = s.replace(u"\u0130", u"i").lower().strip().translate(_TR_MAP)
    except Exception:
        s = (name or "").lower().strip()
    s = re.sub(r"^(de|at|ch|swiss|austria|tr|uk|us|fr|es|pt|nl|pl|be|it|gr)\s*[:|\-]\s*", "", s).strip()
    s = re.sub(r"\([^)]*\)", " ", s).strip()
    s = re.sub(r"\.(de|at|ch|uk|tv|fr|tr|es|pt|nl|be)$", "", s).strip()
    s = s.replace("+", " plus ").replace("&", " und ")
    s = re.sub(r"\b(uhd|fhd|hd|sd|4k|hevc|raw|h265|vip|backup|austria|schweiz|suisse|swiss|at|ch|de|nl|be|tr)\b", " ", s)
    return str(re.sub(r"[^a-z0-9]+", "", s))


def _b64_decode(val):
    if not val:
        return ""
    try:
        raw = base64.b64decode(i18n.u8(val))
        return raw.decode("utf-8", "replace")
    except Exception:
        return val


def _parse_xmltv_ts(ts):
    # "20261209161500 +0100" -> epoch seconds (reine Integer-Arithmetik, 50x schneller & thread-sicher)
    if not ts:
        return 0
    s = ts.strip()
    tz_off = 0
    parts = s.split()
    core = parts[0]
    if len(core) < 14:
        return 0
    if len(parts) > 1 and len(parts[1]) >= 5 and parts[1][0] in "+-":
        try:
            sign = 1 if parts[1][0] == "+" else -1
            hh = int(parts[1][1:3])
            mm = int(parts[1][3:5])
            tz_off = sign * (hh * 3600 + mm * 60)
        except Exception:
            tz_off = 0
    try:
        tup = (
            int(core[0:4]),
            int(core[4:6]),
            int(core[6:8]),
            int(core[8:10]),
            int(core[10:12]),
            int(core[12:14]),
            0, 0, 0,
        )
        return int(calendar.timegm(tup) - tz_off)
    except Exception:
        return 0


def _ensure_epg_dir():
    if not os.path.isdir(EPG_DIR):
        try:
            os.makedirs(EPG_DIR)
        except Exception:
            pass


def _fetch_raw_gzip_bytes(url, timeout=35):
    """Lädt XMLTV-Daten und liefert sie immer als kompaktes Gzip-Archiv zurück (spart ~90 % Speicher in /tmp)."""
    raw_url = i18n.u8(url).strip()
    req = Request(raw_url, headers={
        "User-Agent": USER_AGENT,
        "Accept-Encoding": "gzip",
    })
    ctx = _ssl_ctx()
    resp = urlopen(req, timeout=timeout, context=ctx) if ctx else urlopen(req, timeout=timeout)
    try:
        data = resp.read()
    finally:
        try:
            resp.close()
        except Exception:
            pass
    if not data or len(data) <= 128:
        return b""
    if len(data) >= 2 and data[:2] == b"\x1f\x8b":
        return data
    buf = io.BytesIO()
    gz = gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=5)
    gz.write(data)
    gz.close()
    return buf.getvalue()


def _prune_epg_tmp():
    if not os.path.isdir(EPG_DIR):
        return
    now = time.time()
    entries = []
    try:
        for fn in os.listdir(EPG_DIR):
            fp = os.path.join(EPG_DIR, fn)
            if os.path.isfile(fp):
                mt = os.path.getmtime(fp)
                if fn.endswith(".tmp") or (now - mt) >= 6 * 3600:
                    try:
                        os.remove(fp)
                    except Exception:
                        pass
                else:
                    entries.append((mt, fp))
        if len(entries) > 8:
            entries.sort(key=lambda x: x[0])
            for _mt, fp in entries[:-8]:
                try:
                    os.remove(fp)
                except Exception:
                    pass
    except Exception:
        pass


def _fetch_xmltv_path(url):
    _ensure_epg_dir()
    _prune_epg_tmp()
    key = hashlib.md5(i18n.as_bytes(url)).hexdigest()
    ext = ".tsv.gz" if (url or "").lower().split("?")[0].endswith(".tsv.gz") else ".xml.gz"
    cache_path = os.path.join(EPG_DIR, key + ext)
    if os.path.exists(cache_path):
        age = time.time() - os.path.getmtime(cache_path)
        if age < 6 * 3600 and os.path.getsize(cache_path) > 128:
            return cache_path
    gz_data = _fetch_raw_gzip_bytes(url, timeout=35)
    if gz_data and len(gz_data) > 128:
        try:
            with open(cache_path + ".tmp", "wb") as f:
                f.write(gz_data)
            if os.path.exists(cache_path):
                os.remove(cache_path)
            os.rename(cache_path + ".tmp", cache_path)
            return cache_path
        except Exception:
            pass
    return cache_path if os.path.exists(cache_path) else ""


def _parse_tsv_epg_file(cpath, url_cc, min_t, max_t, cancel_fn):
    """Liest vorverarbeitete 7-Spalten-TSV.GZ EPG-Dateien (cojo11/epg) in <0.2s ohne XML-Overhead."""
    new_id = {}
    new_name = {}
    new_cc = {}
    cc_owner = {}
    key_cache = {}
    f = None
    try:
        f = gzip.GzipFile(cpath, "rb") if cpath.endswith(".gz") else open(cpath, "rb")
        raw = f.read()
    finally:
        if f is not None:
            try:
                f.close()
            except Exception:
                pass
    if not raw:
        return new_id, new_name, new_cc

    text = raw.decode("utf-8", "replace")
    for idx, line in enumerate(text.splitlines()):
        if (idx & 4095) == 4095 and cancel_fn():
            break
        if not line:
            continue
        parts = line.split("\t", 6)
        if len(parts) < 6:
            continue
        try:
            st = int(parts[3]) // 1000
            sp = int(parts[4]) // 1000
        except Exception:
            continue
        if sp < min_t or st > max_t:
            continue
        title = _unescape_html(parts[5].strip())
        if not title:
            continue
        desc = _unescape_html(parts[6].strip()) if len(parts) > 6 else ""
        cc = (parts[0].strip().upper() or url_cc)
        raw_nkey = parts[1].strip()
        cid = parts[2].strip().lower()
        if not cid and not raw_nkey:
            continue
        row = (st, sp, title, desc)
        if cid:
            new_id.setdefault(cid, []).append(row)
        kc = (raw_nkey, cid)
        nms = key_cache.get(kc)
        if nms is None:
            nms = []
            if raw_nkey:
                k1 = str(re.sub(r"[^a-z0-9]+", "", raw_nkey.lower()))
                if k1:
                    nms.append(k1)
                    k2 = k1.replace("ae", "a").replace("oe", "o").replace("ue", "u")
                    if k2 and k2 not in nms:
                        nms.append(k2)
            if cid:
                kc_id = _norm_chan(cid)
                if kc_id and kc_id not in nms:
                    nms.append(kc_id)
            key_cache[kc] = nms
        owner_tag = cid or raw_nkey
        for nm in nms:
            new_name.setdefault(nm, []).append(row)
            cck = (cc, nm)
            own = cc_owner.get(cck)
            if own is None:
                cc_owner[cck] = owner_tag
                own = owner_tag
            if own == owner_tag:
                new_cc.setdefault(cck, []).append(row)
    return new_id, new_name, new_cc


class EpgStore(object):
    def __init__(self):
        self.lock = threading.Lock()
        self.by_id = {}       # epg_id.lower() -> [(start, stop, title, desc)]
        self.by_name = {}     # norm_name -> [(start, stop, title, desc)]
        self.by_cc = {}       # (cc, norm_name) -> [(start, stop, title, desc)]
        self.siblings = {}    # norm_name -> [ch, ...]
        self.xtream_cache = {}
        self.loading = False
        self._gen = 0
        self._data_ver = 1

    def reset(self):
        with self.lock:
            self._gen += 1
            self._data_ver += 1
            self.by_id = {}
            self.by_name = {}
            self.by_cc = {}
            self.siblings = {}
            self.xtream_cache = {}
            self.loading = False

    def index_channels(self, cats):
        sib = {}
        for c in (cats or []):
            if c.get("type") != "live":
                continue
            for ch in (c.get("items") or []):
                nk = _norm_chan(ch.get("name") or "")
                if nk:
                    sib.setdefault(nk, []).append(ch)
        with self.lock:
            self.siblings = sib

    def load_xmltv_async(self, urls, done_cb=None):
        if not urls:
            return
        with self.lock:
            self._gen += 1
            my_gen = self._gen
            self.loading = True

        def worker():
            now = int(time.time())
            min_t = now - 2 * 3600
            max_t = now + 18 * 3600
            end_ev = b"end" if i18n.PY2 else "end"

            queue = list(urls[:12])
            seen_urls = set(queue)
            idx_u = 0
            while idx_u < len(queue):
                u = queue[idx_u]
                cur_idx = idx_u
                idx_u += 1
                if my_gen != self._gen:
                    return
                cached = _EPG_URL_CACHE.get(u)
                if cached and (time.time() - cached[0] < 3600):
                    with self.lock:
                        if my_gen != self._gen:
                            return
                        if cur_idx == 0:
                            self.by_id.update(cached[1])
                            self.by_name.update(cached[2])
                            if len(cached) > 3:
                                self.by_cc.update(cached[3])
                        else:
                            for k, v in cached[1].items():
                                self.by_id.setdefault(k, v)
                            for k, v in cached[2].items():
                                self.by_name.setdefault(k, v)
                            if len(cached) > 3:
                                for k, v in cached[3].items():
                                    self.by_cc.setdefault(k, v)
                        self._data_ver += 1
                    if done_cb:
                        try:
                            done_cb()
                        except Exception:
                            pass
                    continue

                new_id = {}
                new_name = {}
                new_cc = {}
                url_cc = _url_cc(u)
                is_tsv = u.lower().split("?")[0].endswith(".tsv.gz")
                f = None
                try:
                    cpath = _fetch_xmltv_path(u)
                    if my_gen != self._gen:
                        return
                    if cpath and is_tsv:
                        new_id, new_name, new_cc = _parse_tsv_epg_file(
                            cpath, url_cc, min_t, max_t, lambda: my_gen != self._gen
                        )
                    elif cpath:
                        cc_owner = {}
                        id_to_names = {}
                        id_to_cc = {}
                        f = gzip.GzipFile(cpath, "rb") if cpath.endswith(".gz") else open(cpath, "rb")
                        ctx = ET.iterparse(f, events=(end_ev,))
                        cnt = 0
                        for _, elem in ctx:
                            cnt += 1
                            if cnt % 6000 == 0:
                                if my_gen != self._gen:
                                    break
                                time.sleep(0.002)
                            tag = elem.tag
                            if tag == "channel":
                                cid = (elem.attrib.get("id") or "").lower().strip()
                                if cid:
                                    id_to_cc[cid] = _cid_cc(cid, url_cc)
                                    nms = id_to_names.setdefault(cid, [])
                                    nc = _norm_chan(cid)
                                    if nc and nc not in nms:
                                        nms.append(nc)
                                    for dn in elem.findall("display-name"):
                                        txt = _norm_chan(dn.text or "")
                                        if txt and txt not in nms:
                                            nms.append(txt)
                                elem.clear()
                            elif tag == "programme":
                                st = _parse_xmltv_ts(elem.attrib.get("start"))
                                sp = _parse_xmltv_ts(elem.attrib.get("stop"))
                                if st and sp and sp >= min_t and st <= max_t:
                                    cid = (elem.attrib.get("channel") or "").lower().strip()
                                    t_el = elem.find("title")
                                    d_el = elem.find("desc")
                                    title = _unescape_html((t_el.text or "").strip()) if t_el is not None else ""
                                    desc = _unescape_html((d_el.text or "").strip()) if d_el is not None else ""
                                    if cid and title:
                                        row = (st, sp, title, desc)
                                        new_id.setdefault(cid, []).append(row)
                                        cc = id_to_cc.get(cid) or _cid_cc(cid, url_cc)
                                        nms = id_to_names.get(cid)
                                        if not nms:
                                            nc = _norm_chan(cid)
                                            nms = [nc] if nc else []
                                        for nm in nms:
                                            new_name.setdefault(nm, []).append(row)
                                            cck = (cc, nm)
                                            own = cc_owner.get(cck)
                                            if own is None:
                                                cc_owner[cck] = cid
                                                own = cid
                                            if own == cid:
                                                new_cc.setdefault(cck, []).append(row)
                                elem.clear()
                except Exception:
                    pass
                finally:
                    if f is not None:
                        try:
                            f.close()
                        except Exception:
                            pass

                if my_gen != self._gen:
                    return

                if not (new_id or new_name):
                    if u.startswith(GITHUB_EPG_BASE):
                        for fb in FALLBACK_EPG_URLS.get(url_cc, ()):
                            if fb not in seen_urls:
                                seen_urls.add(fb)
                                queue.append(fb)
                    continue

                for k in new_id:
                    new_id[k].sort(key=lambda r: r[0])
                for k in new_name:
                    new_name[k].sort(key=lambda r: r[0])
                for k in new_cc:
                    new_cc[k].sort(key=lambda r: r[0])

                _EPG_URL_CACHE[u] = (time.time(), new_id, new_name, new_cc)
                if len(_EPG_URL_CACHE) > 10:
                    oldest = sorted(_EPG_URL_CACHE.items(), key=lambda kv: kv[1][0])[0][0]
                    _EPG_URL_CACHE.pop(oldest, None)

                with self.lock:
                    if my_gen != self._gen:
                        return
                    if cur_idx == 0 and not self.by_id and not self.by_name:
                        self.by_id.update(new_id)
                        self.by_name.update(new_name)
                        self.by_cc.update(new_cc)
                    else:
                        for k, v in new_id.items():
                            self.by_id.setdefault(k, v)
                        for k, v in new_name.items():
                            self.by_name.setdefault(k, v)
                        for k, v in new_cc.items():
                            self.by_cc.setdefault(k, v)
                    self._data_ver += 1
                if done_cb:
                    try:
                        done_cb()
                    except Exception:
                        pass

            with self.lock:
                if my_gen == self._gen:
                    self.loading = False
            if my_gen == self._gen and done_cb:
                try:
                    done_cb()
                except Exception:
                    pass

        t = threading.Thread(target=worker)
        t.daemon = True
        t.start()

    def get_programs(self, ch, srv=None):
        """Gibt Liste von (start_epoch, stop_epoch, time_str, title, desc) für aktiven Sender zurück."""
        now = int(time.time())
        eid = (ch.get("epg_id") or "").lower().strip()
        n_eid = _norm_chan(eid)
        nkey = _norm_chan(ch.get("name") or "")

        rows = None
        cand_keys = _expand_cand_keys(nkey, n_eid)
        ch_cc = _chan_cc(ch)

        # 1. Hauptquelle: GitHub-EPG / XMLTV (DE, AT, CH, NL, BE, TR -> 100 % echte TV-Zeiten + volle Beschreibungen, 0 ms aus RAM)
        rows = None
        xml_rows = self._lookup_xmltv_rows(eid, n_eid, nkey, cand_keys, ch_cc)
        if xml_rows and any(r[1] > now for r in xml_rows):
            rows = xml_rows

        # 2. Fallback: Xtream Live-API (get_short_epg vom Anbieter, z. B. fuer andere Sprachen UK/US/IT/ES/FR/PL/Ex-Yu/AR)
        is_xtream = bool(srv and not srv.get("m3u_url") and ch.get("stream_id"))
        if not rows and is_xtream:
            sid_str = str(ch["stream_id"])
            with self.lock:
                cached = self.xtream_cache.get(sid_str)
            if cached is None:
                cached = self._fetch_xtream_short(srv, sid_str)
            if cached:
                rows = cached

        # 3. Fallback: Schwester-Streams via Live-EPG
        if not rows and is_xtream:
            with self.lock:
                sib_list = []
                for ck in cand_keys:
                    sib_list.extend(self.siblings.get(ck, []))
            if sib_list:
                my_sid = str(ch.get("stream_id") or "")
                tried = set([my_sid] if my_sid else [])
                ordered = sorted(sib_list, key=lambda s: 0 if s.get("epg_id") else 1)
                for sib in ordered:
                    s_sid = str(sib.get("stream_id") or "")
                    if not s_sid or s_sid in tried:
                        continue
                    tried.add(s_sid)
                    with self.lock:
                        sib_rows = self.xtream_cache.get(s_sid)
                    if sib_rows is None:
                        sib_rows = self._fetch_xtream_short(srv, s_sid)
                    if sib_rows:
                        rows = sib_rows
                        break
                if rows and my_sid:
                    with self.lock:
                        self.xtream_cache[my_sid] = rows
                        self._data_ver += 1

        if not rows:
            return []

        upcoming = [r for r in rows if r[1] > now][:8]
        res = []
        for st, sp, title, desc in upcoming:
            t_str = "%s - %s" % (
                time.strftime("%H:%M", time.localtime(st)),
                time.strftime("%H:%M", time.localtime(sp)),
            )
            res.append((st, sp, t_str, _unescape_html(title), _unescape_html(desc)))
        return res

    def peek_now(self, ch):
        """Schneller reiner RAM-Lookup ohne HTTP-Request fuer Senderlisten-Vorschau."""
        if not ch or ch.get("type", "live") != "live":
            return "", ""
        now = int(time.time())
        dver = self._data_ver
        nc = ch.get("_now_c")
        if nc is not None and nc[0] == dver and now < nc[1]:
            return nc[2], nc[3]

        ek = ch.get("_epg_k")
        if ek is None:
            eid = (ch.get("epg_id") or "").lower().strip()
            n_eid = _norm_chan(eid)
            nkey = _norm_chan(ch.get("name") or "")
            cand_keys = _expand_cand_keys(nkey, n_eid)
            ch_cc = _chan_cc(ch)
            ek = (eid, n_eid, nkey, cand_keys, ch_cc)
            ch["_epg_k"] = ek
        else:
            eid, n_eid, nkey, cand_keys, ch_cc = ek

        rows = self._lookup_xmltv_rows(eid, n_eid, nkey, cand_keys, ch_cc)
        if not rows or not any(r[1] > now for r in rows):
            sid = str(ch.get("stream_id") or "")
            if sid:
                with self.lock:
                    rows = self.xtream_cache.get(sid)
        if not rows:
            ch["_now_c"] = (dver, now + 45, "", "")
            return "", ""
        for st, sp, title, _desc in rows:
            if sp > now:
                t_s = time.strftime("%H:%M", time.localtime(st))
                ttl = _unescape_html(title)
                ch["_now_c"] = (dver, min(sp, now + 60), t_s, ttl)
                return t_s, ttl
        ch["_now_c"] = (dver, now + 45, "", "")
        return "", ""

    def _lookup_xmltv_rows(self, eid, n_eid, nkey, cand_keys, ch_cc=""):
        with self.lock:
            rows = None
            eid_cc = _cid_cc(eid, "") if eid else ""
            if eid and (not ch_cc or not eid_cc or eid_cc == ch_cc or (ch_cc in ("AT", "CH") and eid_cc == "DE")):
                rows = self.by_id.get(eid)
            if not rows and ch_cc:
                for ck in cand_keys:
                    ccl = ch_cc.lower()
                    rows = (
                        self.by_cc.get((ch_cc, ck))
                        or self.by_id.get(ck + "." + ccl)
                        or self.by_id.get(ck + ".hd." + ccl)
                    )
                    if rows:
                        break
            if not rows and ch_cc in ("AT", "CH"):
                for ck in cand_keys:
                    rows = (
                        self.by_cc.get(("DE", ck))
                        or self.by_id.get(ck + ".de")
                        or self.by_id.get(ck + ".hd.de")
                    )
                    if rows:
                        break
            if not rows and (not ch_cc or ch_cc in ("DE", "AT", "CH")):
                if nkey:
                    rows = self.by_name.get(nkey)
                if not rows and n_eid:
                    rows = self.by_name.get(n_eid)
                if not rows:
                    for ck in cand_keys:
                        rows = self.by_name.get(ck) or self.by_id.get(ck + ".de")
                        if rows:
                            break
            if not rows:
                for ck in cand_keys:
                    for sib in self.siblings.get(ck, []):
                        sib_cc = _chan_cc(sib)
                        if ch_cc and sib_cc and sib_cc != ch_cc:
                            if not (ch_cc in ("AT", "CH") and sib_cc == "DE"):
                                continue
                        s_eid = (sib.get("epg_id") or "").lower().strip()
                        s_eid_cc = _cid_cc(s_eid, "") if s_eid else ""
                        if ch_cc and s_eid_cc and s_eid_cc != ch_cc:
                            if not (ch_cc in ("AT", "CH") and s_eid_cc == "DE"):
                                continue
                        if s_eid and s_eid in self.by_id:
                            rows = self.by_id.get(s_eid)
                            break
                    if rows:
                        break
            return rows

    def _enrich_descs(self, rows, xml_rows):
        out = []
        for st, sp, title, desc in rows:
            if desc:
                out.append((st, sp, title, desc))
                continue
            t_norm = re.sub(r"[^a-z0-9]+", "", _unescape_html(title).lower())
            best_desc = ""
            # 1. Titel-Match im ±6h Fenster bevorzugt
            for x_st, x_sp, x_t, x_d in xml_rows:
                if not x_d:
                    continue
                xt_norm = re.sub(r"[^a-z0-9]+", "", _unescape_html(x_t).lower())
                if t_norm and (t_norm == xt_norm or (len(t_norm) >= 5 and (t_norm in xt_norm or xt_norm in t_norm))):
                    if abs(x_st - st) <= 6 * 3600:
                        best_desc = x_d
                        break
            # 2. Fallback: exakte Zeit-Überlappung (> 60%)
            if not best_desc:
                dur = max(1, sp - st)
                for x_st, x_sp, _x_t, x_d in xml_rows:
                    if not x_d:
                        continue
                    ov = min(sp, x_sp) - max(st, x_st)
                    if ov > 0 and (ov * 100 / dur) >= 60:
                        best_desc = x_d
                        break
            out.append((st, sp, title, best_desc))
        return out

    def _fetch_xtream_short(self, srv, stream_id):
        try:
            base = normalize_base(srv.get("server", ""))
            u = quote_plus(i18n.u8(srv.get("username", "")))
            p = quote_plus(i18n.u8(srv.get("password", "")))
            url = "%s/player_api.php?username=%s&password=%s&action=get_short_epg&stream_id=%s&limit=8" % (
                base, u, p, quote_plus(str(stream_id))
            )
            data = fetch_json(url, timeout=8)
            listings = data.get("epg_listings") or []
            rows = []
            for e in listings:
                st = int(e.get("start_timestamp") or 0)
                sp = int(e.get("stop_timestamp") or 0)
                if not st or not sp:
                    continue
                title = _unescape_html(_b64_decode(e.get("title") or ""))
                desc = _unescape_html(_b64_decode(e.get("description") or ""))
                rows.append((st, sp, title, desc))
            rows.sort(key=lambda r: r[0])
            with self.lock:
                self.xtream_cache[str(stream_id)] = rows
                self._data_ver += 1
            return rows
        except Exception:
            return []


# ---------------------------------------------------------------- Logo Cache
def _ensure_logo_dir():
    if not os.path.isdir(LOGO_DIR):
        try:
            os.makedirs(LOGO_DIR)
        except Exception:
            pass


def fetch_logo_async(url, cb):
    if not url:
        return
    up = i18n.u8(url)
    if os.path.isfile(up):
        cb(url, up)
        return
    if not url.lower().startswith(("http://", "https://")):
        return
    _ensure_logo_dir()
    key = hashlib.md5(i18n.as_bytes(url)).hexdigest()
    path = os.path.join(LOGO_DIR, key + ".png")
    if os.path.exists(path) and os.path.getsize(path) > 64:
        cb(url, path)
        return

    def worker():
        try:
            data = fetch_bytes(url, timeout=10)
            if not data or len(data) < 64:
                return
            try:
                from PIL import Image
                im = Image.open(io.BytesIO(data)).convert("RGBA")
                im.thumbnail((240, 240), Image.ANTIALIAS if hasattr(Image, "ANTIALIAS") else Image.LANCZOS)
                im.save(path, "PNG")
            except Exception:
                with open(path, "wb") as f:
                    f.write(data)
            cb(url, path)
        except Exception:
            pass

    t = threading.Thread(target=worker)
    t.daemon = True
    t.start()
