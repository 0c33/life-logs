# run.py — the launcher (T-22). sami starts me with: python3 run.py
#
#   run.py          this file. never hot-reloaded: it has to survive the thing it restarts
#     └─ main.py    the agent. hot-reloaded on change, but only while it is idle at the prompt
#          └─ agent_core.py / json_utils.py    watched too, main.py imports them
#
# why a launcher instead of one file: python loads a module once. an agent that edits main.py cannot see
# its own edit until the process restarts (S-005). this removes that wait, and it gives us a real restart
# path instead of asking sami to do it by hand (R-008).
#
# three rules it enforces:
#   1. reload only at the safe point. main.py stamps idle.stamp when it reaches the prompt, and deletes it
#      the moment it starts working. mid-task we never kill anything.
#   2. never boot broken code. every watched file is compile()d before we swap. if it does not parse, we
#      keep the running session and print what is wrong. fix forward instead of flailing.
#   3. never reload-loop on a child that dies at once. one retry, then stop and hand the traceback to sami.

import os, sys, time, subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agent_core as AC


def main():
    AC.sigterm_watches()  # ctrl-c / SIGTERM must reach the child, or we leave an orphan agent behind
    print(f'⚡ run.py launcher, riyadh {AC.now_str()}. child: {AC.CHILD_SCRIPT}. '
          f'hot reload armed, safe point = the prompt. ctrl-c twice to end both.', flush=True)
    crash_at, crash_count, warned = 0.0, 0, set()
    while True:
        warned.clear()
        child = subprocess.Popen([sys.executable, AC.CHILD_SCRIPT], cwd=AC.VAULT)  # stdio inherited: the
        started = time.time()  # terminal belongs to the agent, run.py is invisible while it is healthy
        before = AC.source_fingerprint()
        while True:
            time.sleep(1)
            running = child.poll() is None
            after = AC.source_fingerprint()
            if running and after != before:
                failed = AC.self_test()
                if failed:
                    for f in failed:
                        if f not in warned:
                            warned.add(f)
                            print(f'⚠️ change detected but NOT reloaded, it does not parse:\n   {f}', flush=True)
                elif AC.restart_pending(before, after):
                    print(f'♻️ change detected, idle at the prompt — reloading ({AC.now_str()})', flush=True)
                    child.terminate()
                    try:
                        child.wait(timeout=10)
                    except Exception:
                        child.kill()
                    break
                if after != before: before = after  # self_test only blocks this one edit, not forever
            if not running:
                code, duration = child.returncode, time.time() - started
                before = AC.source_fingerprint()
                if code in (0, None):
                    print(f'✅ agent exited cleanly ({code}). launcher stopping too.', flush=True)
                    return
                print(f'❌ agent exited code={code} after {duration:.0f}s', flush=True)
                if duration < 10:
                    crash_count += 1
                    if time.time() - crash_at > 120: crash_count = 1
                    crash_at = time.time()
                    if crash_count >= 2:
                        print('⚠️ the agent died twice at once. not restarting again, that would loop forever.\n'
                              '   fix whatever is broken and start me again: python3 run.py\n'
                              '   the conversation dump is still on disk, nothing was lost.', flush=True)
                        return
                    time.sleep(AC.COOLDOWN)
                break
        # fell out of the inner loop: either a reload was requested or the child died and we retry
    # unreachable, the loop only exits on return


if __name__ == '__main__':
    main()
