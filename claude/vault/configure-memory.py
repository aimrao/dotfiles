#!/usr/bin/python3
"""Configure Claude-Mem only after authenticated local inference succeeds."""
import json, os, secrets, sys, tempfile, time, urllib.request
from pathlib import Path

home = Path.home()
state = home / '.local/state/claude-mem-vault'
settings = home / '.claude-mem/settings.json'
keyfile = state / 'inference.key'
alias = 'Qwen3.5-2B-Q5_K_M'
endpoint = 'http://127.0.0.1:8082/v1'


def main():
    os.umask(0o077)
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    if sys.argv[1:] == ['--init']:
        if not keyfile.exists():
            with keyfile.open('x') as f:
                f.write(secrets.token_hex(32) + '\n')
        keyfile.chmod(0o600)
        return
    token = keyfile.read_text().strip()
    if not token:
        raise SystemExit('Empty local inference key')
    req = urllib.request.Request(endpoint + '/models', headers={'Authorization':'Bearer ' + token})
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for i in range(45):
        try:
            with client.open(req, timeout=3) as response:
                models = json.load(response)['data']
                if any(m['id'] == alias for m in models):
                    break
        except OSError:
            pass
        time.sleep(1)
    else:
        raise SystemExit('Local inference unavailable, existing provider unchanged')
    original = settings.read_bytes()
    cfg = json.loads(original)
    changes = dict(PROVIDER='openai-compatible', PROVIDER_BY_SOURCE='',
                   OPENAI_COMPAT_BASE_URL=endpoint, OPENAI_COMPAT_MODEL=alias,
                   OPENAI_COMPAT_API_KEY=token, OPENAI_COMPAT_API_KEYS='',
                   OPENAI_COMPAT_SESSION_ENDPOINTS='', OPENAI_COMPAT_MODEL_FROM_SESSION='false',
                   OPENAI_COMPAT_MODEL_FROM_HOST='false', OPENAI_COMPAT_PRIMARY_PROFILE='',
                   OPENAI_COMPAT_PRESET='', OPENAI_COMPAT_FALLBACK_BASE_URL='',
                   OPENAI_COMPAT_FALLBACK_PROFILE='', OPENAI_COMPAT_FALLBACK_MODELS='',
                   OPENAI_COMPAT_FALLBACK_MODEL='', OPENAI_COMPAT_FALLBACK_PRESET='',
                   QUOTA_FALLBACK_PROVIDER='', OBSERVER_CONTEXT_WINDOW='8192',
                   OPENAI_COMPAT_EXTRA_BODY=json.dumps({'chat_template_kwargs': {'enable_thinking': False},'temperature':0}),
                   OBSERVER_MAX_OUTPUT_TOKENS='1024',
                   OBSERVER_MAX_CONVERSATION_CHARS='32000',
                   LLM_TIMEOUT_MS='300000',
                   LLM_STREAM_IDLE_TIMEOUT_MS='300000',
                   OPENAI_COMPAT_OBSERVATION_BATCH_SIZE='6',
                   SKIP_TOOLS='ListMcpResourcesTool,SlashCommand,Skill,TodoWrite,AskUserQuestion,update_focus,update_steps',
                   SKIP_BASH_PATTERNS=r'^(ls|pwd|echo|cat|head|tail|git status|git diff|git log)(\s|$)',
                   SKIP_BASH_PATTERNS_MATCH_EVERY_SEGMENT='true',
                   SKIP_SUBAGENT_OBSERVATIONS='true',
                   MEDIA_CAPTURE_ENABLED='false',
                   WORK_VIEW_AUTO_REFRESH='false',
                   MAX_CONCURRENT_AGENTS='1')
    updated = {**cfg, **{'CLAUDE_MEM_'+k:v for k,v in changes.items()}}
    if cfg == updated:
        return
    with tempfile.NamedTemporaryFile(dir=state, prefix='settings-before-',delete=False) as b:
        b.write(original)
    with tempfile.NamedTemporaryFile(dir=settings.parent,mode='w',delete=False) as f:
        json.dump(updated,f,indent=2)
        f.write('\n')
    if settings.read_bytes() != original:
        Path(f.name).unlink()
        raise SystemExit('Settings changed during configuration, rerun')
    os.replace(f.name,settings)
    print('Updated local provider. Private backup:', b.name)


if __name__ == '__main__':
    main()
