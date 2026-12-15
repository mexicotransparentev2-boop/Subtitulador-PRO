"""Local transcript alignment and user-confirmed correction memory."""
import re, json, unicodedata
from difflib import SequenceMatcher
from pathlib import Path


def tokens(text):
    return re.findall(r'\S+', text.strip())


def key(text):
    # Preserve accents in dictionary keys (si and sí are distinct).
    return unicodedata.normalize('NFC', text).casefold().strip('.,;:!?¡¿…"“”«»()[]')


def alignkey(text):
    return ''.join(c for c in unicodedata.normalize('NFD',key(text)) if unicodedata.category(c)!='Mn')


def match_ops(old,new):
    return SequenceMatcher(None,[alignkey(t) for t in old],[alignkey(t) for t in new],autojunk=False).get_opcodes()


def retime(old, new):
    """Keep timestamps for matching words; estimate times for edited spans."""
    if not old: return []
    new=list(new); out=[]
    for tag,i,j,a,b in match_ops([t for _,_,t in old],new):
        if tag=='equal':
            out.extend((old[i+k][0],old[i+k][1],new[a+k]) for k in range(b-a)); continue
        if a==b: continue
        if i<j:
            start,end=old[i][0],old[j-1][1]
        else:
            start=old[i-1][1] if i else old[0][0]
            end=old[i][0] if i<len(old) else old[-1][1]
            # If no acoustic gap, split the nearest retained word's time.
            if end<=start:
                if out:
                    x,y,t=out[-1]; start=x+(y-x)*.55; end=y; out[-1]=(x,start,t)
                else:
                    # Leading insertion: give it a short part of the first word.
                    start=old[0][0]; end=start+(old[0][1]-start)*.35
        if end<start: end=start
        for k,t in enumerate(new[a:b]):
            out.append((start+(end-start)*k/(b-a),start+(end-start)*(k+1)/(b-a),t))
    # Leading insertion may overlap the first matched word; enforce monotonic time.
    return _normalize(out)


def _normalize(out):
    clean=[]
    for a,b,t in out:
        if clean and a<clean[-1][1]: a=clean[-1][1]
        b=max(a,b); clean.append((a,b,t))
    return clean


def script_align(words, text):
    original=[t for _,_,t in words]; target=tokens(text)
    if not words or not target: return words,0.0,0
    ops=match_ops(original,target)
    matched=sum(j-i for tag,i,j,a,b in ops if tag=='equal')
    ratio=2*matched/(len(original)+len(target))
    if ratio<.60: return words,ratio,-1
    # Keep long unmatched ranges for human review; correct short spans bounded by anchors.
    revised=[]; unresolved=0
    for tag,i,j,a,b in ops:
        if tag=='equal': revised.extend(target[a:b])
        elif tag=='replace' and max(j-i,b-a)<=5 and min(j-i,b-a)>=1: revised.extend(target[a:b])
        else:
            revised.extend(original[i:j]); unresolved+=1
    return retime(words,revised),ratio,unresolved


def load_rules(path):
    try:
        data=json.loads(Path(path).read_text(encoding='utf-8'))
        return {a:b for a,b in data.items() if isinstance(a,str) and isinstance(b,str) and a.strip() and b.strip()} if isinstance(data,dict) else {}
    except (OSError,ValueError): return {}


def save_rules(path,rules):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix('.tmp'); temp.write_text(json.dumps(rules,ensure_ascii=False,indent=2),encoding='utf-8'); temp.replace(path)


def rule_key(text): return ' '.join(key(t) for t in tokens(text))


def learn(old,new,rules):
    # Accent edits must be detected, so use the exact accent-sensitive keys.
    a,b=tokens(old),tokens(new); added={}
    ops=SequenceMatcher(None,[key(t) for t in a],[key(t) for t in b],autojunk=False).get_opcodes()
    for tag,i,j,x,y in ops:
        if tag=='replace' and 1<=j-i<=5 and 1<=y-x<=5:
            pairs=list(zip(a[i:j],b[x:y])) if j-i==y-x else [(' '.join(a[i:j]),' '.join(b[x:y]))]
            for incorrect,correct in pairs:
                wrong=rule_key(incorrect); right=correct.strip('.,;:!?¡¿…"“”«»()[]')
                if wrong and right and wrong!=rule_key(right): added[wrong]=right
    rules.update(added); return added


def apply_rules(words,rules):
    indexed={}
    for a,b in rules.items():
        k=tuple(key(t) for t in tokens(a))
        if k: indexed[k]=b
    lengths=sorted({len(k) for k in indexed},reverse=True); out=[]; count=0; i=0
    while i<len(words):
        for n in lengths:
            span=words[i:i+n]
            if len(span)!=n: continue
            if any(span[k][0]-span[k-1][1]>.55 for k in range(1,n)): continue
            k=tuple(key(t) for _,_,t in span)
            if k not in indexed: continue
            replacement=indexed[k]; first,last=span[0][2],span[-1][2]
            prefix=re.match(r'^[¡¿"“«(]+',first); suffix=re.search(r'[.,;:!?…"”»)]+$',last)
            if prefix: replacement=prefix.group()+replacement
            if suffix: replacement+=suffix.group()
            out.extend(retime(span,tokens(replacement))); count+=1; i+=n; break
        else:
            out.append(words[i]); i+=1
    return _normalize(out),count
