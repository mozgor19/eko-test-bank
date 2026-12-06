"""Read official EKO201E exam announcements; never scrape during app requests."""
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup

NEWS_URL = "https://econ.itu.edu.tr/haberler"
DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "exam_announcements.json"
ISTANBUL = timezone(timedelta(hours=3))
MONTHS_EN = "January February March April May June July August September October November December".split()
MONTHS_TR = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()
MONTH_NUMBER = {month.lower(): i for i, month in enumerate(MONTHS_EN, 1)}
MONTH_NUMBER.update({month[:3].lower(): i for i, month in enumerate(MONTHS_EN, 1)})
MONTH = "(?:" + "|".join(sorted(MONTH_NUMBER, key=len, reverse=True)) + ")"
DATE_TIME = re.compile(
    rf"\b(?:(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<month>{MONTH})|"
    rf"(?P<month_first>{MONTH})\s+(?P<day_second>\d{{1,2}})(?:st|nd|rd|th)?)"
    r"(?:\s*,?\s+(?P<year>20\d{2}))?(?:\s*,\s*|\s+)(?:at\s+)?(?P<hour>\d{1,2})[:.](?P<minute>\d{2})\b",
    re.I,
)
ARTICLE_PATH = re.compile(r"/(?:haberdetay|haber-detay|haberler)/(?P<year>20\d{2})/(?P<month>\d{2})/(?P<day>\d{2})/[^/]+/?$", re.I)
LABEL = r"(?:make[ -]?up|quiz|midterm|final)"
EXPLICIT = re.compile(rf"\b(?:EKO\s*201E\s*)?(?P<label>{LABEL})(?:\s+exam)?\s*(?:\((?P<mode>[^)]{{1,100}})\))?\s+(?:exam\s+)?(?:will\s+be\s+held|will\s+take\s+place|is\s+scheduled)\s+(?:on\s+)?(?P<when>(?:[^.!?]|\.(?=\d)){{1,150}})", re.I)
GENERIC = re.compile(r"\b(?:the\s+)?exam\s+(?:will\s+be\s+held|will\s+take\s+place|is\s+scheduled)\s+(?:on\s+)?(?P<when>(?:[^.!?]|\.(?=\d)){1,150})", re.I)
KINDS = {"quiz": ("Quiz Sınavı", "Quiz"), "midterm": ("Vize Sınavı", "Midterm"), "final": ("Final Sınavı", "Final"), "makeup": ("Mazeret Sınavı", "Make-up Exam")}
MODES = {"face-to-face": (" (yüz yüze)", " (Face-to-face)"), "online": (" (çevrim içi)", " (Online)"), "": ("", "")}


def kind_of(label):
    return re.sub(r"[\s-]", "", label.lower())


def title_kinds(title):
    if re.search(r"\b(?:grades?|results?|solutions?|answer\s+keys?)\b", title, re.I):
        return set()
    if re.search(r"make[ -]?up", title, re.I):
        return {"makeup"}
    return {kind_of(m.group()) for m in re.finditer(r"\b(?:quiz|midterm|final)\b", title, re.I)}


def publication(url):
    parts = urlsplit(url)
    match = ARTICLE_PATH.fullmatch(parts.path)
    if parts.scheme != "https" or parts.netloc != "econ.itu.edu.tr" or not match:
        raise ValueError("Unexpected announcement URL")
    return date(*(int(match.group(k)) for k in ("year", "month", "day")))


def discover(html):
    """Use the visible title rather than the URL slug (which may be mistyped)."""
    found = {}
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        title = " ".join(a.get_text(" ", strip=True).split())
        if not re.search(r"\bEKO\s*201E\b", title, re.I) or not title_kinds(title):
            continue
        url = urljoin(NEWS_URL, a["href"])
        try:
            published = publication(url)
        except ValueError:
            continue
        found[url] = (title, url, published)
    if not found:
        raise ValueError("No EKO201E exam announcement links found; site may have changed")
    return sorted(found.values(), key=lambda x: x[2], reverse=True)


def parse_datetime(text, published):
    match = DATE_TIME.search(text)
    if not match:
        return None
    month = MONTH_NUMBER[(match["month"] or match["month_first"]).lower()]
    day = int(match["day"] or match["day_second"])
    year = int(match["year"] or published.year)
    try:
        dt = datetime(year, month, day, int(match["hour"]), int(match["minute"]), tzinfo=ISTANBUL)
        if not match["year"] and dt.date() < published:
            dt = dt.replace(year=year + 1)
    except ValueError:
        return None
    # Publication date isn't the exam date; infer a missing year only within
    # a reasonable announcement window (including December -> January).
    if not published <= dt.date() <= published + timedelta(days=180):
        return None
    return dt


def exam_mode(text):
    if re.search(r"face\s*[- ]\s*to\s*[- ]\s*face|in.person", text, re.I):
        return "face-to-face"
    if re.search(r"online|moodle", text, re.I):
        return "online"
    return ""


def parse_article(title, url, published, html):
    kinds = title_kinds(title)
    soup = BeautifulSoup(html, "html.parser")
    content = soup.select_one(".content-area.news")
    if content is None:
        raise ValueError(f"Announcement article body not found: {url}")
    body = " ".join(content.get_text(" ", strip=True).split())
    term = re.search(r"\b(20\d{2})\s+(fall|spring|summer)\b", title, re.I)
    term_key = term.group().lower() if term else ""
    records = {}

    def add(kind, match, mode):
        dt = parse_datetime(match["when"], published)
        if dt is None:
            raise ValueError(f"Unrecognized exam date/time in {url}: {match['when']!r}")
        record = {"kind": kind, "term": term_key, "starts_at": dt.isoformat(), "mode": mode,
                  "url": url, "published": published.isoformat()}
        if kind in records and records[kind]["starts_at"] != record["starts_at"]:
            raise ValueError(f"Conflicting exam dates in {url}")
        records[kind] = record

    for match in EXPLICIT.finditer(body):
        kind = kind_of(match["label"])
        if kind in kinds:
            add(kind, match, exam_mode(match["mode"] or match["when"]))
    # Some single-exam announcements use 'The exam will take place on ...'.
    if len(kinds) == 1 and not records:
        match = GENERIC.search(body)
        if match:
            add(next(iter(kinds)), match, exam_mode(match["when"]))
    return list(records.values())


def fetch(url):
    request = Request(url, headers={"User-Agent": "ekoTestBank/1.0 (weekly official exam announcement check)"})
    with urlopen(request, timeout=25) as response:
        if urlsplit(response.geturl()).netloc != "econ.itu.edu.tr" or urlsplit(response.geturl()).scheme != "https":
            raise ValueError("Unexpected redirect from university site")
        payload = response.read(2_000_001)
        if len(payload) > 2_000_000:
            raise ValueError("Unexpectedly large university page")
        return payload.decode("utf-8")


def load_records(path=DATA_PATH):
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    if isinstance(raw, dict):
        date.fromisoformat(raw["last_successful_check"])
        raw = raw["exams"]
    if not isinstance(raw, list):
        raise ValueError("Invalid exam data")
    for record in raw:
        publication(record["url"])
        if record["kind"] not in KINDS or record["mode"] not in MODES:
            raise ValueError("Invalid exam kind or mode")
        if datetime.fromisoformat(record["starts_at"]).utcoffset() != timedelta(hours=3):
            raise ValueError("Invalid exam timezone")
        date.fromisoformat(record["published"])
    return raw


def upcoming_exams(records, now=None):
    now = now or datetime.now(ISTANBUL)
    return sorted((record for record in records if datetime.fromisoformat(record["starts_at"]) >= now),
                  key=lambda record: record["starts_at"])


def refresh(path=DATA_PATH, today=None, fetch_page=fetch):
    """Save only validated upcoming dates; failures leave the last good file intact."""
    today = today or datetime.now(ISTANBUL).date()
    records = {(r["kind"], r["term"]): r for r in load_records(path)}
    discovered = discover(fetch_page(NEWS_URL))
    for title, url, published in discovered:
        if not today - timedelta(days=180) <= published <= today:
            continue
        for record in parse_article(title, url, published, fetch_page(url)):
            key = (record["kind"], record["term"])
            known = records.get(key)
            if known is None or record["published"] >= known["published"]:
                records[key] = record
    output = sorted((r for r in records.values() if datetime.fromisoformat(r["starts_at"]).date() >= today),
                    key=lambda r: (r["starts_at"], r["kind"], r["term"]))
    # The actual last successful crawl is useful for verifying freshness even
    # outside exam season. Record it alongside the announcements.
    serialized = json.dumps({"last_successful_check": today.isoformat(), "exams": output},
                            ensure_ascii=False, indent=2) + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != serialized:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(serialized, encoding="utf-8")
        tmp.replace(path)
    return output


def format_exam(record):
    dt = datetime.fromisoformat(record["starts_at"])
    name_tr, name_en = KINDS[record["kind"]]
    mode_tr, mode_en = MODES[record["mode"]]
    return (name_tr, name_en, mode_tr, mode_en,
            f"{dt.day} {MONTHS_TR[dt.month - 1]} {dt.year}, {dt:%H:%M}",
            f"{dt.day} {MONTHS_EN[dt.month - 1]} {dt.year}, {dt:%H:%M}")


if __name__ == "__main__":
    for exam in refresh():
        print(f"Confirmed: {exam['kind']} {exam['starts_at']} ({exam['url']})")
