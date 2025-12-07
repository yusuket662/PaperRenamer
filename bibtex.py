import requests
from core import USER_EMAIL, get_metadata_arxiv

def get_bibtex(id_type, id_val):
    """DOIまたはarXiv IDからBibTeXを取得"""
    try:
        if id_type == 'doi':
            url = f"https://doi.org/{id_val}"
            headers = {"Accept": "application/x-bibtex; charset=utf-8"}
            # 通信エラー対策
            resp = requests.get(url, headers=headers, timeout=10)
            if resp.status_code == 200:
                return resp.text.strip()
        
        elif id_type == 'arxiv':
            # arXiv APIから取得した情報で簡易BibTeXを作成
            # core.py の関数を再利用
            meta = get_metadata_arxiv(id_val)
            if meta:
                return f"@misc{{{id_val},\n  author = {{{meta['author']} et al.}},\n  title = {{{meta['title']}}},\n  year = {{{meta['year']}}},\n  eprint = {{{id_val}}},\n  archivePrefix = {{arXiv}}\n}}"
    except Exception as e:
        print(f"Error fetching BibTeX: {e}")
        pass
    return None