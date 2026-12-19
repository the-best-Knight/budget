"""Read a myPay Leave and Earnings Statement (LES) PDF for pay and TSP numbers.

An LES carries a name and a Social Security number, so it gets careful handling:
- The PDF is read from memory and never written anywhere: not to disk, the database, a log or an
  error message. The caller drops it as soon as read() returns.
- Name, SSN and address lines come out of the text first, before anything looks for numbers. Any
  other SSN-shaped number (123-45-6789 or nine digits in a row) is blanked too.
- Errors are fixed sentences. Nothing from the file, and no exception text, is ever repeated back.
- It all runs here. No outside service sees the file.

The result is only numbers in cents, percents in hundredths and the month the LES covers. Nothing
is saved: the page shows it to be checked first, then saves pay and TSP the usual way.
"""
import io
import logging
import re
import time
from collections import defaultdict, deque
from pathlib import Path

MAX_PDF = 2 * 1024 * 1024   # an LES is one or two pages, well under this
MAX_PAGES = 4
SAMPLE = Path(__file__).parent / "samples" / "les-sample.pdf"   # made-up numbers, for the demo and trying it out
READS_PER_WINDOW, WINDOW = 10, 600   # per person: 10 reads in 10 minutes

# pypdf's warnings can quote bits of the file it's reading, so it gets no say in the logs. Its
# loggers (pypdf._reader and the rest) take their level from this one.
logging.getLogger("pypdf").setLevel(logging.CRITICAL + 1)


class LesError(Exception):
    """A fixed, plain sentence about why the file couldn't be read."""


UNREADABLE = "That file isn't an LES we can read. Download it from myPay again as a PDF."

SSN = re.compile(r"(?<!\d)\d{3}[- ]?\d{2}[- ]?\d{4}(?!\d)")
IDENTITY = re.compile(r"\bNAME\b|SOC\.?\s*SEC\.?\s*NO|\bSSN\b|ADDRESS|\bADDR\b|\bZIP\b", re.I)   # not "FICA-SOC SECURITY"
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
PERIOD = re.compile(r"\b\d{1,2}\s*-\s*\d{1,2}\s+(" + "|".join(MONTHS) + r")\s+(\d{2})\b", re.I)
AMOUNT = r"-?\d{1,3}(?:,\d{3})*\.\d{2}"
PAIR = re.compile(r"([A-Z][A-Z0-9 /&().'-]*?)[ \t]+(" + AMOUNT + r")(?![\d,])")   # on one line

# Lines that are column names with their values on the next line, left to right.
SUMMARY = ("AMT FWD", "TOT ENT", "TOT DED", "TOT ALMT", "NET AMT", "CR FWD", "EOM PAY")
TSP_COLS = ("ROTH BASE PAY RATE", "ROTH BASE PAY CURRENT", "BASE PAY RATE", "BASE PAY CURRENT")   # longest first

TAXES = {"FEDERAL TAXES": "federal", "FICA-SOC SECURITY": "social_security", "FICA-MEDICARE": "medicare",
         "STATE TAXES": "state"}

_reads = defaultdict(deque)


def too_many(user_id, now=None):
    """True once someone has read READS_PER_WINDOW files in the last WINDOW seconds."""
    now = time.monotonic() if now is None else now
    q = _reads[user_id]
    while q and now - q[0] > WINDOW:
        q.popleft()
    if len(q) >= READS_PER_WINDOW:
        return True
    q.append(now)
    return False


def pdf_text(data):
    """The PDF's text, page by page. Raises LesError for anything that isn't a small, plain PDF."""
    if not isinstance(data, (bytes, bytearray)) or not data.startswith(b"%PDF-"):
        raise LesError("Pick the PDF of your LES from myPay.")
    if len(data) > MAX_PDF:
        raise LesError("That file is too big for an LES. Download it from myPay again as a PDF.")
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(bytes(data)))
        if reader.is_encrypted:
            raise LesError("That PDF has a password. Download it from myPay again without one.")
        if len(reader.pages) > MAX_PAGES:
            raise LesError(UNREADABLE)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except LesError:
        raise
    except Exception:   # noqa: BLE001  any parser failure; its message may quote the file, so it's dropped
        raise LesError(UNREADABLE) from None


def strip_identity(text):
    """Lines with name, SSN and address taken out, and any SSN-shaped number blanked. The line of
    values under the NAME / SOC. SEC. NO. heading keeps only its pay period ("1-31 DEC 26")."""
    out, skip = [], 0
    for line in SSN.sub(" ", text).splitlines():
        if skip:
            skip -= 1
            m = PERIOD.search(line)
            if m:
                out.append(m.group(0))
            continue
        if IDENTITY.search(line):
            skip = 2 if re.search(r"ADDRESS|\bADDR\b", line, re.I) else 1   # an address runs to the next lines
            continue
        out.append(line)
    return out


def _cents(s):
    return round(float(s.replace(",", "")) * 100)


def _columns(lines, names):
    """Values under heading lines made of these column names: {name: text}."""
    found = {}
    pattern = re.compile("|".join(re.escape(n) for n in names))
    for i, line in enumerate(lines[:-1]):
        cols = pattern.findall(line.upper())
        if len(cols) < 2:
            continue
        vals = re.findall(AMOUNT + r"|-?\d+(?:\.\d+)?", lines[i + 1])
        for name, val in zip(cols, vals):
            found.setdefault(name, val)
    return found


def parse(lines):
    """Pay numbers from LES text that has already been through strip_identity."""
    text = "\n".join(lines)
    pairs = {}
    for label, amount in PAIR.findall(text.upper()):
        pairs.setdefault(" ".join(label.split()), _cents(amount))
    summary = {k: _cents(v) for k, v in _columns(lines, SUMMARY).items() if "." in v}
    tsp = _columns(lines, TSP_COLS)

    def pct(name):
        try:
            return max(0, min(10000, round(float(tsp[name]) * 100)))
        except (KeyError, ValueError):
            return None

    bah = sum(v for k, v in pairs.items() if k == "BAH" or k.startswith("BAH "))
    out = {
        "period": None,
        "base_pay": pairs.get("BASE PAY"),
        "bah": bah or None,
        "bas": pairs.get("BAS"),
        "taxes": {name: pairs[label] for label, name in TAXES.items() if label in pairs},
        "tsp_pct": pct("BASE PAY RATE"),
        "roth_pct": pct("ROTH BASE PAY RATE"),
        "tsp_amount": (pairs.get("TSP") or 0) + (pairs.get("ROTH TSP") or 0) or None,
        "total_entitlements": summary.get("TOT ENT"),
        "total_deductions": summary.get("TOT DED"),
        "allotments": summary.get("TOT ALMT"),
        "net": summary.get("NET AMT"),
        "mid_month": pairs.get("MID-MONTH-PAY"),
        "eom": summary.get("EOM PAY"),
    }
    known = sum(out[k] or 0 for k in ("base_pay", "bah", "bas"))
    out["other_entitlements"] = out["total_entitlements"] - known if out["total_entitlements"] else None
    m = PERIOD.search(text)
    if m:
        out["period"] = f"20{m.group(2)}-{MONTHS.index(m.group(1).upper()) + 1:02d}"
    # NET AMT is the end-of-month check: mid-month pay already came out as a deduction.
    eom = out["eom"] if out["eom"] is not None else out["net"]
    out["take_home"] = (out["mid_month"] or 0) + eom if eom is not None else None
    out["missing"] = [k for k in ("period", "base_pay", "take_home", "tsp_pct") if out[k] is None]
    return out


def read(data):
    """Pay and TSP numbers from an LES PDF, read in memory. Raises LesError."""
    found = parse(strip_identity(pdf_text(data)))
    if found["base_pay"] is None and found["take_home"] is None:
        raise LesError(UNREADABLE)
    return found
