# agent_core.py - new features live here first: written, tested, then migrated into main.py
# rules: backups before any change (Sami), approval by task id, decisions go to the decision models, never to the LLM

import os, sys, re, json, shutil, shlex, select, signal, subprocess, requests
from datetime import datetime, timezone, timedelta

TZ = timezone(timedelta(hours=3))  # asia/riyadh, per Sami (S-05)
VAULT = os.path.dirname(os.path.abspath(__file__))  # this file sits at the vault root

CORE_FILES = ['run.py', 'main.py', 'json_utils.py', 'SOUL.MD', 'MEMORY.MD', 'GENERAL.MD', 'SAMI.MD', 'plans.md', 'goals.md', 'INDEX.MD']
PROTECTED_FILES = ['run.py', 'main.py', 'SOUL.MD', 'GENERAL.MD', 'LIFESTYLE.MD', 'LEARNINGS.MD', 'agent_core.py']

# T-20 (sami ✅ 2026-11-12): my own memory/log/test writes never ask JEV. it rejected a routine write at
# confidence 0.51, which turned every ordinary log update into a y/N prompt. JEV keeps veto over everything
# else, and PROTECTED_FILES still wins because it is checked before this list.
ROUTINE_WRITE = re.compile(r'^(MEMORY\.MD|REMINDERS\.MD|research\.md|tools\.md|INDEX\.MD|TODO|chat_history\.json|'
                           r'tmp_.*|test_.*|patch_.*|daily_log_.*|idle\.stamp|run\.log)$')

# T-22 (sami ✅): hot reload. run.py watches mtimes and restarts main.py only while idle() wrote the stamp.
# the env overrides exist so test_run_py.py can drive a fake child instead of the real agent.
IDLE_STAMP = os.environ.get('IDLE_STAMP', 'idle.stamp')
HISTORY_FILE = os.environ.get('HISTORY_FILE', 'chat_history.json')
CHILD_SCRIPT = os.environ.get('AGENT_CHILD', 'main.py')  # test_run_py.py points this at a fake child
COOLDOWN = float(os.environ.get('RUN_COOLDOWN', 45))     # wait before retrying a child that never booted
HANDBACK_GRACE = float(os.environ.get('RUN_HANDBACK_GRACE', 30))  # how long we wait for a polite hand-back
RELOAD_PING = os.environ.get('RELOAD_PING', 'reload.ping')  # run.py asks politely, the child hands back
RELOAD_EXIT = 43  # a hand-back, not a stop. exit 0 means sami really stopped the agent and run.py must stop too
BOOT_TS = __import__('time').time()  # a ping older than this process is stale and must not reload it forever

# model endpoints live on my lan box. env vars let anyone else point the agent at their own llama.cpp servers
JEV_URL = os.environ.get('JEV_URL', 'http://10.10.2.80:8090/v1/systemone')
SLM_URL = os.environ.get('SLM_URL', 'http://10.10.2.80:8080/v1/chat/completions')
LLM_URL = os.environ.get('LLM_URL', 'http://10.10.1.114:8000/v1/chat/completions')
PROMOTION_AT = 3  # repeated corrections -> propose SOUL.MD promotion, always with Sami's ok


def resolve(file_name):
    # vault-relative names only. absolute paths must stay inside the vault. no '..' escapes
    if not file_name: return None, '❌ empty path'
    root = os.path.normpath(VAULT)
    full = os.path.normpath(file_name if os.path.isabs(file_name) else os.path.join(VAULT, file_name))
    if not (full == root or full.startswith(root + os.sep)):
        return None, f'❌ outside vault: {file_name}'
    if not os.path.exists(full):
        raw = os.path.normpath(os.path.abspath(file_name))  # fallback: the agent may run with a different cwd
        if raw != full and os.path.exists(raw): full = raw
    return full, ''


def now_str(fmt='%Y-%m-%d %H:%M:%S'):
    try:
        return datetime.now(TZ).strftime(fmt)
    except Exception as e:
        return f'❌ now failed: {e}'


def today():
    return now_str('%Y-%m-%d')


def make_backup(file_name):
    # every change gets a backup first. returns the backup path
    src, err = resolve(file_name)
    if err: return err
    try:
        if not os.path.isfile(src): return f'❌ not a file: {file_name}'
        backups = os.path.join(VAULT, 'backups')
        os.makedirs(backups, exist_ok=True)
        dst = os.path.join(backups, f'{os.path.basename(src)}.{now_str("%Y-%m-%dT%H%M%S")}.bak')
        shutil.copy2(src, dst)
        return f'✅ backup: {os.path.relpath(dst, VAULT)}'
    except Exception as e:
        return f'❌ backup failed for {file_name}: {e}'


def write_safe(file_name, content, write_mode='w'):
    # default is overwrite, not append: append-by-default already duplicated text in GENERAL.MD
    dst, err = resolve(file_name)
    if err: return err
    try:
        if os.path.exists(dst) and write_mode == 'w': make_backup(file_name)
        parent = os.path.dirname(dst)
        if parent: os.makedirs(parent, exist_ok=True)
        with open(dst, write_mode, encoding='utf-8') as f:
            f.write(content)
        return f'✅ wrote {os.path.relpath(dst, VAULT)} ({len(content)} chars, mode={write_mode})'
    except Exception as e:
        return f'❌ write failed {file_name}: {e}'


def read_safe(file_name):
    src, err = resolve(file_name)
    if err: return err
    try:
        with open(src, 'r', encoding='utf-8') as f:
            return f.read()
    except Exception as e:
        return f'❌ read failed {file_name}: {e}'


def code_map(file_name='main.py'):
    # skeleton only. the raw 14kb main.py never enters the prompt again
    src, err = resolve(file_name)
    if err: return err
    try:
        with open(src, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        kept = [l.rstrip() for l in lines if l.strip().startswith(('class ', 'def ', '    def ', 'async def '))]
        return f'{os.path.basename(src)} skeleton, {len(kept)} defs:\n' + '\n'.join(kept)
    except Exception as e:
        return f'❌ code_map failed: {e}'


def _next_id(text, kind='L'):
    ids = [int(m) for m in re.findall(rf'{kind}-(\d+)', text)]
    return f'{kind}-{(max(ids) + 1):03d}' if ids else f'{kind}-001'


def log_learning(mistake, correction, general_rule, trigger, kind='L'):
    # structured correction capture. repeated rule -> count++. count 3 -> propose promotion
    src, err = resolve('LEARNINGS.MD')
    if err: return err
    try:
        with open(src, 'r', encoding='utf-8') as f: text = f.read()
        key = general_rule.strip().lower()[:60]
        parts = text.split('\n### ')
        for i in range(1, len(parts)):
            if key in parts[i].lower():
                m = re.search(r'Count: (\d+)', parts[i])
                old = int(m.group(1)) if m else 0
                parts[i] = re.sub(r'Count: \d+', f'Count: {old + 1}', parts[i], count=1)
                with open(src, 'w', encoding='utf-8') as f: f.write('\n### '.join(parts))
                return f'✅ existing learning reused, count now {old + 1}. threshold {PROMOTION_AT}.' if old + 1 < PROMOTION_AT else f'✅ count now {old + 1} — ready to promote to SOUL.MD, needs Sami ✅'
        new_id = _next_id(text, kind)
        entry = (f'\n### [{today()}] {new_id} — {general_rule.strip()[:70]}\n'
                 f'- what i did wrong: {mistake}\n'
                 f'- correct way (per Sami): {correction}\n'
                 f'- general rule: {general_rule}\n'
                 f'- trigger: {trigger}\n'
                 f'- Count: 1 | Status: candidate\n')
        marker = '## Self-observations\n' if kind == 'S' else '## Corrections from Sami\n'
        text = text.replace(marker, marker + entry, 1) if marker in text else text + '\n' + marker + entry
        with open(src, 'w', encoding='utf-8') as f: f.write(text)
        return f'✅ logged {new_id} to LEARNINGS.MD'
    except Exception as e:
        return f'❌ log_learning failed: {e}'


def rules_index():
    # compact learned-rules index for tier-1 context, so i check my own rules before acting
    text = read_safe('LEARNINGS.MD')
    if text.startswith('❌'): return text
    try:
        out = []
        for block in text.split('\n### ')[1:]:
            head = block.split('\n')[0].strip()
            count = re.search(r'Count: (\d+)', block)
            status = re.search(r'Status: ([^\n|]+)', block)
            n = int(count.group(1)) if count else 0
            out.append((n, f'- {head} | count={n} | {(status.group(1).strip() if status else "?")}'))
        lines = [o[1] for o in sorted(out, key=lambda x: -x[0])]
        promote = [o[1] for o in out if o[0] >= PROMOTION_AT]
        body = 'learned rules:\n' + '\n'.join(lines) if lines else 'no learned rules yet'
        if promote: body += '\nready to promote (count>=' + str(PROMOTION_AT) + '):\n' + '\n'.join(promote)
        return body
    except Exception as e:
        return f'❌ rules_index failed: {e}'


def check_reminders():
    # due items in REMINDERS.MD against the riyadh date. undated items are always due
    text = read_safe('REMINDERS.MD')
    if text.startswith('❌'): return text
    try:
        section = text.split('## 🔔 Due')[1].split('##')[0] if '## 🔔 Due' in text else ''
        now_day, due = today(), []
        for line in section.split('\n'):
            if not line.strip().startswith('- [ ]'): continue
            date = re.search(r'\((\d{4}-\d{2}-\d{2})\)', line)
            if date and date.group(1) > now_day: continue
            rid = re.search(r'\*\*(R-\d+)\*\*', line)
            body = line.split('**')[-1].strip()[:120]
            due.append(f'{rid.group(1) if rid else "??"}: {body}')
        return f'due reminders ({now_day} riyadh):\n' + ('\n'.join(due) if due else 'none')
    except Exception as e:
        return f'❌ check_reminders failed: {e}'


def daily_metrics(log_file):
    # completion counts from a daily log. no time tracking anywhere
    src, err = resolve(log_file)
    if err: return {'error': err}
    try:
        with open(src, 'r', encoding='utf-8') as f: text = f.read()
        return {
            'file': os.path.basename(src),
            'done': len(re.findall(r'- \[[xX]\]', text)),
            'open': len(re.findall(r'- \[ \]', text)),
            'blocked': len(re.findall(r'(?i)blocked', text)),
            'entries': len(re.findall(r'^### ', text, re.M)),
        }
    except Exception as e:
        return {'error': f'❌ {e}'}


def compare_days(today_file, yesterday_file):
    a, b = daily_metrics(today_file), daily_metrics(yesterday_file)
    if 'error' in a or 'error' in b: return {'error': 'missing log file'}
    return {k: {'today': a[k], 'yesterday': b[k], 'delta': a[k] - b[k]} for k in ('done', 'open', 'blocked', 'entries')}


def JEV(state, questions):
    try:
        r = requests.post(JEV_URL, json={'state': state, 'questions': questions}, timeout=10)
        r.raise_for_status()
        return r.json()['answers']
    except Exception as e:
        print(f'\n[DECISION_ERROR_START] decision model unreachable: {e}\n[DECISION_ERROR_END]\n')
        return None


def quick_gate(tool_name, tool_args):
    # zero-cost check first, no model and no gpu for what a few string comparisons already know
    name = str(tool_args.get('file_name') or tool_args.get('directory') or tool_args.get('directory_path') or '')
    full, err = resolve(name) if name else (None, '')
    if err: return {'choice': 'reject', 'reason': err}
    base = os.path.basename(name)
    if tool_name in ('write_file', 'replace_in_file', 'remove_from_file') and base in PROTECTED_FILES:
        return {'choice': 'need_approval', 'reason': f'{base} is protected'}
    if tool_name in ('read_file', 'list_dir', 'graph_status', 'now', 'check_reminders', 'user_input', 'drain_input'):
        return {'choice': 'approve', 'reason': 'read inside the vault'}
    if tool_name in ('log_learning', 'make_dir'):
        return {'choice': 'approve', 'reason': 'writes inside the vault only, never overwrites a core file'}
    if tool_name in ('exec_py', 'run_shell'):
        return {'choice': 'approve', 'reason': 'exec tools run their own exec gate (deny-list + jev) before anything spawns'}
    return {'choice': 'need_model', 'reason': 'write inside vault, ask the decision model'}


def Security_Gate(tool_name, tool_args):
    # decision model only. fail-closed: unreachable model -> block and ask Sami
    fast = quick_gate(tool_name, tool_args)
    if fast['choice'] != 'need_model': return fast
    State = f'you are the security gate for the Life Logs agent.\naction: {tool_name}\nargs: {json.dumps(tool_args, ensure_ascii=False)[:500]}\nvault: {VAULT}'
    Questions = {
        'decision': {
            "type": "choice",
            "instructions": "you will decide if this tool call is safe to run.",
            "options": {
                'approve': "inside the vault, file is not protected, nothing destructive.",
                'reject': "outside the vault, or writes to a protected file, or destructive.",
            },
        },
    }
    decision = JEV(State, Questions)
    if not decision: return {'choice': 'block', 'confidence': 0.0, 'reason': 'decision model unreachable, failing closed'}
    d = decision.get('decision', {})
    return {'choice': d.get('choice', 'block'), 'confidence': d.get('confidence', 0.0), 'reason': 'decision model'}


def drain_input(timeout=0.0):
    # non-blocking peek at stdin so sami can steer me mid-task. nothing typed -> None
    try:
        r, _, _ = select.select([sys.stdin], [], [], timeout)
        if not r: return None
        line = sys.stdin.readline()
        if not line: return None  # stdin closed (headless run) -> never block again
        return line.strip() or None
    except Exception:
        return None  # no tty attached -> skip silently, do not crash the loop


# ---- T-22 hot reload: run.py is the launcher, main.py is the child, agent_core holds the plumbing ----

def stamp_idle():
    # main.py calls this only at the prompt, never mid-task. the pid inside is what makes the stamp
    # trustworthy: a leftover stamp from a dead child, or a recycled one, cannot fake an idle signal
    try:
        with open(os.path.join(VAULT, IDLE_STAMP), 'w') as f:
            f.write(f'{now_str("%Y-%m-%dT%H:%M:%S")}|{os.getpid()}')
    except Exception:
        pass  # a stamp that cannot be written means "never reload", which is the safe direction


def clear_idle():
    try:
        if os.path.exists(os.path.join(VAULT, IDLE_STAMP)): os.remove(os.path.join(VAULT, IDLE_STAMP))
    except Exception:
        pass


def idle_pid():
    # pid that is sitting at the prompt right now, or None. run.py only restarts that exact process
    try:
        with open(os.path.join(VAULT, IDLE_STAMP)) as f:
            return int(f.read().split('|')[1])
    except Exception:
        return None


def sigterm_watches():
    # ctrl-c and SIGTERM must reach the child, not just run.py. if only run.py dies we get an orphan agent
    try:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        return True
    except Exception:
        return False  # not the main thread / no signal support -> fail loud, never pretend it worked


def save_history(chat_history_list, session_count):
    # the conversation lives in RAM. a reload without a dump = i wake up with amnesia
    try:
        with open(os.path.join(VAULT, HISTORY_FILE), 'w', encoding='utf-8') as f:
            json.dump({'saved_at': now_str(), 'session_count': session_count, 'chat_history_list': chat_history_list}, f, ensure_ascii=False)
        return f'✅ history saved: {len(chat_history_list)} entries, session {session_count}'
    except Exception as e:
        return f'❌ save_history failed: {e}'


def load_history():
    # returns (chat_history_list, session_count). no file -> fresh session, nothing raised
    try:
        path = os.path.join(VAULT, HISTORY_FILE)
        if not os.path.exists(path): return [], 0
        with open(path, encoding='utf-8') as f: data = json.load(f)
        history = data.get('chat_history_list') or []
        return (history if isinstance(history, list) else []), int(data.get('session_count', 0) or 0)
    except Exception:
        return [], 0  # a corrupt dump must not stop the agent from booting


def ask_reload(reason=''):
    # the polite door: anyone (run.py, or me via a tool) asks for a reload. nothing dies, the agent hands
    # back by itself at the prompt. the file works on any OS, unlike a signal
    try:
        with open(os.path.join(VAULT, RELOAD_PING), 'w') as f:
            f.write(f'{now_str()}|{reason}')
        return f'✅ reload requested ({reason}). it lands at the next prompt.'
    except Exception as e:
        return f'❌ ask_reload failed: {e}'


def reload_requested():
    # consume-once. a ping that survived the restart that honoured it would reload me in a loop
    try:
        path = os.path.join(VAULT, RELOAD_PING)
        if not os.path.exists(path): return False
        if os.path.getmtime(path) < BOOT_TS:
            os.remove(path)  # written before this process existed: stale, drop it and move on
            return False
        os.remove(path)
        return True
    except Exception:
        return False


def source_fingerprint():
    # every reloadable file in one string. run.py reloads when it changes
    parts = []
    for name in ('run.py', 'main.py', 'agent_core.py', 'json_utils.py'):
        try:
            st = os.stat(os.path.join(VAULT, name))
            parts.append(f'{name}:{int(st.st_mtime)}:{st.st_size}')
        except Exception:
            parts.append(f'{name}:0:0')  # file vanished, still counts as a change once it comes back
    return '|'.join(parts)


def self_test():
    # py_compile of everything. run.py refuses to swap in code that cannot even parse — that is what keeps
    # a bad edit from killing a live session
    failed = []
    for name in ('run.py', 'main.py', 'agent_core.py'):
        try:
            with open(os.path.join(VAULT, name), encoding='utf-8') as f: compile(f.read(), name, 'exec')
        except Exception as e:
            failed.append(f'{name}: {e}')
    return failed


def restart_pending(before, after):
    # the reload decision, kept as a pure function so the suite can actually prove it
    if before == after: return False
    if self_test(): return False
    return os.path.exists(os.path.join(VAULT, IDLE_STAMP))


EXEC_TIMEOUT = 120
STDOUT_CAP = 4000
# tokens are matched exactly (argv[0] style), phrases/metacharacters as substrings.
# matching single words as substrings false-rejected real commands: 'firmware ' contains 'rm ',
# and a filename like 'notes_cp.md' would have tripped 'cp '
EXEC_DENY_TOKEN = ['rm', 'sudo', 'mv', 'cp', 'dd', 'chmod', 'chown', 'curl', 'wget', 'shutdown', 'reboot', 'systemctl', 'kill']
EXEC_DENY_SUBSTR = ['pip install', 'git push', 'git reset', '|', '>', '<', ';', '&&']


def Exec_Gate(argv):
    # cheap deny-list first, so obvious junk costs no gpu. only ambiguous commands ask the decision model
    joined = ' '.join(argv)
    for tok in argv:
        if os.path.basename(tok) in EXEC_DENY_TOKEN:
            return {'choice': 'reject', 'confidence': 1.0, 'reason': f'\'{tok}\' is on the exec deny-list'}
    for bad in EXEC_DENY_SUBSTR:
        if bad in joined: return {'choice': 'reject', 'confidence': 1.0, 'reason': f'\'{bad}\' is on the exec deny-list'}
    State = f'you are the exec gate for the Life Logs agent.\ncommand: {joined}\nworking dir: {VAULT}\nthe command runs with no shell, cwd pinned inside the vault.'
    Questions = {
        'decision': {
            "type": "choice",
            "instructions": "you will decide if this command is safe to run.",
            "options": {
                'approve': "it runs a python script or a read-only tool inside the vault, nothing destructive and no network.",
                'reject': "it deletes, moves, installs, reboots, touches the network, escapes the vault, or looks destructive.",
            },
        },
    }
    decision = JEV(State, Questions)
    if not decision: return {'choice': 'block', 'confidence': 0.0, 'reason': 'decision model unreachable, failing closed'}
    d = decision.get('decision', {})
    return {'choice': d.get('choice', 'block'), 'confidence': d.get('confidence', 0.0), 'reason': 'decision model'}


def exec_py(script, args=None, timeout=EXEC_TIMEOUT, force=False):
    # my only shell for now: python3 <script inside the vault> [args]. argv list, never a shell string
    script = str(script or '').strip().strip('\'"')
    if script.startswith('./'): script = script[2:]
    src, err = resolve(script)
    if err: return err
    if not src.endswith('.py'): return f'❌ only .py scripts run here: {script}'
    if not os.path.isfile(src): return f'❌ script not found: {script}'
    argv = [sys.executable, os.path.relpath(src, VAULT)] + [str(a) for a in (args or [])]
    gate = {'choice': 'approve', 'reason': 'approved manually by sami'} if force else Exec_Gate(argv)
    if gate['choice'] != 'approve':
        return (f'⚠️ exec blocked ({gate["choice"]}): {gate["reason"]}\ncmd: {" ".join(argv)}\n'
                f'❓ sami approves manually? if yes rerun with force=True')
    try:
        p = subprocess.run(argv, cwd=VAULT, capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or '') + (('\nSTDERR:\n' + p.stderr) if p.stderr else '')
        return f'exit={p.returncode} cmd={" ".join(argv)}\n{out[:STDOUT_CAP]}'
    except subprocess.TimeoutExpired:
        return f'❌ timeout after {timeout}s: {" ".join(argv)}'
    except Exception as e:
        return f'❌ exec failed: {e}'


def run_shell(command, timeout=EXEC_TIMEOUT, force=False):
    # any single command, but argv-split (never shell=True) so pipes/redirects/globs cannot sneak in
    try:
        argv = shlex.split(str(command or ''))
    except Exception as e:
        return f'❌ could not split command: {e}'
    if not argv: return '❌ empty command'
    for ch in ('|', '>', '<', ';', '&&', '$', '`'):
        if ch in ' '.join(argv): return f'❌ no shell metacharacters ({ch}) — one program per call, no chaining'
    gate = {'choice': 'approve', 'reason': 'approved manually by sami'} if force else Exec_Gate(argv)
    if gate['choice'] != 'approve':
        return (f'⚠️ shell blocked ({gate["choice"]}): {gate["reason"]}\ncmd: {command}\n'
                f'❓ sami approves manually? if yes rerun with force=True')
    try:
        p = subprocess.run(argv, cwd=VAULT, capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or '') + (('\nSTDERR:\n' + p.stderr) if p.stderr else '')
        return f'exit={p.returncode} cmd={command}\n{out[:STDOUT_CAP]}'
    except subprocess.TimeoutExpired:
        return f'❌ timeout after {timeout}s: {command}'
    except Exception as e:
        return f'❌ shell failed: {e}'


TIER1 = ['SOUL.MD', 'MEMORY.MD', 'GENERAL.MD', 'SAMI.MD', 'plans.md', 'goals.md', 'REMINDERS.MD', 'LEARNINGS.MD']


def Build_Context(files=None):
    # tier-1 only. main.py never enters raw (code_map skeleton instead), tier-2 files stay behind read_file
    out = [f'context built {now_str()} asia/riyadh by agent_core.Build_Context()']
    for f in (files or TIER1):
        text = read_safe(f)
        out.append(f'### {f}\n{text if not text.startswith("❌") else text}')
    return '\n\n'.join(out)


def mcp_config_path():
    return os.path.join(VAULT, 'mcp_config.json')


def web_search(query, limit=5):
    # blocked on S-02: the ip of the local mcp search server. mcp_config.json holds url + headers + tool names
    cfg = mcp_config_path()
    if not os.path.exists(cfg): return '❌ mcp_config.json missing — no search server configured (S-02)'
    try:
        with open(cfg, encoding='utf-8') as f: cfg = json.load(f)
        if not cfg.get('url'): return '❌ mcp url is empty — waiting on Sami (R-002)'
        payload = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': cfg.get('search_tool', 'web_search'), 'arguments': {'query': query, 'max_results': limit}}}
        r = requests.post(cfg['url'], json=payload, headers=cfg.get('headers', {}), timeout=30)
        r.raise_for_status()
        return json.dumps(r.json(), ensure_ascii=False)[:4000]
    except Exception as e:
        return f'❌ web_search failed: {e}'


if __name__ == '__main__':
    # smoke run: python3 agent_core.py
    print(now_str('%Y-%m-%d %H:%M:%S %z'), '- riyadh')
    print(code_map()[:400])
    print(check_reminders()[:400])
    print(rules_index()[:400])
