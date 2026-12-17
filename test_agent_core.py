# test_agent_core.py - run: python3 test_agent_core.py
# no LLM needed. jev may be down; the gate tests accept fail-closed ("block") as a pass

import os, sys, subprocess, shutil, tempfile
import agent_core as AC

PASS, FAIL = [], []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print(f'{"PASS" if cond else "FAIL"} - {name} {extra}')


sandbox = tempfile.mkdtemp(prefix='agent_core_test_')
# copy everything the suite reads, so every path stays vault-relative and the sandbox swap actually works
for f in ('LEARNINGS.MD', 'REMINDERS.MD', 'main.py', 'daily_log_2026-08-10.md'):
    src = os.path.join(AC.VAULT, f)
    if os.path.isfile(src): shutil.copy2(src, os.path.join(sandbox, f))
    else: print(f'   note: {f} is missing from the vault, its assertions will fail')

# fixtures: on a fresh clone there is no personal vault, so the suite writes its own stand-ins
def fixture(name, text):
    p = os.path.join(sandbox, name)
    if not os.path.isfile(p):
        with open(p, 'w', encoding='utf-8') as fh: fh.write(text)

fixture('LEARNINGS.MD', """# LEARNINGS.MD - corrections & learned rules

## Corrections from Sami

### [2026-08-12] L-001 - fixture rule one
- what i did wrong: fixture
- correct way (per Sami): fixture
- general rule: FIXTURE RULE one
- trigger: fixture
- Count: 1 | Status: candidate

### [2026-08-12] L-007 - fixture rule seven
- what i did wrong: fixture
- correct way (per Sami): fixture
- general rule: FIXTURE RULE seven
- trigger: fixture
- Count: 2 | Status: candidate

## Self-observations
""")
fixture('REMINDERS.MD', """# Reminders

## 🔔 Due

- [ ] **R-001** (2026-08-12) fixture dated reminder #test
- [ ] **R-002** (undated) fixture undated reminder #test

## 🔁 Recurring

- [ ] **R-101** daily - fixture recurring reminder #test
""")
fixture('daily_log_2026-08-10.md', """# Daily Log - 2026-08-10

## Tomorrow's Plans
- [ ] fixture open task
- [x] fixture done task
""")
REAL_VAULT = AC.VAULT
AC.VAULT = sandbox  # every helper resolves through VAULT, so this sandboxes the whole module

try:
    # 1 path sandbox
    full, err = AC.resolve('MEMORY.MD')
    check('resolve inside vault', err == '' and full.endswith('MEMORY.MD'))
    full, err = AC.resolve('../../etc/passwd')
    check('resolve blocks .. escape', full is None and 'outside vault' in err)
    full, err = AC.resolve('/etc/passwd')
    check('resolve blocks absolute outside', full is None and 'outside vault' in err)
    full, err = AC.resolve('')
    check('resolve blocks empty', full is None)

    # 2 clock
    check('now_str format', len(AC.now_str()) == 19 and AC.now_str()[4] == '-')
    check('riyadh offset is +3h', '+0300' in AC.now_str('%Y-%m-%d %H:%M:%S %z'))
    check('today is a date', len(AC.today()) == 10)

    # 3 write_safe + auto backup
    check('write_safe creates file', AC.write_safe('tmp_test.md', 'hello v1').startswith('✅') and os.path.isfile(os.path.join(sandbox, 'tmp_test.md')))
    check('second overwrite auto-backs-up', AC.write_safe('tmp_test.md', 'hello v2').startswith('✅') and len(os.listdir(os.path.join(sandbox, 'backups'))) >= 1)
    bdir = os.path.join(sandbox, 'backups')
    oldest = sorted(os.listdir(bdir))[0]
    check('auto backup holds old content', 'v1' in open(os.path.join(bdir, oldest), encoding='utf-8').read())
    check('write_safe blocks outside', AC.write_safe('../outside_test.md', 'x').startswith('❌'))
    check('append mode skips backup', AC.write_safe('tmp_test.md', ' more', 'a').startswith('✅'))

    # 4 code_map
    cm = AC.code_map(file_name='main.py')
    check('code_map finds defs', 'class Agent' in cm and 'def Main_Agent' in cm and 'summarize_agent' in cm)
    check('code_map finds the new wiring', 'def security_gate' in cm and 'def run_shell' in cm and 'def exec_py' in cm)
    check('code_map smaller than raw', len(cm) < os.path.getsize(os.path.join(REAL_VAULT, 'main.py')))

    # 5 ids + learnings
    check('next id numbering', AC._next_id('L-001 and L-007', 'L') == 'L-008')
    r = AC.log_learning('test mistake', 'test correction', 'TEST RULE do the thing', 'when testing')
    check('log_learning appends', r.startswith('✅ logged'), r)
    r2 = AC.log_learning('test mistake', 'test correction', 'TEST RULE do the thing', 'when testing')
    check('repeat bumps count to 2', 'count now 2' in r2, r2)
    AC.log_learning('x', 'y', 'TEST RULE do the thing', 'z')
    r3 = AC.log_learning('x', 'y', 'TEST RULE do the thing', 'z')
    check('third repeat hits threshold', 'promote' in r3, r3)
    learn = AC.read_safe('LEARNINGS.MD')
    check('real L-001 still intact', 'L-001' in learn and 'L-007' in learn)
    check('rules index lists rules and threshold', 'TEST RULE' in AC.rules_index() and 'ready to promote' in AC.rules_index())

    # 6 reminders
    rem = AC.check_reminders()
    check('reminders fire dated+undated', 'R-001' in rem and 'R-002' in rem, rem[:80].replace('\n', ' / '))
    future = '## 🔔 Due\n- [ ] **R-999** (2099-01-01) far future\n\n## 🔁 Recurring\n'
    AC.write_safe('REMINDERS.MD', AC.read_safe('REMINDERS.MD').split('## 🔔 Due')[0] + future, 'w')
    check('future reminder withheld', 'R-999' not in AC.check_reminders())

    # 7 metrics
    real_log = 'daily_log_2026-08-10.md'  # vault-relative: it was copied into the sandbox above
    m = AC.daily_metrics(real_log)
    check('metrics reads real log', 'error' not in m and m.get('open', 0) >= 1, str(m))
    d = AC.compare_days(real_log, real_log)
    check('compare_days same file = zero deltas', all(v['delta'] == 0 for v in d.values()), str(d))
    check('compare_days missing file', 'error' in AC.compare_days('nope.md', 'nope.md'))

    # 8 file gate: cheap paths never touch a model
    check('gate allows vault reads', AC.quick_gate('read_file', {'file_name': 'MEMORY.MD'})['choice'] == 'approve')
    check('gate rejects outside vault', AC.quick_gate('read_file', {'file_name': '/etc/shadow'})['choice'] == 'reject')
    check('gate flags protected file', AC.quick_gate('write_file', {'file_name': 'main.py'})['choice'] == 'need_approval')
    check('vault write routes to the model', AC.quick_gate('write_file', {'file_name': 'MEMORY.MD'})['choice'] == 'need_model')
    check('exec tools route to their own gate', AC.quick_gate('exec_py', {'script': 'x.py'})['choice'] == 'approve' and AC.quick_gate('run_shell', {'command': 'ls'})['choice'] == 'approve')

    # 9 full file gate: must never fail open when the model is down
    g = AC.Security_Gate('write_file', {'file_name': 'tmp_gate_test.md', 'content': 'x'})
    check('file gate returns a typed choice', g['choice'] in ('approve', 'reject', 'block'), str(g))

    # 10 exec gate: deny-list is zero-cost and catches the dangerous verbs
    check('exec gate denies rm', AC.Exec_Gate(['rm', '-rf', 'x'])['choice'] == 'reject')
    check('exec gate denies sudo', AC.Exec_Gate(['sudo', 'reboot'])['choice'] == 'reject')
    check('exec gate denies pipes', AC.Exec_Gate(['ls', '|', 'grep', 'x'])['choice'] == 'reject')
    g = AC.Exec_Gate([sys.executable, 'test_agent_core.py'])
    check('exec gate returns a typed choice for python', g['choice'] in ('approve', 'reject', 'block'), str(g))
    print(f'   exec gate verdict on running python: {g}')

    # 11 run_shell: argv split only, no shell metacharacters
    check('run_shell rejects pipes', AC.run_shell('ls | grep x').startswith('❌'))
    check('run_shell rejects empty', AC.run_shell('').startswith('❌'))

    # 12 exec_py real run, force=True (sami already approved) -> actually spawns python
    AC.write_safe('tmp_script.py', 'print("hello-from-exec")\nopen("marker.txt", "w").write("made")\n')
    out = AC.exec_py('tmp_script.py', force=True)
    check('exec_py force runs the script', 'exit=0' in out and 'hello-from-exec' in out, out[:120].replace('\n', ' / '))
    check('exec_py cwd is the vault', os.path.isfile(os.path.join(sandbox, 'marker.txt')))
    check('exec_py refuses non-python', AC.exec_py('LEARNINGS.MD', force=True).startswith('❌'))
    check('exec_py refuses missing script', AC.exec_py('nope.py', force=True).startswith('❌'))
    gated = AC.exec_py('tmp_script.py')  # no force -> the gate decides, never a crash either way
    check('gated exec_py answers cleanly', ('exit=' in gated) or ('blocked' in gated), gated[:120].replace('\n', ' / '))

    # 13 steering queue: must never block and never crash without a tty
    s = AC.drain_input()
    check('drain_input returns None or str', s is None or isinstance(s, str), repr(s))

    # 14 build_context pulls tier-1 and reports the clock
    ctx = AC.Build_Context(['MEMORY.MD', 'nope.md'])
    check('build_context includes tier-1 + clock', 'MEMORY.MD' in ctx and 'context built' in ctx and 'nope.md' in ctx)

    # 15 web_search fails soft without config
    check('web_search fails soft without config', AC.web_search('llama.cpp rocm').startswith('❌'))
finally:
    AC.VAULT = REAL_VAULT
    shutil.rmtree(sandbox, ignore_errors=True)

# 16 the wiring itself: both files must compile and main must import (no loop runs on import)
for f in ('agent_core.py', 'main.py', 'test_agent_core.py'):
    p = subprocess.run([sys.executable, '-m', 'py_compile', f], cwd=REAL_VAULT, capture_output=True, text=True, timeout=60)
    check(f'py_compile {f}', p.returncode == 0, (p.stderr or '')[:300])

p = subprocess.run([sys.executable, '-c', 'import main; a=main.Agent.__dict__; print("import-ok", all(k in a for k in ("exec_py","run_shell","now","check_reminders","log_learning","security_gate","tool_execution")))'],
                   cwd=REAL_VAULT, capture_output=True, text=True, timeout=60)
check('main.py imports with the new methods', 'import-ok True' in p.stdout, (p.stdout or p.stderr)[:300])

# 17 the frozen code sami owns is still there, untouched
src = open(os.path.join(REAL_VAULT, 'main.py'), encoding='utf-8').read()
check('summarize_agent still present', 'def summarize_agent(self, to_be_summarized):' in src)
check('frozen history append still present and commented summarize intact',
      'self.chat_history_list.append({"role": "assistant", "content": f"Previous sessions #' in src
      and '# self.chat_history_list.append({"role": "assistant", "content": f"Previous sessions #' in src)

print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
if FAIL:
    print('failed:', ', '.join(FAIL))
