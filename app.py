import re
import io
import csv
import streamlit as st

# -----------------------------
# Config
# -----------------------------
st.set_page_config(page_title="Manuscript Part Summary", page_icon="📖", layout="wide")
MIN_DEFAULT, MAX_DEFAULT = 25000, 30000

# -----------------------------
# Chapter parsing utilities
# -----------------------------
CHAPTER_PATTERN = r'''
^\s*(?:
    (?:book|part)\s+\w+\s*[:.\-]\s*.*
  | (?:prologue|epilogue)\b.*
  | (?:chapter|chap|ch)\b .*
)$
'''
NUM_CAPTURE = re.compile(
    r'^\s*(?:chapter|chap|ch)\s+([0-9]+|[ivxlcdm]+|[IVXLCDM]+|[A-Za-z]+)\b',
    re.IGNORECASE | re.MULTILINE
)
WORD_NUMS = {
    "one":1,"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7,"eight":8,"nine":9,"ten":10,
    "eleven":11,"twelve":12,"thirteen":13,"fourteen":14,"fifteen":15,"sixteen":16,"seventeen":17,
    "eighteen":18,"nineteen":19,"twenty":20,"thirty":30,"forty":40,"fifty":50,"sixty":60,
    "seventy":70,"eighty":80,"ninety":90
}

def roman_to_int(s: str):
    vals={'I':1,'V':5,'X':10,'L':50,'C':100,'D':500,'M':1000}
    s=s.upper(); total=0; prev=0
    for ch in reversed(s):
        v = vals.get(ch,0)
        if v < prev: total -= v
        else: total += v; prev = v
    return total or None

def word_to_int(s: str):
    parts = re.split(r'[\s-]+', s.lower()); total=0
    for p in parts:
        if p not in WORD_NUMS: return None
        total += WORD_NUMS[p]
    return total or None

def parse_ch_num(tok: str):
    if tok.isdigit(): return int(tok)
    if re.fullmatch(r'[ivxlcdm]+', tok, re.IGNORECASE): return roman_to_int(tok)
    return word_to_int(tok)

def count_words(s: str) -> int:
    return len(re.findall(r"\b\w+\b", s))

def split_into_chapters(content: str, chapter_regex: str):
    content = content.replace('\r\n','\n').replace('\r','\n')
    pattern = re.compile(chapter_regex, re.IGNORECASE|re.MULTILINE|re.VERBOSE)
    matches = list(pattern.finditer(content))
    chapters=[]
    if not matches:
        chapters.append(("FULL_DOCUMENT", content.strip(), count_words(content)))
        return chapters
    for i,m in enumerate(matches):
        start = m.start()
        end   = matches[i+1].start() if i+1 < len(matches) else len(content)
        chunk = content[start:end].strip()
        first_line = chunk.split("\n",1)[0] if "\n" in chunk else chunk
        chapters.append((first_line.strip(), chunk, count_words(chunk)))
    return chapters

def group_chapters(chapters, min_words, max_words):
    parts=[]; current=[]; wc=0; target=(min_words+max_words)//2
    def push():
        nonlocal current, wc
        if current: parts.append(current); current=[]; wc=0
    for ch in chapters:
        _,_,cwc = ch
        if cwc > max_words:
            push(); parts.append([ch]); continue
        if wc + cwc <= max_words:
            if wc == 0:
                current.append(ch); wc += cwc
            else:
                before = abs(target - wc)
                after  = abs(target - (wc + cwc))
                if after <= before or wc < min_words:
                    current.append(ch); wc += cwc
                else:
                    push(); current.append(ch); wc = cwc
        else:
            if wc < min_words:
                push(); current.append(ch); wc = cwc
            else:
                push(); current.append(ch); wc = cwc
    push()
    return parts

def preprocess(raw: str, start_at_ch1: bool, stop_on_restart: bool, restart_after_n: int):
    txt = raw.replace('\r\n','\n').replace('\r','\n')
    if start_at_ch1:
        m = re.search(r'^\s*(?:chapter|chap|ch)\s+1\b', txt, re.IGNORECASE|re.MULTILINE)
        if m: txt = txt[m.start():]
    if stop_on_restart:
        seen=0; cut=None
        for mm in NUM_CAPTURE.finditer(txt):
            num = parse_ch_num(mm.group(1))
            if num == 1 and seen >= restart_after_n:
                cut = mm.start(); break
            if isinstance(num,int) and num > seen:
                seen = num
        if cut: txt = txt[:cut]
    return txt

# -----------------------------
# UI
# -----------------------------
st.title("📖 Manuscript Part Summary (by Chapters)")
st.caption("Break a manuscript into ~equal parts by **chapter boundaries**, targeting a word range per part.")

with st.sidebar:
    st.header("Settings")
    minw = st.number_input("Min words per part", value=MIN_DEFAULT, step=500)
    maxw = st.number_input("Max words per part", value=MAX_DEFAULT, step=500)
    st.divider()
    start_at_ch1 = st.checkbox("Start at first 'Chapter 1' (skip TOC/front matter)", value=True)
    stop_on_restart = st.checkbox("Stop on 'Chapter 1' restart (exclude previews)", value=True)
    restart_after_n = st.number_input("Treat restart as preview after N chapters seen", value=5, min_value=1, max_value=50, step=1)
    show_titles = st.checkbox("Show chapter titles in each part", value=True)

file = st.file_uploader("Upload your manuscript (.txt, UTF-8)", type=["txt"])

if file and st.button("Analyze"):
    raw = file.read().decode("utf-8", errors="ignore")
    text = preprocess(raw, bool(start_at_ch1), bool(stop_on_restart), int(restart_after_n))
    chapters = split_into_chapters(text, CHAPTER_PATTERN)
    parts = group_chapters(chapters, int(minw), int(maxw))

    # Summary
    total=0
    lines=[]
    for i,group in enumerate(parts,1):
        wc = sum(x[2] for x in group); total += wc
        lines.append(f"Part {i:02d}: {wc:,} words across {len(group)} chapter(s)")
    lines.append(f"\nTotal words: {total:,}")

    st.text_area("Summary", value="\n".join(lines), height=220)

    if show_titles:
        st.subheader("Chapters per part")
        for i,group in enumerate(parts,1):
            st.markdown(f"**Part {i:02d} ({len(group)} chapter{'s' if len(group)!=1 else ''})**")
            for t,_,_ in group:
                st.write(f"- {t}")

    # CSV download
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["part_index","chapters","words"])
    for i,group in enumerate(parts,1):
        writer.writerow([i, len(group), sum(x[2] for x in group)])
    st.download_button("Download summary.csv", data=buf.getvalue().encode("utf-8"),
                       file_name="summary.csv", mime="text/csv")

else:
    st.info("Upload a `.txt` manuscript and click **Analyze** to see the part breakdown.")

