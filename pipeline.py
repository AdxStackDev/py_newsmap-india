import argparse, re, subprocess, sys, time
from pathlib import Path

T2JSON_SCRIPT      = "t2json.py"
LLM_SCRIPT         = "llm.py"
GETLOCATION_SCRIPT = "getlocation.py"
GEMINI_MODEL       = "gemini-3.5-flash-lite"


def run(cmd, label):
    print(f"\n{chr(9472)*60}")
    print(f"▶  {label}")
    print(f"   {' '.join(cmd)}")
    print(f"{chr(9472)*60}")
    result = subprocess.run(cmd, text=True)
    if result.returncode != 0:
        print(f"[!] FAILED: {label} (exit {result.returncode})")
        return False
    return True


def infer_date(folder: Path) -> str:
    """Infer publication date from PDF filename in parent or folder name pattern."""
    parent = folder.parent
    fn = folder.name
    
    # Try to find Jagran-Etawah-YYYY-MM-DD.pdf in parent that matches this folder
    # Folder format is YYMMDD (e.g., 261222 = 2026-12-22)
    if len(fn) == 6 and fn.isdigit():
        yy, mm, dd = fn[:2], fn[2:4], fn[4:]
        # Look for PDF with matching year/month/day in parent
        for pdf in parent.glob("Jagran-*.pdf"):
            m = re.search(r"(\d{4})-(\d{2})-(\d{2})", pdf.stem)
            # Match: PDF should be 20YY-MM-DD
            if m and m.group(1).endswith(yy) and m.group(2) == mm and m.group(3) == dd:
                return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    
    # Fallback: check folder itself for dated PDF
    for pdf in folder.glob("*.pdf"):
        m = re.search(r"(\d{4}-\d{2}-\d{2})", pdf.stem)
        if m:
            return m.group(1)
    
    return ""


def process_page(page_pdf, work_dir, skip_ocr, model, pub_date):
    page_num = int(page_pdf.stem.split("_")[-1])
    tag = f"{page_num:03d}"
    ocr_json      = work_dir / f"ocr_{tag}.json"
    articles_json = work_dir / f"articles_{tag}.json"
    locations_json = work_dir.parent / f"locations_{pub_date}.json" if pub_date else work_dir.parent / "locations_for_map.json"

    print(f"\n{'='*60}")
    print(f"  PAGE {page_num:>3}  -  {page_pdf.name}")
    print(f"{'='*60}")

    if skip_ocr and ocr_json.exists():
        print(f"[~] Skipping OCR - using existing {ocr_json.name}")
    else:
        ok = run([sys.executable, T2JSON_SCRIPT, str(page_pdf), "-o", str(ocr_json)],
                 f"OCR: {page_pdf.name} -> {ocr_json.name}")
        if not ok:
            return False

    llm_cmd = [sys.executable, LLM_SCRIPT, str(ocr_json), str(articles_json), "--model", model]
    if pub_date:
        llm_cmd += ["--pub-date", pub_date]
    ok = run(llm_cmd, f"LLM: {ocr_json.name} -> {articles_json.name}")
    if not ok:
        return False

    ok = run([sys.executable, GETLOCATION_SCRIPT, str(articles_json), str(locations_json)],
             f"GEO: {articles_json.name} -> {locations_json.name}")
    return ok


def main():
    ap = argparse.ArgumentParser(description="End-to-end newspaper pipeline.")
    ap.add_argument("folder")
    ap.add_argument("--pages", help="e.g. 1,3,5")
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--llm-only",  action="store_true")
    ap.add_argument("--geo-only",  action="store_true")
    ap.add_argument("--rebuild",   action="store_true", help="Rebuild locations_for_map.json from all articles after run")
    ap.add_argument("--model", default=GEMINI_MODEL)
    args = ap.parse_args()

    folder = Path(args.folder)
    if not folder.exists():
        print(f"[!] Folder not found: {folder}"); sys.exit(1)

    all_pdfs = sorted(folder.glob("page_*.pdf"))
    if not all_pdfs:
        print(f"[!] No page_NNN.pdf files found in {folder}"); sys.exit(1)

    if args.pages:
        wanted = {int(p) for p in args.pages.split(",")}
        pdfs = [p for p in all_pdfs if int(p.stem.split("_")[-1]) in wanted]
    else:
        pdfs = [p for p in all_pdfs if int(p.stem.split("_")[-1]) >= args.start]

    if not pdfs:
        print("[!] No matching pages found."); sys.exit(1)

    pub_date = infer_date(folder)
    print(f"\n[+] Pipeline starting - {len(pdfs)} page(s)")
    print(f"    Folder : {folder.resolve()}")
    print(f"    Date   : {pub_date or '(unknown)'}")
    print(f"    Model  : {args.model}")

    failed = []
    t0 = time.time()

    for pdf in pdfs:
        page_num = int(pdf.stem.split("_")[-1])
        tag = f"{page_num:03d}"
        articles_json = folder / f"articles_{tag}.json"
        locations_json = folder.parent / f"locations_{pub_date}.json" if pub_date else folder.parent / "locations_for_map.json"

        if args.geo_only:
            if not articles_json.exists():
                print(f"[!] Skipping page {page_num} - {articles_json.name} not found")
                continue
            ok = run([sys.executable, GETLOCATION_SCRIPT, str(articles_json), str(locations_json)],
                     f"GEO: {articles_json.name} -> {locations_json.name}")
        else:
            ok = process_page(pdf, folder, skip_ocr=args.llm_only, model=args.model, pub_date=pub_date)

        if not ok:
            failed.append(pdf.name)
            print(f"[!] Page {page_num} failed - continuing...")

    # Optional: rebuild clean locations from all articles
    if args.rebuild and pub_date:
        print(f"\n[+] Rebuilding locations_{pub_date}.json from all articles...")
        subprocess.run([sys.executable, GETLOCATION_SCRIPT,
                        "--rebuild-folder", str(folder),
                        "--output-dir", str(folder.parent)], text=True)

    elapsed = time.time() - t0
    print(f"\n{'='*60}")
    print(f"  PIPELINE COMPLETE  -  {elapsed:.0f}s")
    print(f"  Processed : {len(pdfs) - len(failed)}/{len(pdfs)} pages")
    if failed:
        print(f"  Failed    : {', '.join(failed)}")
    if pub_date:
        print(f"  Map data  : locations_{pub_date}.json")
    else:
        print(f"  Map data  : locations_for_map.json")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
