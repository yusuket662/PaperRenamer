import tkinter as tk
from tkinter import filedialog, scrolledtext, messagebox, ttk
import threading
import os
from pathlib import Path
import core
import bibtex

class PaperRenamerGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Paper Renamer")
        self.root.geometry("700x600")
        
        # --- レイアウト ---
        
        # 1. フォルダ選択
        frame_top = tk.Frame(root, pady=15, padx=15)
        frame_top.pack(fill='x')
        
        tk.Label(frame_top, text="Target Folder:", font=("Arial", 12, "bold")).pack(side='left')
        self.path_var = tk.StringVar()
        self.entry_path = tk.Entry(frame_top, textvariable=self.path_var, font=("Arial", 10))
        self.entry_path.pack(side='left', fill='x', expand=True, padx=10)
        
        btn_browse = tk.Button(frame_top, text="Browse...", command=self.browse_folder)
        btn_browse.pack(side='left')

        # 2. オプション (BibTeX)
        frame_opt = tk.Frame(root, pady=5)
        frame_opt.pack()
        self.check_bib_var = tk.BooleanVar(value=True)
        chk_bib = tk.Checkbutton(frame_opt, text="Generate 'references.bib'", variable=self.check_bib_var, font=("Arial", 10))
        chk_bib.pack()

        # 3. 実行ボタン
        frame_action = tk.Frame(root, pady=10)
        frame_action.pack()
        
        self.btn_run = tk.Button(frame_action, text="Start Processing", command=self.start_processing, 
                                 bg="#4CAF50", fg="black", font=("Arial", 14, "bold"), width=20, height=2)
        self.btn_run.pack()

        # 4. プログレスバー
        self.progress = ttk.Progressbar(root, orient='horizontal', length=650, mode='determinate')
        self.progress.pack(pady=10)

        # 5. ログ表示エリア
        self.log_area = scrolledtext.ScrolledText(root, state='disabled', height=15, font=("Consolas", 10))
        self.log_area.pack(fill='both', expand=True, padx=15, pady=(0, 15))
        
        self.log_area.tag_config('success', foreground='green')
        self.log_area.tag_config('error', foreground='red')
        self.log_area.tag_config('info', foreground='blue')
        self.log_area.tag_config('warn', foreground='#D4AC0D') 

    def log(self, message, tag=None):
        self.log_area.configure(state='normal')
        self.log_area.insert(tk.END, message + "\n", tag)
        self.log_area.see(tk.END)
        self.log_area.configure(state='disabled')

    def browse_folder(self):
        folder = filedialog.askdirectory()
        if folder: self.path_var.set(folder)

    def start_processing(self):
        target_dir = self.path_var.get()
        if not target_dir or not os.path.exists(target_dir):
            messagebox.showwarning("Error", "Please select a valid folder.")
            return
        
        self.btn_run.config(state='disabled', text="Processing...")
        thread = threading.Thread(target=self.process_files, args=(target_dir,))
        thread.start()

    def process_files(self, target_dir):
        path_obj = Path(target_dir)
        pdf_files = list(path_obj.glob("*.pdf"))
        bib_entries = []
        
        if not pdf_files:
            self.log("No PDF files found.", 'error')
            self.reset_ui()
            return

        self.log(f"--- Found {len(pdf_files)} PDFs ---", 'info')
        self.progress['maximum'] = len(pdf_files)
        self.progress['value'] = 0

        for i, pdf_file in enumerate(pdf_files):
            self.log(f"Checking: {pdf_file.name}")
            
            try:
                ids, pdf_text = core.extract_identifiers_and_text(pdf_file)
                metadata = None
                succeeded_id_type = None
                succeeded_id_val = None
                
                # 1. ID検証
                for id_type, id_val in ids:
                    temp = None
                    if id_type == 'arxiv': temp = core.get_metadata_arxiv(id_val)
                    elif id_type == 'doi': temp = core.get_metadata_crossref(id_val)
                    
                    if temp and core.is_title_in_text(temp['title'], pdf_text):
                        metadata = temp
                        succeeded_id_type = id_type
                        succeeded_id_val = id_val
                        self.log(f"  [OK] Verified by ID ({id_type})", 'success')
                        break

                # 2. テキスト検索
                if not metadata and pdf_text:
                    self.log("  -> Trying text search...", 'warn')
                    found_doi = core.smart_search_doi(pdf_text)
                    if found_doi:
                        metadata = core.get_metadata_crossref(found_doi)
                        succeeded_id_type = 'doi'
                        succeeded_id_val = found_doi
                        self.log("  [OK] Found via text search", 'success')

                # 3. リネーム & BibTeX取得
                if metadata:
                    # リネーム
                    new_name_base = f"{metadata['year']} {metadata['author']} {metadata['journal']} {metadata['title']}"
                    new_name = core.sanitize_filename(new_name_base)[:200] + ".pdf"
                    try:
                        if pdf_file.name != new_name:
                            pdf_file.rename(path_obj / new_name)
                            self.log(f"  -> Renamed: {new_name}", 'success')
                        else:
                            self.log("  -> Name already correct.", 'info')
                    except Exception as e:
                        self.log(f"  [Error] Rename failed: {e}", 'error')
                    
                    # BibTeX取得 (チェックボックスがONなら)
                    if self.check_bib_var.get() and succeeded_id_val:
                        # core.get_bibtex ではなく bibtex.get_bibtex を呼ぶ
                        bib = bibtex.get_bibtex(succeeded_id_type, succeeded_id_val)
                        if bib:
                            bib_entries.append(bib)
                            self.log("  -> BibTeX fetched.", 'info')
                else:
                    self.log("  [Fail] Could not identify paper.", 'error')

            except Exception as e:
                self.log(f"  [Error] Processing failed: {e}", 'error')

            self.progress['value'] = i + 1
            self.root.update_idletasks()

        # BibTeX書き出し
        if bib_entries:
            bib_path = path_obj / "references.bib"
            try:
                with open(bib_path, "w", encoding="utf-8") as f:
                    f.write("\n\n".join(bib_entries))
                self.log(f"\n[Success] Saved {len(bib_entries)} entries to references.bib", 'success')
            except Exception as e:
                self.log(f"\n[Error] Failed to save BibTeX: {e}", 'error')
            
        self.log("\n--- All Done! ---", 'success')
        self.reset_ui()

    def reset_ui(self):
        self.btn_run.config(state='normal', text="Start Processing")

if __name__ == "__main__":
    root = tk.Tk()
    app = PaperRenamerGUI(root)
    root.mainloop()