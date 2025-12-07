import os
import re
import sys
import urllib.parse
from pathlib import Path

# ==========================================
# 設定
# ==========================================
if getattr(sys, 'frozen', False):
    base_path = os.path.dirname(sys.executable)
else:
    base_path = os.path.dirname(os.path.abspath(__file__))

USER_EMAIL = ""
try:
    config_path = os.path.join(base_path, 'config.json')
    if os.path.exists(config_path):
        import json
        with open(config_path, 'r') as f:
            USER_EMAIL = json.load(f).get('email', "")
except:
    pass

IGNORE_DOI_KEYWORDS = ['zenodo', 'figshare', 'dryad', 'github']
INVALID_CHARS = r'[\\/:*?"<>|]'

# ==========================================
# テキスト処理・判定関数 (軽量なのでトップレベルで定義)
# ==========================================

def sanitize_filename(name):
    return re.sub(INVALID_CHARS, '_', name)

def normalize_text(text):
    return re.sub(r'\W+', '', text).lower()

def is_title_in_text(title, text):
    """APIで取得したタイトルがPDF本文に含まれているか検証"""
    if not title or not text: return False
    norm_title = normalize_text(title)
    norm_text = normalize_text(text)
    
    # 完全一致
    if norm_title in norm_text: return True
    # 前方一致（長いタイトル対策）
    check_len = min(len(norm_title), 50)
    if norm_title[:check_len] in norm_text: return True
    return False

def remove_reference_noise(text):
    """参考文献リスト（行頭が数字）を削除"""
    lines = text.split('\n')
    clean_lines = []
    # "1. ", "[1] " などのパターン
    ref_pattern = re.compile(r'^(\[?\d+\]?|\d+\.)\s+')
    
    for line in lines:
        line = line.strip()
        if not line: continue
        if ref_pattern.match(line): continue
        if len(line) < 5: continue
        clean_lines.append(line)
    return " ".join(clean_lines)

# ==========================================
# 重い処理 (ライブラリを遅延読み込み)
# ==========================================

def extract_identifiers_and_text(pdf_path):
    """PDFからID候補と本文テキストを抽出"""
    from pypdf import PdfReader
    
    candidates = [] 
    full_text_head = "" 
    
    try:
        reader = PdfReader(pdf_path)
        
        # メタデータ
        if reader.metadata and '/doi' in reader.metadata:
            candidates.append((999, 'doi', reader.metadata['/doi']))
        
        doi_pattern = r'10\.\d{4,9}/[-._;()/:a-zA-Z0-9]+'
        arxiv_pattern = r'arXiv[:\s]*([\d\.]+|[a-zA-Z\-\.]+\/\d{7})(?:v\d+)?'
        
        # 最初の3ページをスキャン
        for i, page in enumerate(reader.pages):
            text = page.extract_text()
            if not text: continue
            
            if i < 3: full_text_head += text + "\n"
            page_score = 100 if i == 0 else 0
            
            for match in re.findall(doi_pattern, text):
                d = match.strip(' .,()[]').rstrip('./')
                if not any(k in d.lower() for k in IGNORE_DOI_KEYWORDS):
                    candidates.append((page_score + 10, 'doi', d))
            
            for match in re.findall(arxiv_pattern, text, re.IGNORECASE):
                if len(match) > 5:
                    candidates.append((page_score + 1, 'arxiv', match))
                
            if i >= 2: break

        unique = {}
        for s, t, v in candidates:
            if v not in unique or unique[v][0] < s: unique[v] = (s, t)
        
        sorted_candidates = sorted([(s, t, v) for v, (s, t) in unique.items()], key=lambda x: x[0], reverse=True)
        return [(t, v) for s, t, v in sorted_candidates], full_text_head

    except Exception as e:
        print(f"  [ERROR] Reading PDF: {e}")
        return [], ""

def search_crossref(query_text):
    """Crossref検索を実行"""
    if not query_text or len(query_text) < 10: return None
    import requests
    
    clean_query = urllib.parse.quote(query_text[:300])
    url = f"https://api.crossref.org/works?query.bibliographic={clean_query}&rows=1"
    headers = {"User-Agent": f"doi2name/2.6 ({USER_EMAIL})"}
    
    try:
        resp = requests.get(url, headers=headers, timeout=5)
        if resp.status_code == 200:
            items = resp.json()['message']['items']
            if items: return items[0]
    except: pass
    return None

def smart_search_doi(text):
    """ノイズ除去＆マルチアングル検索"""
    if not text: return None
    
    # 参考文献ノイズを除去
    clean_text = remove_reference_noise(text)
    
    # 1. クリーンなテキストの先頭で検索
    result = search_crossref(clean_text)
    if result and is_title_in_text(result.get('title', [''])[0], text):
        return result['DOI']

    # 2. ヘッダーが長い場合を想定し、少し後ろから検索
    mid_text = clean_text[200:]
    result = search_crossref(mid_text)
    if result and is_title_in_text(result.get('title', [''])[0], text):
        return result['DOI']

    return None

def get_metadata_crossref(doi):
    import requests
    
    url = f"https://api.crossref.org/works/{doi}"
    headers = {"User-Agent": f"doi2name/2.1 ({USER_EMAIL})"}
    try:
        resp = requests.get(url, headers=headers, timeout=5)
        if resp.status_code != 200: return None
        data = resp.json()['message']
        
        year = "NoDate"
        if 'published-print' in data: year = data['published-print']['date-parts'][0][0]
        elif 'published-online' in data: year = data['published-online']['date-parts'][0][0]
            
        author = "Unknown"
        if 'author' in data and len(data['author']) > 0:
            author = data['author'][0].get('family', 'Unknown')
            
        journal = "NoJournal"
        if 'short-container-title' in data and data['short-container-title']:
            journal = data['short-container-title'][0]
        elif 'container-title' in data and data['container-title']:
            journal = data['container-title'][0]
        journal = journal.replace('.', '')
        
        title = data.get('title', ['NoTitle'])[0]
        return {"year": str(year), "author": author, "journal": journal, "title": title}
    except: return None

def get_metadata_arxiv(arxiv_id):
    import requests
    import xml.etree.ElementTree as ET
    
    url = f"http://export.arxiv.org/api/query?id_list={arxiv_id}"
    try:
        resp = requests.get(url, timeout=5)
        if resp.status_code != 200: return None
        root = ET.fromstring(resp.content)
        entry = root.find('{http://www.w3.org/2005/Atom}entry')
        if entry is None: return None
        published = entry.find('{http://www.w3.org/2005/Atom}published').text
        author = entry.find('{http://www.w3.org/2005/Atom}author/{http://www.w3.org/2005/Atom}name').text.split()[-1]
        title = entry.find('{http://www.w3.org/2005/Atom}title').text.replace('\n', ' ').strip()
        return {"year": published[:4], "author": author, "journal": "arXiv", "title": title}
    except: return None