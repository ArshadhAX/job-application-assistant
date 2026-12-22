"""Track any job board or careers page that lets a bot read it.

Usage (from the repo folder):
    python sites/track.py check <link>                can a bot read this page? Shows the jobs it finds; saves nothing
    python sites/track.py add <link> --name "Acme careers" [--words marketing,seo] [--places remote,toronto] [--link PATTERN]
                              [--only-new]            track it. --only-new treats the jobs listed today as already seen
    python sites/track.py starters                    free job boards that are ready to use
    python sites/track.py start <id,id or all> --words nurse,carer [--places canada,remote] [--country CA] [--only-new]
    python sites/track.py list                        the sites you track, and how the last run went
    python sites/track.py remove <id>                 stop tracking a site
    python sites/track.py fetch [--mark] [--site ID]  new jobs from every site, into sites/latest.json (--mark records them as seen)
    python sites/track.py advert <job ID or link>     the text of one advert

What it will not do: it follows robots.txt, and stops at logins, bot checks and refusals. It never tries to get round them.
Your list (sites.json) and everything a run saves are private and git-ignored.
"""
import argparse
import hashlib
import html
import http.client
import ipaddress
import json
import os
import pathlib
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser

try:
    import certifi
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
except ImportError:
    pass

HERE = pathlib.Path(__file__).resolve().parent
STARTERS = HERE / "starters.json"
SITES, SEEN, LATEST, STATUS, ADS = (HERE / n for n in ("sites.json", "seen.json", "latest.json", "status.json", "ads"))
UA = "Mozilla/5.0 (personal job-alert script; once daily)"
PAUSE = 2  # seconds between two requests to the same site
LIMIT = 15_000_000  # bytes
LONGEST = 180  # seconds for one page
MOST_WORDS = 5  # searches per board and run


class Refused(Exception):
    """The site does not want this page read by a bot. Stop here."""


class Problem(Exception):
    """The page could not be read, or holds no jobs a bot can see."""


# ---------- reading pages politely ----------

def global_address(text):
    """True for an address on the public internet, also when an older address is wrapped inside a newer one."""
    address = ipaddress.ip_address(text.partition("%")[0])
    inner = None
    if address.version == 6:
        inner = address.ipv4_mapped or address.sixtofour or (address.teredo or [None, None])[1]
        if address in ipaddress.ip_network("64:ff9b::/96"):
            inner = ipaddress.ip_address(int(address) & 0xFFFFFFFF)
    if inner:
        return inner.is_global and not inner.is_multicast
    return address.is_global and not address.is_multicast


def public(url):
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    try:
        return all(global_address(a[4][0]) for a in socket.getaddrinfo(parts.hostname, parts.port or 443))
    except (OSError, ValueError):
        return False


class PublicOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not public(newurl):
            raise Problem("the page sends visitors to an address that is not on the public internet")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url):
    """(status, final address, text). The tests replace this function, so they need no internet."""
    if not public(url):
        raise Problem("this is not a public web address, or the site does not exist")
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    try:
        with urllib.request.build_opener(PublicOnly).open(request, timeout=40) as reply:
            body, until = bytearray(), time.monotonic() + LONGEST
            while part := reply.read1(65536):
                body += part
                if len(body) > LIMIT:
                    raise Problem("the page is too large to read")
                if time.monotonic() > until:
                    raise Problem("the site is too slow to read")
            return reply.status, reply.url, body.decode(reply.headers.get_content_charset() or "utf-8", "replace")
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.url or url, ""
    except (OSError, ValueError, LookupError, http.client.HTTPException) as e:
        raise Problem(f"the site could not be reached ({type(e).__name__})")


def robots_rules(text):
    """[(allowed, path pattern)] for bots with no rules of their own, and the pause they are asked to keep."""
    rules, pause, agents, in_rules = [], 0, [], False
    for line in text.lstrip("\ufeff").splitlines():
        field, colon, value = line.split("#", 1)[0].partition(":")
        field, value = field.strip().lower(), value.strip()
        if not colon:
            continue
        if field == "user-agent":
            agents = [value] if in_rules else agents + [value]
            in_rules = False
        elif field in ("allow", "disallow", "crawl-delay"):
            in_rules = True
            if "*" not in agents:
                continue
            if field == "crawl-delay":
                pause = float(value) if re.fullmatch(r"\d+(\.\d+)?", value) else pause
            elif value:
                rules.append((field == "allow", value))
    return rules, pause


def fits(pattern, path):
    """Looks for the parts between the stars one after the other, so that no pattern can keep it busy for long."""
    first, *rest = pattern.rstrip("$").split("*")
    if not path.startswith(first):
        return False
    at, last = len(first), rest.pop() if rest else None
    for part in rest:
        at = path.find(part, at)
        if at < 0:
            return False
        at += len(part)
    if not pattern.endswith("$"):
        return last is None or path.find(last, at) >= 0
    return at == len(path) if last is None else path.endswith(last) and len(path) - len(last) >= at


def robots_allow(rules, path):
    """The longest matching rule wins, and a tie goes to "allow". * is anything and $ is the end, as in RFC 9309."""
    best = (0, True)
    for allowed, pattern in rules:
        if fits(pattern, path):
            best = max(best, (len(pattern), allowed))
    return best[1]


robots, last_visit = {}, {}


def visit(url):
    parts = urllib.parse.urlsplit(url)
    pause = max(PAUSE, robots.get(parts.netloc, ([], 0))[1])
    time.sleep(max(0, last_visit.get(parts.netloc, 0) + min(pause, 30) - time.monotonic()))
    try:
        return download(url)
    finally:
        last_visit[parts.netloc] = time.monotonic()


def plain_address(url):
    """The address with letters such as ö written the way the web sends them."""
    parts = urllib.parse.urlsplit(url)
    try:
        host = parts.netloc.encode("idna").decode() if not parts.netloc.isascii() else parts.netloc
    except UnicodeError:
        raise Problem("this is not a public web address, or the site does not exist")
    quote = lambda text: urllib.parse.quote(text, safe="%/:=&?~#+!$,;'@()*[]|{}")
    return urllib.parse.urlunsplit((parts.scheme, host, quote(parts.path), quote(parts.query), ""))


def ask_robots(url):
    parts = urllib.parse.urlsplit(url)
    if parts.netloc not in robots:
        status, _, text = visit(f"{parts.scheme}://{parts.netloc}/robots.txt")
        if status >= 500 or status == 429:
            raise Problem("the site's rules for bots (robots.txt) could not be read just now")
        robots[parts.netloc] = robots_rules(text) if status == 200 else ([], 0)  # no such file: no rules
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    if not robots_allow(robots[parts.netloc][0], path):
        raise Refused(f"{parts.netloc} asks bots not to read this page (robots.txt)")


def get(url):
    """(final address, text) of a page that may be read."""
    url = plain_address(url)
    ask_robots(url)
    status, final, text = visit(url)
    if final != url:
        ask_robots(final)
    if status in (401, 403, 429, 999):
        raise Refused(f"the site turns bots away (code {status})")
    if status != 200:
        raise Problem(f"the page is not available (code {status})")
    if re.search(r"/(log-?in|sign-?in|auth|sso)(/|\?|$)", final, re.I) and not re.search(r"/(log-?in|sign-?in|auth|sso)(/|\?|$)", url, re.I):
        raise Refused("the page needs a login")
    if len(text) < 60_000 and re.search(r"cf-chl|challenge-platform|just a moment\.\.\.|verify you are (a )?human|px-captcha|captcha-delivery", text, re.I):
        raise Refused("the site checks that visitors are human")
    return final, text


# ---------- turning pages into jobs ----------

# Characters nobody sees: they could fake text in a terminal, or hide orders to Claude in an advert
HIDDEN = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b\u202a-\u202e\u2060-\u2069\ufeff\U000e0000-\U000e007f]")


def swap_tags(markup, pattern, new):
    """Replace tags. The part after the last ">" holds no whole tag, and leaving it out keeps this quick on broken pages."""
    end = markup.rfind(">") + 1
    return re.sub(pattern, new, markup[:end]) + markup[end:]


def without_blocks(markup):
    """The page without its scripts, styles, menus and so on."""
    out, at, never_closed = [], 0, set()
    opening = re.compile(r"<(script|style|noscript|svg|head|nav|footer)\b", re.I)
    while m := opening.search(markup, at):
        name = m.group(1).lower()
        close = None if name in never_closed else re.compile(f"</{name}>", re.I).search(markup, m.end())
        if close:
            out += [markup[at:m.start()], " "]
            at = close.end()
        else:
            never_closed.add(name)
            out.append(markup[at:m.end()])
            at = m.end()
    return "".join(out) + markup[at:]


def clean(value):
    return re.sub(r"\s+", " ", HIDDEN.sub("", html.unescape(swap_tags(str(value or ""), r"<[^>]+>", " ")))).strip()


def safe_link(url):
    """The address with every character that means something in a terminal written as a code, or nothing if it is not a web address."""
    url, hash_sign, rest = str(url or "").strip().partition("#")
    try:
        url = plain_address(url)
        host = urllib.parse.urlsplit(url).netloc
    except (ValueError, Problem):
        return ""
    if len(url) > 2000 or not re.fullmatch(r"[A-Za-z0-9.-]+(:\d+)?", host) or not re.match(r"https?://", url, re.I):
        return ""
    return urllib.parse.quote(url + hash_sign + rest[:500], safe="%/:=&?~#+,@*")


def plain(markup):
    markup = str(markup or "")
    if "<" not in markup and "&lt;" in markup:
        markup = html.unescape(markup)
    markup = swap_tags(without_blocks(markup), r"(?i)<(br|/p|/li|/h\d|/div|/ul|/tr)\b[^>]*>", "\n")
    text = HIDDEN.sub("", html.unescape(swap_tags(markup, r"<[^>]+>", " ")))
    return "\n".join(line for line in (re.sub(r"\s+", " ", x).strip() for x in text.splitlines()) if line)


def day(value):
    """YYYY-MM-DD from the usual ways of writing a date, or an empty string."""
    if isinstance(value, (int, float)) and value > 1e9:
        return datetime.fromtimestamp(value / (1000 if value > 1e11 else 1), timezone.utc).date().isoformat()
    m = re.search(r"\d{4}-\d\d-\d\d", str(value or ""))
    if m:
        return m.group(0)
    m = re.search(r"\b(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w* (\d{4})", str(value or ""))
    return datetime.strptime(" ".join(m.groups()), "%d %b %Y").date().isoformat() if m else ""


def short_id(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def job(ref, title, url, employer="", location="", posted="", closes="", text=""):
    url, ref = str(url or ""), str(ref or "")
    ref = short_id(ref) if "://" in ref or len(ref) > 100 else ref  # some boards use the address as the ID
    return {"ref": re.sub(r"[^\w-]", "", ref) or short_id(url or str(title)), "title": clean(title)[:300], "employer": clean(employer)[:200], "location": clean(location)[:2000],
            "posted": day(posted), "closes": day(closes), "url": safe_link(url), "text": plain(text)[:60_000]}


def as_json(text):
    try:
        return json.loads(text)
    except ValueError:
        raise Problem("the site's job data could not be read")


def read_greenhouse(site):
    data = as_json(get(f"https://boards-api.greenhouse.io/v1/boards/{site['board']}/jobs?content=true")[1])
    return [job(j["id"], j["title"], j["absolute_url"], j.get("company_name"), (j.get("location") or {}).get("name"),
                j.get("first_published"), j.get("application_deadline"), html.unescape(j.get("content") or "")) for j in data["jobs"]]


def read_lever(site):
    data = as_json(get(f"https://api.lever.co/v0/postings/{site['board']}?mode=json")[1])
    return [job(j["id"], j["text"], j["hostedUrl"], "", ", ".join((j.get("categories") or {}).get("allLocations") or [(j.get("categories") or {}).get("location") or ""])
                + (" (remote)" if j.get("workplaceType") == "remote" else ""), j.get("createdAt"), "",
                "\n".join([j.get("description") or "", *(f"<p>{x.get('text')}</p>{x.get('content')}" for x in j.get("lists") or []), j.get("additional") or ""])) for j in data]


def read_ashby(site):
    data = as_json(get(f"https://api.ashbyhq.com/posting-api/job-board/{site['board']}")[1])
    return [job(j["id"], j["title"], j["jobUrl"], "", "; ".join([j.get("location") or "", *(x.get("location") or "" for x in j.get("secondaryLocations") or [])])
                + (" (remote)" if j.get("isRemote") else ""), j.get("publishedAt"), "", j.get("descriptionHtml")) for j in data["jobs"] if j.get("isListed", True)]


def read_feed(site):
    text = get(site["url"])[1]
    if re.search(r"<!ENTITY", text):
        raise Problem("the feed uses features that are not safe to read")
    try:
        root = ET.fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", text))
    except ET.ParseError:
        raise Problem("the feed could not be read")
    name = lambda node: node.tag.rsplit("}", 1)[-1].lower()
    out = []
    for item in (n for n in root.iter() if name(n) in ("item", "entry")):
        part = {}
        for node in item:
            value = node.get("href") if name(node) == "link" and node.get("href") else "".join(node.itertext())
            part.setdefault(name(node), value.strip())
        link = part.get("link", "")
        out.append(job(short_id(part.get("guid") or part.get("id") or link), part.get("title"), link, part.get("company") or part.get("creator"), part.get("location") or part.get("region"),
                       part.get("pubdate") or part.get("published") or part.get("updated"), part.get("expires_at") or part.get("closing_date"), part.get("encoded") or part.get("description") or part.get("content") or part.get("summary")))
    return out


def postings(page):
    """Every JobPosting a page publishes for search engines."""
    found = []

    def look(node):
        if isinstance(node, list):
            for x in node:
                look(x)
        elif isinstance(node, dict):
            kind = node.get("@type")
            if kind == "JobPosting" or isinstance(kind, list) and "JobPosting" in kind:
                found.append(node)
            else:
                for key in ("@graph", "itemListElement", "item", "mainEntity"):
                    look(node.get(key))
    at, end, opening, closing = 0, page.rfind(">") + 1, re.compile(r"<script\b([^>]*)>", re.I), re.compile(r"</script", re.I)
    while m := opening.search(page, at, end):
        close = closing.search(page, m.end())
        if not close:
            break
        at = close.end()
        if "application/ld+json" in m.group(1).lower():
            try:
                look(json.loads(page[m.end():close.start()], strict=False))
            except (ValueError, RecursionError):
                continue
    return found


def from_posting(p, base):
    places = p.get("jobLocation") or []
    address = [(x.get("address") if isinstance(x, dict) else x) or {} for x in (places if isinstance(places, list) else [places])]
    names = [", ".join(str(a[k]["name"] if isinstance(a[k], dict) else a[k]) for k in ("addressLocality", "addressCountry") if a.get(k)) if isinstance(a, dict) else str(a) for a in address]
    ident, org = p.get("identifier"), p.get("hiringOrganization")
    url = urllib.parse.urljoin(base, str(p.get("url") or ""))
    remote = " (remote)" if "TELECOMMUTE" in str(p.get("jobLocationType")) else ""
    return job(ident.get("value") if isinstance(ident, dict) else short_id(url + str(p.get("title"))), p.get("title"), url, org.get("name") if isinstance(org, dict) else org,
               "; ".join(n for n in names if n) + remote, p.get("datePosted"), p.get("validThrough"), html.unescape(str(p.get("description") or "")))


def pages(site):
    """The addresses to read. {page} stands for the page number, up to "pages"; {word} is searched for once per word, at most 5."""
    urls = [site["url"]]
    if "{word}" in site["url"]:
        urls = [site["url"].replace("{word}", urllib.parse.quote(w)) for w in site["words"][:MOST_WORDS]]
    if "{page}" not in site["url"]:
        return urls
    return [u.replace("{page}", str(n)) for u in urls for n in range(1, min(int(site.get("pages", 1)), 10) + 1)]


def read_postings(site):
    out = []
    for url in pages(site):
        final, page = get(url)
        out += [from_posting(p, final) for p in postings(page)]
    return out


class Links(HTMLParser):
    """Every link on a page: (address, heading inside it or else its text)."""

    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.found, self.href, self.words, self.heading, self.in_heading, self.quiet = base, [], None, [], [], 0, 0

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.close_link()
            href = dict(attrs).get("href")
            try:
                self.href = urllib.parse.urldefrag(urllib.parse.urljoin(self.base, href.strip()))[0] if href and len(href) < 2000 else None
            except ValueError:  # not an address at all
                self.href = None
        elif re.fullmatch(r"h[1-6]", tag):
            self.in_heading += 1
        elif tag in ("script", "style", "svg"):
            self.quiet += 1

    def handle_endtag(self, tag):
        if tag == "a":
            self.close_link()
        elif re.fullmatch(r"h[1-6]", tag):
            self.in_heading = max(0, self.in_heading - 1)
        elif tag in ("script", "style", "svg"):
            self.quiet = max(0, self.quiet - 1)

    def handle_data(self, text):
        if self.href and not self.quiet:
            (self.heading if self.in_heading else self.words).append(text)

    def close_link(self):
        if self.href:
            self.found.append((self.href, clean(" ".join(self.heading if clean(" ".join(self.heading)) else self.words))))
        self.href, self.words, self.heading = None, [], []


def links(page, base):
    parser = Links(base)
    parser.feed(page)
    parser.close_link()
    return parser.found


BUTTONS = re.compile(r"(apply( now)?|view|details?|(read|learn|see|view) (more|job|details?|role)|more|share|save|open|here|next|previous|\d+|)\W*", re.I)


def read_links(site):
    pattern, out = re.compile(site["link"]), {}
    for url in pages(site):
        for href, text in links(get(url)[1], url):
            m = pattern.search(href)
            if m and not BUTTONS.fullmatch(text) and not CATEGORY.search(text) and href not in out:
                out[href] = job(m.group(1) if m.groups() and m.group(1) else short_id(href), text[:160], href)
    return list(out.values())


def dig(data, path):
    for step in path.split("."):
        data = data[int(step)] if isinstance(data, list) and step.isdigit() and int(step) < len(data) else data.get(step) if isinstance(data, dict) else None
    return data


def read_json(site):
    """A public data address, for pages that build their list in the browser. "items" and "fields" say where things are in it."""
    out = []
    for url in pages(site):
        data = as_json(get(url)[1])
        items = dig(data, site["items"]) if site.get("items") else data
        if not isinstance(items, list):
            raise Problem("the site's job data is not where the settings say")
        for item in items:
            part = {k: dig(item, path) for k, path in site["fields"].items()}
            link = site["job_url"].replace("{id}", str(part.get("id"))) if site.get("job_url") else urllib.parse.urljoin(url, str(part.get("url") or ""))
            place = part.get("location")
            place = ", ".join(map(str, place)) if isinstance(place, list) else str(place or "")
            if part.get("remote") is True and "remote" not in place.lower():
                place = f"{place} (remote)".strip()
            out.append(job(part.get("id"), part.get("title"), link, part.get("employer"), place, part.get("posted"), part.get("closes"), part.get("text")))
    return out


READERS = {"greenhouse": read_greenhouse, "lever": read_lever, "ashby": read_ashby, "feed": read_feed, "postings": read_postings, "links": read_links, "json": read_json}


def read(site):
    """The jobs a site lists, with the site's own name where no employer is given."""
    try:
        jobs = READERS[site["method"]](site)
    except (Refused, Problem):
        raise
    except Exception as e:  # whatever a page holds, it must not stop the other sites
        raise Problem(f"the site's jobs are not laid out as expected ({type(e).__name__})")
    return [{**j, "employer": j["employer"] or site.get("employer", "")} for j in {j["ref"]: j for j in jobs if j["title"]}.values()]


# ---------- checking a link ----------

PLATFORMS = [  # careers pages that many companies share, each with a public address for its jobs
    ("greenhouse", r"(?:job-boards|boards)\.greenhouse\.io/embed/job_board(?:/js)?\?(?:[^\"'\s]{0,300}&)?for=([\w-]+)"),
    ("greenhouse", r"(?:job-boards|boards|boards-api)\.greenhouse\.io/(?:v1/boards/)?(?!embed\b|v1\b)([\w-]+)"),
    ("lever", r"(?:jobs|api)\.lever\.co/(?:v0/postings/)?(?!v0\b)([\w-]+)"),
    ("ashby", r"jobs\.ashbyhq\.com/([\w.%-]+)"),
]


COMPANY_BOARDS = {method for method, _ in PLATFORMS}  # their data says plainly when there are no openings


def platforms(text):
    """The company boards a page or a link names, without repeats."""
    text = text.replace("\\/", "/").replace("&amp;", "&")
    return [dict(x) for x in dict.fromkeys((("method", method), ("board", board)) for method, pattern in PLATFORMS for board in re.findall(pattern, text))]


CATEGORY = re.compile(r"\b(jobs|careers|vacancies|openings)$", re.I)  # "Marketing jobs" leads to another list, not to a job
JOB_WORDS = (r"job|career|vacanc|position|opening|opportunit|roles?\b|recruitment"  # and the same in other languages
             r"|stelle|karriere|emploi|offre|carriere|recrutement|emple[oa]|trabaj|vacante|oferta|vaga|carreira|lavor|offert|posizion|carrier|vacature|werken"
             r"|ledig|stilling|jobb|tyopaik|prac[ay]|karier|allas|kariyer|ilan|lowongan|karir|viec-lam|tuyen-dung|vakan|rabot|robota|recruit|saiyo|kyujin|wazifa|wazaif")


def link_groups(page, base):
    """Link shapes that look like a list of jobs, the best one first."""
    groups = {}
    for href, text in links(page, base):
        parts = urllib.parse.urlsplit(href)
        if parts.scheme not in ("http", "https") or BUTTONS.fullmatch(text) or len(text) < 5 or CATEGORY.search(text):
            continue
        head, _, tail = parts.path.rstrip("/").rpartition("/")
        root = re.escape(f"{parts.scheme}://{parts.netloc}")
        ident = re.search(r"(?:^|&)([\w-]*id|job|jc)=([\w-]+)", parts.query, re.I)
        if ident:
            shapes = [(parts.path, f"{re.escape(parts.path)}\\?(?:.*&)?{re.escape(ident.group(1))}=([\\w-]+)")]
        elif tail and head:
            steps = ["[0-9]+" if x.isdigit() else re.escape(x) for x in head.split("/")]
            shapes = [(head, "/".join(steps) + "/[^/?]+/?$")]
            at = max((n for n, x in enumerate(steps) if re.search(JOB_WORDS, x, re.I)), default=0)
            if at > 1:  # /companies/acme/jobs/designer: every company has its own folder
                shapes.append((head, "/".join([*steps[:at - 1], "[^/]+", *steps[at:]]) + "/[^/?]+/?$"))
        else:
            continue
        for where, shape in shapes:
            if re.search(JOB_WORDS, where, re.I):
                groups.setdefault(f"^{root}{shape}", set()).add(href)
    return [shape for shape, found in sorted(groups.items(), key=lambda g: -len(g[1])) if len(found - {base}) >= 2]


def is_feed(page):
    start = re.sub(r"^\s*<\?xml[^>]*\?>", "", page).lstrip()
    while start.startswith("<!--") and "-->" in start:
        start = start.partition("-->")[2].lstrip()
    return bool(re.match(r"<(rss|feed|rdf:RDF)\b", start))


def work_out(url, link=None):
    """(settings, jobs, sure). Tries the most dependable way first; "sure" is False when a person must confirm the list."""
    tried = []

    def attempt(site):
        try:
            jobs = read(site)
        except (Refused, Problem) as e:
            tried.append(f"{site['method']}: {e}")
            return None
        return jobs or None
    if link:
        jobs = attempt({"url": url, "method": "links", "link": link})
        if jobs:
            return {"method": "links", "link": link}, jobs, False
        raise Problem(tried[-1] if tried else "no link on the page matches that pattern")
    for known in platforms(url)[:1]:
        return known, read({"url": url, **known}), True  # a refusal is the answer, and an empty list means no openings today
    final, page = get(url.replace("{page}", "1"))
    if is_feed(page):
        jobs = attempt({"url": url, "method": "feed"})
        if jobs:
            return {"method": "feed"}, jobs, True
        raise Problem(tried[-1].partition(": ")[2] if tried else "the feed is empty")
    named = platforms(page)  # more than two boards: a page about many companies, not one company's careers page
    boards = [(known, attempt({"url": url, **known}) or []) for known in named] if len(named) < 3 else []
    if any(jobs for _, jobs in boards):
        known, jobs = max(boards, key=lambda b: len(b[1]))
        return known, jobs, False  # the page may link to another company's jobs
    if len(postings(page)) > 1:
        jobs = attempt({"url": url, "method": "postings"})
        if jobs:
            return {"method": "postings"}, jobs, True
    feeds = [t for t in re.findall(r"(?i)<link\b[^>]*>", page[:page.rfind(">") + 1]) if re.search(r"(?i)application/(rss|atom)\+xml", t)]
    for tag in feeds[:20]:
        href = re.search(r"""href=["']([^"']+)""", tag)
        if href and re.search(JOB_WORDS, tag, re.I):  # not the company's news feed
            feed = urllib.parse.urljoin(final, html.unescape(href.group(1)))
            jobs = attempt({"url": feed, "method": "feed"})
            if jobs:
                return {"method": "feed", "url": feed}, jobs, False
    for shape in link_groups(page, final)[:1]:
        found = [(h, t) for h, t in links(page, final) if re.search(shape, h) and not BUTTONS.fullmatch(t) and not CATEGORY.search(t)]
        jobs = {h: job(None, t[:160], h) for h, t in found}
        if jobs:
            return {"method": "links", "link": shape}, list(jobs.values()), False
    if tried:
        raise Problem(tried[-1].partition(": ")[2])
    if len(plain(page)) < 600 or re.search(r"""id=["'](root|app|__next|__nuxt)["']""", page):
        raise Problem("the page builds its list in the browser, so a bot sees no jobs in it")
    raise Problem("no list of jobs was found on this page")


HOW = {"greenhouse": "its Greenhouse job data", "lever": "its Lever job data", "ashby": "its Ashby job data", "feed": "its feed", "links": "the job links on the page",
       "postings": "the job details it publishes for search engines", "json": "its public job data"}


def show(jobs, most=8):
    for j in jobs[:most]:
        print("  -", " | ".join(x for x in (j["title"], j["employer"], j["location"], j["url"]) if x))
    if len(jobs) > most:
        print(f"  ... and {len(jobs) - most} more")


def check(url, link=None):
    try:
        site, jobs, sure = work_out(url, link)
    except Refused as e:
        print(f"RESULT: NOT ALLOWED\n{e}. Do not try to get round this. Look for the same jobs on the employer's own careers page.")
        return 2
    except Problem as e:
        print(f"RESULT: NO JOBS READ\n{e}.")
        return 1
    print(f"RESULT: {'WORKS' if sure else 'CONFIRM'}\nRead from {HOW[site['method']]}: {len(jobs)} job(s).")
    if not jobs:
        print("The page can be tracked; it has no openings today.")
    show(jobs)
    if site["method"] == "links":
        print("LINK PATTERN:", site["link"])
    if not sure:
        print("Compare this with the page: are these its jobs, and is anything missing? A long list may continue on more pages.")
    print("Also read the site's terms of use: robots.txt does not cover those.")
    return 0


# ---------- your list of sites ----------

def load(path, default):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else default


def save(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# Places too broad for a word filter: the daily task judges these against "Where I can work"
ANYWHERE = re.compile(r"\b(worldwide|anywhere|global|europe|eu|emea|latam|latin america|(north|south|central) america|americas|apac|asia|asia pacific|africa|mena|middle east|oceania)\b", re.I)


def wanted(site, j):
    """True if the title has one of the words and the place is one of the places. An advert open to anywhere or to a whole region, or that names no place, is kept."""
    has = lambda words, text: not words or any(re.search(r"(?<!\w)" + re.escape(w.strip()), text, re.I) for w in words if w.strip())
    return bool(has(site.get("words"), j["title"]) and (site.get("by_country") or not j["location"] or ANYWHERE.search(j["location"]) or has(site.get("places"), j["location"])))


def split(text):
    return [w.strip() for w in text.split(",") if w.strip()]


def report_added(site, jobs, only_new):
    chosen = [j for j in jobs if wanted(site, j)]
    if only_new:
        remember(site, jobs)
    print(f"ADDED {site['id']}: {len(jobs)} job(s) listed, {len(chosen)} pass your words and places" + (". They count as seen; only later ones will be reported." if only_new else ""))
    show(chosen)


def add(a):
    sites = load(SITES, [])
    ident = re.sub(r"[^a-z0-9]+", "-", a.name.lower()).strip("-")
    if not re.search("[a-z]", ident) or not a.name.isascii():  # a name in another alphabet: use the address
        ident = re.sub(r"[^a-z0-9]+", "-", (urllib.parse.urlsplit(plain_address(a.url)).hostname or "site").removeprefix("www.").lower()).strip("-")
    if any(s["id"] == ident for s in sites):
        sys.exit(f"ERROR you already track a site called {ident}. Remove it first, or choose another name")
    try:
        found, jobs, _ = work_out(a.url, a.link)
    except (Refused, Problem) as e:
        sys.exit(f"ERROR not added: {e}")
    site = {"id": ident, "name": a.name, "url": a.url, **found, "words": split(a.words), "places": split(a.places)}
    if a.pages > 1 and "{page}" in site["url"]:
        site["pages"] = a.pages
    if a.employer or found["method"] in ("lever", "ashby"):  # these two do not name the company, only its board
        site["employer"] = a.employer or urllib.parse.unquote(found["board"])
    save(SITES, sites + [site])
    report_added(site, jobs, a.only_new)
    return 0


def starters():
    using = {s["id"] for s in load(SITES, [])}
    for s in load(STARTERS, []):
        print(f"{s['id']}: {s['name']} | {s['covers']} | conditions: {s['conditions']} | terms: {s['terms']}" + (" | you track this one" if s["id"] in using else ""))
    return 0


def start(a):
    offered, sites, words = {s["id"]: s for s in load(STARTERS, [])}, load(SITES, []), split(a.words)
    chosen = list(offered) if a.ids == "all" else split(a.ids)
    unknown = [i for i in chosen if i not in offered]
    if unknown or not chosen:
        sys.exit(f"ERROR no starter is called {', '.join(unknown) or 'that'}. See: python sites/track.py starters")
    if not words:
        sys.exit("ERROR these boards list every kind of job, so give --words, for example --words \"nurse,carer\"")
    if a.country and not re.fullmatch("[A-Za-z]{2}", a.country):
        sys.exit("ERROR --country is the two-letter code of your country, such as LK, BR or DE")
    if len(words) > MOST_WORDS:
        print(f"NOTE    boards that search by word use only your first {MOST_WORDS}: {', '.join(words[:MOST_WORDS])}")
    failed = False
    for ident in chosen:
        if any(s["id"] == ident for s in sites):
            print(f"SKIPPED {ident}: you already track it")
            continue
        site = {k: v for k, v in offered[ident].items() if k not in ("covers", "country", "conditions")}
        extra = offered[ident].get("country", "")
        site["url"] = site["url"].replace("{country}", extra + a.country.upper() if extra and a.country else "")
        site.update(words=words, places=split(a.places))
        if extra and a.country:
            site["by_country"] = a.country.upper()  # the board itself keeps only jobs open to this country
        try:
            jobs = read(site)
        except (Refused, Problem) as e:
            failed = True
            print(f"PROBLEM {site['name']} was not added: {e}")
            continue
        sites.append(site)
        save(SITES, sites)
        report_added(site, jobs, a.only_new)
        print(f"NOTE    {site['name']} asks you to: {offered[ident]['conditions']}. Terms: {site['terms']}")
    return 1 if failed else 0


def listing():
    status = load(STATUS, {})
    sites = load(SITES, [])
    for s in sites:
        last = status.get("sites", {}).get(s["id"])
        ran = "not run yet" if not last else f"problem: {last['problem']}" if last["problem"] else f"{last['listed']} listed, {last['new']} new"
        print(f"{s['id']}: {s['name']} | {s['url']} | words: {', '.join(s.get('words') or ['any'])} | places: {', '.join(s.get('places') or ['any'])} | {ran}")
    print(f"{len(sites)} site(s) tracked" + (f", last run {status['checked']}" if status.get("checked") else ""))
    return 0


def remove(ident):
    sites = load(SITES, [])
    if not any(s["id"] == ident for s in sites):
        sys.exit(f"ERROR no site is called {ident}. See: python sites/track.py list")
    save(SITES, [s for s in sites if s["id"] != ident])
    print(f"REMOVED {ident}. Jobs already in your sheet stay there.")
    return 0


# ---------- the daily run ----------

def same_job(j):
    """What a job posted twice has in common. Without an employer nothing is certain: many companies look for a "Software Engineer"."""
    if not j["employer"]:
        return None
    norm = lambda s: re.sub(r"[\W_]+", " ", s.lower()).strip()
    return norm(j["title"]) + "|" + norm(j["employer"]) + "|" + norm(j["location"])


def remember(site, jobs):
    seen = load(SEEN, {"ids": [], "keys": []})
    save(SEEN, {"ids": sorted({*seen["ids"], *(f"{site['id']}:{j['ref']}" for j in jobs)}), "keys": sorted({*seen["keys"], *filter(None, map(same_job, jobs))})})


def fetch(mark, only=None):
    sites = [s for s in load(SITES, []) if only in (None, s["id"])]
    if only and not sites:
        sys.exit(f"ERROR no site is called {only}. See: python sites/track.py list")
    seen, before = load(SEEN, {"ids": [], "keys": []}), load(STATUS, {}).get("sites", {})
    ids, keys, new, status = set(seen["ids"]), set(seen["keys"]), [], {}
    for site in sites:
        record = {"name": site["name"], "listed": 0, "new": 0, "problem": None}
        status[site["id"]] = record
        try:
            jobs = read(site)
        except (Refused, Problem) as e:
            record["problem"] = str(e)
            print(f"PROBLEM {site['name']}: {e}")
            continue
        record["listed"] = len(jobs)
        if not jobs and site["method"] not in COMPANY_BOARDS and "{word}" not in site["url"] and before.get(site["id"], {}).get("listed"):
            record["problem"] = f"it listed {before[site['id']]['listed']} job(s) last time and none now, so the page may have changed"
            print(f"PROBLEM {site['name']}: {record['problem']}")
        chosen = [j for j in jobs if wanted(site, j)]  # a job your words leave out is not marked as seen: it comes back if you change them
        for j in chosen:
            ident = f"{site['id']}:{j['ref']}"
            if ident in ids or same_job(j) in keys:
                continue
            keys.update(filter(None, [same_job(j)]))
            advert = ""
            if len(j["text"]) > 200:
                path = ADS / (re.sub(r"[^\w-]", "_", ident) + ".txt")
                try:
                    ADS.mkdir(exist_ok=True)
                    path.write_text(j["text"], encoding="utf-8")
                    advert = path.as_posix()
                except OSError:
                    pass  # the daily task then reads the page itself
            new.append({"id": ident, "site": site["name"], **{k: j[k] for k in ("title", "employer", "location", "posted", "closes", "url")}, "advert": advert})
            record["new"] += 1
        if mark:
            remember(site, chosen)
        print(f"OK      {site['name']}: {len(jobs)} listed, {len(chosen)} pass your words and places, {record['new']} new")
    if not only:  # trying out one site leaves the daily files alone
        save(LATEST, new)
        if mark:
            save(STATUS, {"checked": datetime.now().isoformat(timespec="minutes"), "sites": {i: r if not r["problem"] or r["listed"] else {**r, "listed": before.get(i, {}).get("listed", 0)} for i, r in status.items()}})
    else:
        show(new, 15)
    print(f"TOTAL   {len(new)} new job(s) from {len(sites)} site(s)" + ("" if only else ", in sites/latest.json"))
    return 0


def advert(which):
    """Takes a job's ID, so that no address from a website has to be typed into a terminal. A link works too."""
    url = next((j["url"] for j in load(LATEST, []) if j["id"] == which), which)
    if "://" not in url:
        sys.exit("ERROR no job with this ID is in sites/latest.json, or it has no link")
    try:
        final, page = get(url)
    except (Refused, Problem) as e:
        sys.exit(f"ERROR {e}")
    found = postings(page)
    print(from_posting(found[0], final)["text"] if len(found) == 1 else plain(page)[:12000])
    return 0


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Track any job board or careers page that lets a bot read it.")
    sub = ap.add_subparsers(dest="job", required=True)
    c, d = sub.add_parser("check", help="can a bot read this page?"), sub.add_parser("add", help="track a site")
    sub.add_parser("starters", help="free job boards that are ready to use")
    e = sub.add_parser("start", help="track one or more of the starters")
    e.add_argument("ids", help="the starters' ids separated by commas, or all")
    e.add_argument("--country", default="", help="two-letter code of your country, for boards that can use it")
    for p in (c, d):
        p.add_argument("url")
        p.add_argument("--link", help="pattern (regular expression) that the address of every job on the page matches")
    d.add_argument("--name", required=True, help="what to call the site")
    for p in (d, e):
        p.add_argument("--words", default="", help="only titles with one of these words, separated by commas")
        p.add_argument("--places", default="", help="only these places, separated by commas; adverts open to anywhere or a whole region, or that name no place, are kept")
        p.add_argument("--only-new", action="store_true", help="treat the jobs listed today as already seen")
    d.add_argument("--employer", default="", help="for a careers page that does not name the company")
    d.add_argument("--pages", type=int, default=1, help="how many pages to read when the address holds {page}; at most 10")
    sub.add_parser("list", help="the sites you track")
    sub.add_parser("remove", help="stop tracking a site").add_argument("id")
    f = sub.add_parser("fetch", help="new jobs from every site")
    f.add_argument("--mark", action="store_true", help="record them as seen")
    f.add_argument("--site", help="try out one site; saves nothing unless you add --mark")
    sub.add_parser("advert", help="the text of one advert").add_argument("which", help="its ID in sites/latest.json, or a link")
    a = ap.parse_args()
    return {"check": lambda: check(a.url, a.link), "add": lambda: add(a), "starters": starters, "start": lambda: start(a), "list": listing, "remove": lambda: remove(a.id),
            "fetch": lambda: fetch(a.mark, a.site), "advert": lambda: advert(a.which)}[a.job]()


if __name__ == "__main__":
    sys.exit(main())
