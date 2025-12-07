import argparse
import os
from pathlib import Path
import core
import bibtex

def main():
    # 引数設定（デフォルトはカレントディレクトリ）
    parser = argparse.ArgumentParser(description="Paper Renamer CLI")
    parser.add_argument("path", nargs="?", default=".", help="Target directory (default: current dir)")
    parser.add_argument("--no-bib", action="store_true", help="Skip BibTeX generation")
    args = parser.parse_args()

    target_path = Path(args.path).resolve()
    
    if not target_path.exists():
        print(f"[Error] Directory not found: {target_path}")
        return

    print(f"--- Paper Renamer CLI ---")
    print(f"Target: {target_path}")

    pdf_files = list(target_path.glob("*.pdf"))
    if not pdf_files:
        print("No PDF files found.")
        return

    bib_entries = []
    
    for i, pdf_file in enumerate(pdf_files):
        print(f"\n[{i+1}/{len(pdf_files)}] Checking: {pdf_file.name}")
        
        try:
            # 1. ID抽出 & テキスト取得
            ids, pdf_text = core.extract_identifiers_and_text(pdf_file)
            metadata = None
            succeeded_id_type = None
            succeeded_id_val = None
            
            # 2. ID検証
            for id_type, id_val in ids:
                temp = None
                if id_type == 'arxiv': temp = core.get_metadata_arxiv(id_val)
                elif id_type == 'doi': temp = core.get_metadata_crossref(id_val)
                
                if temp and core.is_title_in_text(temp['title'], pdf_text):
                    metadata = temp
                    succeeded_id_type = id_type
                    succeeded_id_val = id_val
                    print(f"  ✓ Verified by {id_type}: {id_val}")
                    break

            # 3. テキスト検索 (Fallback)
            if not metadata and pdf_text:
                print("  ! ID lookup failed. Trying text search...")
                found_doi = core.smart_search_doi(pdf_text)
                if found_doi:
                    metadata = core.get_metadata_crossref(found_doi)
                    succeeded_id_type = 'doi'
                    succeeded_id_val = found_doi
                    print(f"  ✓ Found via text search: {found_doi}")

            # 4. リネーム & BibTeX
            if metadata:
                new_name_base = f"{metadata['year']} {metadata['author']} {metadata['journal']} {metadata['title']}"
                new_name = core.sanitize_filename(new_name_base)[:200] + ".pdf"
                
                new_file_path = target_path / new_name
                
                try:
                    if pdf_file.name != new_name:
                        pdf_file.rename(new_file_path)
                        print(f"  -> Renamed: {new_name}")
                    else:
                        print("  -> (Already named correctly)")
                    
                    # BibTeX取得
                    if not args.no_bib and succeeded_id_val:
                        bib = bibtex.get_bibtex(succeeded_id_type, succeeded_id_val)
                        if bib:
                            bib_entries.append(bib)
                except OSError as e:
                    print(f"  [Error] Rename failed: {e}")
            else:
                print("  [Fail] Could not identify paper.")

        except Exception as e:
            print(f"  [Error] {e}")

    # BibTeX書き出し
    if bib_entries:
        bib_file = target_path / "references.bib"
        try:
            with open(bib_file, "w", encoding="utf-8") as f:
                f.write("\n\n".join(bib_entries))
            print(f"\n✓ Generated 'references.bib' with {len(bib_entries)} entries.")
        except Exception as e:
            print(f"\n[Error] Could not save BibTeX: {e}")
            
    print("\nDone.")

if __name__ == "__main__":
    main()