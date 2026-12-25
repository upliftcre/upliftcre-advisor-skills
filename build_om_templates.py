"""Make the five brand OM templates in om-templates/ from the one base in the skill.

Run: python build_om_templates.py   (needs python-pptx and Pillow)
Change the base (cre-offering-memorandum/assets/om-template.pptx) or a brand (assets/brands.json),
then run this. Do not change the five files by hand. The same input always gives the same bytes.
"""
import io
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "cre-offering-memorandum" / "scripts"))
from pptx import Presentation  # noqa: E402
import om_brand  # noqa: E402


def fixed_time(blob):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(blob)) as a, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as b:
        for i in a.infolist():
            b.writestr(zipfile.ZipInfo(i.filename, (2026, 1, 1, 0, 0, 0)), a.read(i), zipfile.ZIP_DEFLATED)
    return out.getvalue()


if __name__ == "__main__":
    for key, name in om_brand.FILES.items():
        prs, buf = Presentation(str(om_brand.BASE)), io.BytesIO()
        om_brand.apply_brand(prs, om_brand.load(key))
        prs.save(buf)
        (ROOT / "om-templates" / name).write_bytes(fixed_time(buf.getvalue()))
        print(name, f"{len(buf.getvalue()) // 1024} KB")
