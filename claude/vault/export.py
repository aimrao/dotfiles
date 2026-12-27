#!/usr/bin/python3
"""Local summary exporter. Never read prompt, request, tool output or transcript columns."""
from pathlib import Path
import collections, datetime, fcntl, hashlib, os, re, sqlite3, tempfile, unicodedata
home=Path.home()
db=home/'.claude-mem/claude-mem.db'
note=home/'obsidian/30-Resources/Shared Chat Memory.md'
state=home/'.local/state/claude-mem-vault'
risk=re.compile(r'(?i)(?:\b(?:user|assistant|system|human|developer|agent)\s*:|<\s*/?(?:private|transcript|user|assistant)|<!--|!\[|\x00|\b(?:password|passwd|passphrase|secret|bearer|credentials?|api[ _-]?key|access[ _-]?token|auth[ _-]?token|private key|cookie|authorization|session[ _-]?id)\b|(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA)[\w-]{6,}|[a-z0-9_+/=-]{36,}|[\w.+-]+@[\w.-]+\.[a-z]+|https?://\S*[?@]|\b(?:\d{1,3}\.){3}\d{1,3}\b|(?:\+?\d[ .()-]?){10,}|\x60\x60\x60)')
def is_local_qwen():
 url=os.getenv('ANTHROPIC_BASE_URL','').rstrip('/')
 return url=='http://127.0.0.1:8081' or (
  url==os.getenv('QWEN_LOCAL_RELAY') and
  bool(re.fullmatch(r'http://127[.]0[.]0[.]1:[0-9]{1,5}',url))
 )
def clean(t):
 # Some local models wrap a single summary field in a literal fact element.
 fact=re.fullmatch(r'\s*<fact>([^<>]+)</fact>\s*',t or '')
 if fact:t=fact[1]
 if not t or re.search(r'(?i)(/home/[^/ ]+|[a-z]:[\\/]users[\\/]|<[^>]+>|\]\(|!\[\[|\b(?:prompt|transcript|dialogue)\s*:)',t) or len(t)>900 or risk.search(t): return ''
 t=' '.join(t.split())
 if len(t)<12 or t.casefold() in {'nothing completed','nothing learned','not applicable'}:return ''
 return t
def key(t):
 t=' '.join(unicodedata.normalize('NFKC',t).casefold().split()).strip(' .')
 return hashlib.sha256(t.encode()).hexdigest()
def atomic(path,data,mode=0o600):
 fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.cm-')
 try:
  with os.fdopen(fd,'wb') as f:
   os.fchmod(fd,mode); f.write(data); f.flush(); os.fsync(fd)
  os.replace(tmp,path)
 finally:Path(tmp).unlink(missing_ok=True)
def records(c,ignore,after):
 # Prefer completed summaries. Only use generated observations newer than the
 # same session's summary. Never read chat, tools or the user request.
 rows=[]
 for i,p,d,l,m,src in c.execute("""
   select s.id,s.project,s.created_at,s.learned,s.completed,x.platform_source
   from session_summaries s left join sdk_sessions x using(memory_session_id)
   order by s.id"""):
  if p not in ignore:
   rows.append((d,p,source(src)+' S'+str(i),[('Learned',l),('Completed',m)]))
 pending=collections.defaultdict(list)
 for i,p,d,kind,title,src,sid in c.execute("""
   select o.id,o.project,o.created_at,o.type,o.title,x.platform_source,x.id
   from observations o join sdk_sessions x using(memory_session_id)
   where o.id>? and not exists (
     select 1 from session_summaries s where s.memory_session_id=o.memory_session_id
     and s.created_at_epoch>=o.created_at_epoch)

   order by o.id desc""",(after,)):
  if p in ignore or kind not in ('decision','change','bugfix','feature','commitment','discovery','insight','correction'):continue
  # Only short, filtered titles. Limit long-running chats to two updates per tick.
  if not clean(title) or len(title)>200 or '\n' in title or re.search(r'(?i)https?://|[/\\]|\b(?:synthetic|benchmark fixture|localhost|port [0-9]+)\b',title):continue
  pending[(p,src,sid)].append((kind=='discovery',-i,d,title))
 for (p,src,sid),batch in pending.items():
  chosen=sorted(batch)[:2]
  rows.append((batch[0][2],p,source(src)+' O'+str(-batch[0][1]),[('Learned',x[3]) for x in chosen]))
 return sorted(rows,key=lambda r:r[0])

def source(src):
 return {'claude':'Claude','codex':'Codex','antigravity-cli':'Antigravity','antigravity':'Antigravity'}.get(src,'Memory')

def export(db,note,state,ignore=('fedora-recall','fedora-recall-check','vault-bridge-check')):
 state.mkdir(parents=True,exist_ok=True,mode=0o700)
 with (state/'lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  if note.is_symlink() or not note.is_file():raise RuntimeError('Expected existing shared memory note')
  original=note.read_bytes(); text=original.decode()
  if '# Shared chat memory' not in text or '<!-- cm:' not in text:raise RuntimeError('Incomplete vault note')
  seen=set(re.findall(r'<!-- cm:([0-9a-f]{64}) -->',text))
  seen.update(key(t) for t in re.findall(r'^- \*\*(?:Learned|Completed)\*\* (.+?)(?: <!-- cm:.*? -->)?\r?$',text,re.M))
  history=state/'exported'
  done=set(history.read_text().splitlines()) if history.exists() else set()
  seen.update(done)
  c=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=10)
  additions=[]; added=set()
  cursor=state/'last-observation'
  c.execute('BEGIN')
  last=int(cursor.read_text()) if cursor.exists() else 0
  if not cursor.exists():
   # Do not replay years of stale observations into a pre-existing vault.
   last=c.execute("select coalesce(max(id),0) from observations where created_at_epoch < (strftime('%s','now')-43200)*1000").fetchone()[0]
  newest=c.execute('select coalesce(max(id),0) from observations').fetchone()[0]
  for d,p,origin,fields in records(c,ignore,last if last<=newest else 0):
   lines=[]
   for label,t in fields:
    t=clean(t)
    if not t:continue
    k=key(t)
    if k in seen:continue
    seen.add(k);added.add(k)
    lines.append(f'- **{label}** {t} <!-- cm:{k} -->')
   if lines:
    date=datetime.datetime.fromisoformat(d.replace('Z','+00:00')).astimezone().date()
    project=p if p and re.fullmatch(r'[\w .-]{1,48}',p) and not risk.search(p) else 'General'
    additions.append(f'## {date} · {project} · Fedora {origin}\n\n'+'\n'.join(lines))
  c.close()
  if additions:
   updated=re.sub(r'(?m)^updated: \d{4}-\d\d-\d\d(?=\r?$)','updated: '+str(datetime.date.today()),text,count=1)
   if note.read_bytes()!=original:raise RuntimeError('Concurrent vault update, retry next tick')
   atomic(note,(updated.rstrip('\r\n')+'\n\n'+'\n\n'.join(additions)+'\n').encode(),note.stat().st_mode&0o777)
   atomic(history,('\n'.join(sorted(done|added))+'\n').encode())
  if not cursor.exists() or last!=newest:atomic(cursor,str(newest).encode())
  print(f'Appended {len(added)} fields from {len(additions)} entries')
  return len(added)
if __name__=='__main__':export(db,note,state)
