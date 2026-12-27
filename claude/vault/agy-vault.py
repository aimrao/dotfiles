"""Register the read-only vault adapter alongside Antigravity's native Claude-Mem plugin."""
from pathlib import Path
import json, os, tempfile
p=Path.home()/'.gemini/config/hooks.json'
if not (p.parent/'plugins/claude-mem/hooks.json').exists():
    raise SystemExit('No installed Antigravity Claude-Mem plugin. Skipping vault adapter.')
os.umask(0o077)
original=p.read_bytes() if p.exists() else b''
data=json.loads(original or b'{}')
entry={'SessionStart':[{'type':'command','command':'python3 "$HOME/.local/share/claude-mem-vault/vault-context.py" antigravity','timeout':5}]}
if data.get('obsidian-project-recall') == entry:
    raise SystemExit()
if 'obsidian-project-recall' in data:
    raise SystemExit('Existing custom obsidian-project-recall preserved')
data['obsidian-project-recall']=entry
with tempfile.NamedTemporaryFile(mode='w',dir=p.parent,delete=False) as f:
    json.dump(data,f,indent=2)
    f.write('\n')
if (p.read_bytes() if p.exists() else b'') != original:
    raise SystemExit('Concurrent change to hooks.json, rerun')
os.replace(f.name,p)
