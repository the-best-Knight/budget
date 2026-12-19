"""A made-up LES for tests and the demo. Every name and number here is invented, laid out the way
myPay prints one: entitlements, deductions and allotments side by side, then the summary and TSP
rows as headings with their values on the next line.

    python tests/les_fake.py     # rewrites app/samples/les-sample.pdf
"""
from pathlib import Path

SAMPLE_LINES = [
    "DEFENSE FINANCE AND ACCOUNTING SERVICE MILITARY LEAVE AND EARNINGS STATEMENT",
    "ID NAME (LAST, FIRST, MI) SOC. SEC. NO. GRADE PAY DATE YRS SVC ETS BRANCH ADSN/DSSN PERIOD COVERED",
    "SAMPLE PAT Q 000-00-0000 E5 200101 06 271231 ARMY 5570 1-31 DEC 26",
    "ENTITLEMENTS DEDUCTIONS ALLOTMENTS SUMMARY",
    "BASE PAY 3,850.20 FEDERAL TAXES 285.40 SAVINGS 200.00",
    "BAS 465.77 FICA-SOC SECURITY 238.71",
    "BAH 1,812.00 FICA-MEDICARE 55.83",
    "SPECIAL DUTY PAY 150.00 STATE TAXES 0.00",
    "SGLI 31.00",
    "AFRH 0.50",
    "TSP 192.51",
    "ROTH TSP 115.51",
    "MID-MONTH-PAY 2,500.00",
    "AMT FWD TOT ENT TOT DED TOT ALMT NET AMT CR FWD EOM PAY",
    "0.00 6,277.97 3,419.46 200.00 2,658.51 0.00 2,658.51",
    "TSP BASE PAY RATE BASE PAY CURRENT ROTH BASE PAY RATE ROTH BASE PAY CURRENT",
    "5 192.51 3 115.51",
    "REMARKS: THIS IS A SAMPLE WITH MADE-UP NUMBERS.",
]


def make_pdf(lines):
    """A one-page PDF with these lines in Courier. Small and plain on purpose."""
    def esc(s):
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content = "BT /F1 8 Tf 36 750 Td 12 TL " + " ".join(f"({esc(x)}) Tj T*" for x in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{n:010d} 00000 n \n" for n in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


if __name__ == "__main__":
    path = Path(__file__).parent.parent / "app" / "samples" / "les-sample.pdf"
    path.write_bytes(make_pdf(SAMPLE_LINES))
    print(path)
