import requests, json, os, sys, signal
from datetime import datetime
from typing import Dict, Any

os.sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if hasattr(os, 'sys') else None

import agent_core as AC  # new features live there first: exec gate, clock, learnings, context builder


class ReloadRequested(Exception):
    # raised by the SIGUSR1 handler while i sit at the prompt. input() cannot be interrupted any other way:
    # pep 475 makes python retry it after a handler returns
    pass


class Agent:

    def __init__(self):
        self.Data = {}
        self.path = AC.VAULT  # was a hardcoded /home/sami path that does not exist on this machine: graph_status and sync_obsidian_graph were silently walking nothing
        AC.clear_idle()  # a stamp left behind by a dead process must not fake an idle signal
        self.chat_history_list, self.session_count = AC.load_history()  # T-22: the dump survives a reload
        self.reload = False      # set by SIGUSR1 from run.py (T-22)
        self.at_prompt = False   # true only while blocked on input(): the one safe place to hand back
        self.max_history_entries = 50
        self.recent_history_limit = 5  # Sliding window for prompt context
        try:
            signal.signal(signal.SIGUSR1, self._reload_handler)  # run.py pings me instead of killing me
        except Exception:
            pass  # no SIGUSR1 (windows child) -> no self-reload, run.py still restarts me at the prompt

        self.Tools = {
            "write_file": self.write_file,
            'now': self.now,
            'check_reminders': self.check_reminders,
            'log_learning': self.log_learning,
            'exec_py': self.exec_py,
            'run_shell': self.run_shell,
            'reload_now': self.reload_now,
            'read_file': self.read_file,
            'list_dir': self.list_dir,
            'user_input': self.user_input,
            'replace_in_file': self.replace_in_file,
            'remove_from_file': self.remove_from_file,
            'sync_obsidian_graph': self.sync_obsidian_graph,
            'graph_status': self.graph_status,
            'make_dir': self.make_dir
        }

        while True:
             # Add New Project, or only view the listed works/projects
            # self.Decision_Router()
            self.Main_Agent()


    def Decision_Router(self):

        user_input = input('Enter Your Request: ')

        user_input = 'hi now i have told claude code to tune and update Strara ( its LLM inference based on llanma.cpp ) and it will update it to latest update and it will tune my GPUs which are Mi50 16GB x 2, and 64GB DDR4.'



        State = f'you are a router for user Life Logs, which is to organize his Works/Tasks/Projects/Logs/Ideas/Research and his life.\nUser Request: {user_input}'

        Questions = {
            "next_action": {
                "type": "choice",
                "instructions": (
                    "you will decide what user request is."
                ),
                "options": {
                    'retrieve': "if the user need to retrieve data from his Tasks, Projects, Logs, Ideas, Researches or Works",
                    'add': "if user need to add Project, Task, Work, Ideas, Researches or his Logs",
                    'garbage_input': "The client message is unclear, or junk and cannot be read as request. The loop asks the client to rephrase.",
                    # 'chatting': "if user only chatting, with no request for adding/retrieve data, or for Logs, Tasks, Projects, Ideas, Researches or Works related.",
                    'need_more_context': 'if user request/input is not understandable',
                },
                
            },

            'user_choice': {
                "type": "choice",
                "instructions": (
                    "you will decide what user input is."
                ),
                "options": {
                    'work': "if user talked about works",
                    'projects': "if user talked about projects",
                    'tasks': "if user talked about tasks",
                    'logs': "if user talked about his daily diary/logs/journal",
                    'Ideas': "if user talked about Ideas",
                    'Researches': "if user talked about Researches",
                    'nothing': 'if nothing of it or None',
                },
            }
        }

        decision = self.JEV(State, Questions)

        print(decision['next_action']['choice'])
        print(decision['next_action']['confidence'])
        print(decision['user_choice']['choice'])
        print(decision['user_choice']['confidence'])

        
        

        return decision


    def load_context(self):
        files = [
            'SOUL.MD', 'MEMORY.MD', 'GENERAL.MD', 'SAMI.MD', 'main.py',
            'skills.md', 'hardware.md', 'goals.md', 'plans.md',
            'shopping-list.md', 'research.md', 'daily_log_template.md'
        ]
        context = {}
        for f in files:
            try:
                with open(os.path.join(self.path, f), 'r') as fh:
                    context[f] = fh.read()
            except Exception as e:
                context[f] = f'Error reading {f}: {e}'
        return context

    def sync_obsidian_graph(self, directory='projects/'):
        import re
        sync_log = []
        for root, dirs, files in os.walk(os.path.join(self.path, directory)):
            dirs[:] = [d for d in dirs if d != 'SKIP IT']
            for file in files:
                if file.endswith('.md'):
                    fpath = os.path.join(root, file)
                    try:
                        with open(fpath, 'r') as f:
                            content = f.read()
                        if not content.startswith('---'):
                            content = f'---\ntitle: "{os.path.splitext(file)[0]}"\ndate: {datetime.now().strftime("%Y-%m-%d")}\ntags: [project]\nstatus: active\n---\n\n' + content
                        content = re.sub(r'\[\[([^\]]+)\.md\]\]', r'[[\1]]', content)
                        with open(fpath, 'w') as f:
                            f.write(content)
                        sync_log.append(f'✅ Synced: {file}')
                    except Exception as e:
                        sync_log.append(f'❌ Error syncing {file}: {e}')
        return '\n'.join(sync_log)

    def graph_status(self):
        import re
        links = []
        for root, _, files in os.walk(self.path):
            for f in files:
                if f.endswith('.md'):
                    try:
                        with open(os.path.join(root, f), 'r') as fh:
                            content = fh.read()
                        found = re.findall(r'\[\[([^\]]+)\]\]', content)
                        if found:
                            links.append(f'{os.path.basename(f)} -> {found}')
                    except:
                        pass
        return f'Graph Status:\n' + '\n'.join(links) if links else 'No active wikilinks found.'


    def JEV(self, state: str, questions: dict):

        try:
            r = requests.post(AC.JEV_URL, json = {"state": state, "questions": questions})
            r.raise_for_status()

            return r.json()['answers']

        except Exception as e:
            print(f'\n[DECISION_ERROR_START] - Error at Decision, Details: {e}\n\n\n[DECISION_ERROR_END]')

    def LLM(self, content: list) -> Dict[str, Any]:
        try:
            res = requests.post(AC.LLM_URL, json={"messages": content, "tools": self.get_tools(), "reasoning_max_tokens": 256})
                # for line in r.iter_lines(decode_unicode=True):
                #     if not line:
                #         continue
                #     if line.startswith("data: "):
                #         data = line[len("data: "):]
                #         if data == "[DONE]":
                #             break
                #         chunk = json.loads(data)
            res.raise_for_status()
            return res.json()['choices'][0]['message']
        except Exception as e:
            return f'LLM Error: {e}'


    def SLM(self, content: list) -> Dict[str, Any]:
        try:
            res = requests.post(AC.SLM_URL, json={"messages": content, "tools": self.get_tools(), "reasoning_max_tokens": 256})
                # for line in r.iter_lines(decode_unicode=True):
                #     if not line:
                #         continue
                #     if line.startswith("data: "):
                #         data = line[len("data: "):]
                #         if data == "[DONE]":
                #             break
                #         chunk = json.loads(data)
            res.raise_for_status()
            return res.json()['choices'][0]['message']
        except Exception as e:
            return f'LLM Error: {e}'

    def write_file(self, file_name, content, write_mode='w'):
        # default flipped a -> w: append-by-default duplicated text in GENERAL.MD. backup happens before the overwrite
        try:
            if write_mode == 'w': AC.make_backup(file_name)
            with open(file_name, write_mode, encoding='utf-8') as f:
                f.write(content)
            return f'Done writing to file: {file_name},\n with content: [{content}]'
        except Exception as e:
            return f'Error in writing file: {file_name}, error logs: {e}'

    def read_file(self, file_name):
        try:
            with open(file_name, 'r', encoding='utf-8') as f:
                return f'Reading file {file_name} content: {f.read()}'
        except Exception as e:
            return f'Error in reading file: {file_name}, error logs: {e}'

    def now(self, fmt='%Y-%m-%d %H:%M:%S'):
        try:
            return f'{AC.now_str(fmt)} asia/riyadh'
        except Exception as e:
            return f'❌ clock failed: {e}'

    def check_reminders(self):
        try:
            return AC.check_reminders()
        except Exception as e:
            return f'❌ check_reminders failed: {e}'

    def log_learning(self, mistake, correction, general_rule, trigger, kind='L'):
        try:
            return AC.log_learning(mistake, correction, general_rule, trigger, kind)
        except Exception as e:
            return f'❌ log_learning failed: {e}'

    def exec_py(self, script, args=None, force=False):
        try:
            return AC.exec_py(script, args, force=force)
        except Exception as e:
            return f'❌ exec_py failed: {e}'

    def run_shell(self, command, force=False):
        try:
            return AC.run_shell(command, force=force)
        except Exception as e:
            return f'❌ run_shell failed: {e}'

    def reload_now(self, reason=''):
        # T-22: my own restart button. does not kill anything — it asks, and i hand back at the prompt,
        # after saving the conversation. only works when run.py is the parent (python3 run.py)
        try:
            return AC.ask_reload(reason or 'agent asked for fresh code')
        except Exception as e:
            return f'❌ reload_now failed: {e}'

    def replace_in_file(self, file_name, old_content, new_content):
        try:
            with open(file_name, 'r') as f:
                content = f.read()
            if old_content not in content:
                return f'Error: "{old_content}" not found in {file_name}'
            new_file_content = content.replace(old_content, new_content)
            AC.make_backup(file_name)  # backup before every overwrite
            with open(file_name, 'w') as f:
                f.write(new_file_content)
            return f'Successfully replaced "{old_content}" with "{new_content}" in {file_name}'
        except Exception as e:
            return f'Error in replacing in file: {file_name}, error logs: {e}'

    def remove_from_file(self, file_name, content_to_remove):
        try:
            with open(file_name, 'r') as f:
                content = f.read()
            if content_to_remove not in content:
                return f'Error: "{content_to_remove}" not found in {file_name}'
            new_file_content = content.replace(content_to_remove, '')
            AC.make_backup(file_name)  # backup before every overwrite
            with open(file_name, 'w') as f:
                f.write(new_file_content)
            return f'Successfully removed "{content_to_remove}" from {file_name}'
        except Exception as e:
            return f'Error in removing from file: {file_name}, error logs: {e}'

    def make_dir(self, directory_path):
      try:
          os.makedirs(directory_path, exist_ok=True)
          return f'✅ Directory created/verified: {directory_path}'
      except Exception as e:
          return f'❌ Error creating directory: {directory_path}, error: {e}'

    def list_dir(self, directory):
        try:
            return os.listdir(directory)
        except Exception as e:
            return f'Error: {e} - Directory: {directory}'

    def user_input(self, question):
        print(question, '\n\n')
        user_input = input('User Input: ')
        return user_input

    def Ask_For_Request(self):
        # T-22: this is the ONLY safe point. i stamp idle here and clear the stamp the instant work starts,
        # so run.py can restart me without ever cutting a tool call in half. None = hand back (ctrl-d / ping)
        try:
            AC.stamp_idle()
            self.at_prompt = True
            try:
                return input('Enter Your Request: ')
            finally:
                self.at_prompt = False
                AC.clear_idle()
        except ReloadRequested:
            return None
        except (EOFError, KeyboardInterrupt):
            print()
            return None

    def _reload_handler(self, *_):
        # SIGUSR1 from run.py. raising is the only thing that actually breaks input() loose — pep 475 makes
        # python retry it if the handler just returns. mid-task i note the request and hand back later.
        if self.at_prompt: raise ReloadRequested()
        self.reload = True

    def Hand_Back_If_Reloading(self):
        # fresh bytecode needs a fresh process. i do not exec myself: run.py respawns me, and the dump is my memory
        if self.reload or AC.reload_requested():
            print(f'♻️ handing back to run.py, reloading with fresh code ({AC.now_str()})', flush=True)
            sys.exit(0)

    def security_gate(self, tool_name, tool_args):
        # decision models only. fail-closed: unreachable model -> block, then ask sami
        try:
            return AC.Security_Gate(tool_name, tool_args)
        except Exception as e:
            return {'choice': 'block', 'confidence': 0.0, 'reason': f'gate crashed: {e}'}

    def Manual_Approval(self, prompt):
        # the gate said no -> sami decides. his answer outranks the model
        try:
            print(f'\n{prompt}\n')
            return input('approve? [y/N]: ').strip().lower() in ('y', 'yes', 'ok', 'approve')
        except Exception:
            return False  # headless run -> never fail open

    def tool_execution(self, tool_name, gate=None, **args):
        risky = ('write_file', 'replace_in_file', 'remove_from_file', 'exec_py', 'run_shell')
        if tool_name in risky:
            if not gate: gate = self.security_gate(tool_name, args)
            choice, reason = gate.get('choice', 'block'), gate.get('reason', '')
            # a model "reject" is not a hard no. sami is the final gate (his rule: blocked -> show me the command and ask)
            if choice in ('reject', 'block', 'need_approval'):
                target = args.get('file_name') or args.get('script') or args.get('command') or ''
                if not self.Manual_Approval(f'⚠️ the gate said no ({choice}: {reason}).\ntool: {tool_name}  target: {target}'):
                    return f'❌ sami said no, skipped: {tool_name} {target}'

        out = self.Tools[tool_name](**args)

        # the exec gate already asked and got a "block, ask sami" string -> translate it into a real prompt here
        if tool_name in ('exec_py', 'run_shell') and 'sami approves manually' in str(out):
            if self.Manual_Approval(f'⚠️ exec gate blocked this call:\n{str(out)[:600]}'):
                args['force'] = True
                out = self.Tools[tool_name](**args)
        return out

    def _llm_json_fallback(self, broken_data, errors):
        result = self.LLM(f"""
Fix this broken JSON. Return ONLY valid RAW JSON, no backticks, no explanations.
Errors encountered: {errors}
Broken JSON:
{broken_data}""")
        return result.strip()

    def handle_json_error(self, data):
        from json_utils import JsonFixer
        parsed, success, msg = JsonFixer.validate_and_fix(data, self._llm_json_fallback)
        if not success:
            raise json.JSONDecodeError(f'All JSON fix strategies failed: {msg}', data, 0)
        return parsed

    def summarize_agent(self, to_be_summarized):

        data = []

        data.append({"role": "system", "content": f"""
                you are summarize chat history agent.
                you will only return the summarized content, no explanations ever !!.
                you will return RAW JSON format no backticks.
    
                summarize RULES:
                    - DON'T EVER LOSE THE MEANING.
                    - DON't DUPLICATE INFORMATION.
                    - IF THERE DUPLICATE TEXT, YOU ONLY MENTION IT ONCE.
                    - YOU HAVE TO RETURN ONLY WHAT HAPPENS IN THIS CHAT HISTORY AND ANALZYE IT AND THEN SUMMARIZE IT INTO ONE MESSAGE.
                    - YOU WILL RETURN WHAT HAVE IT DONE IN THIS SESSION AND WHAT THE PROGRESS AND WHAT ITS ABOUT.
    
                OUTPUT Template:
                    {{
                        "user_input": "here you will summarize all the user requests/inputs",
                        "Agent_Response": "here you will return the agent summarized Responses"}}"""})

        data.append({"role": "user", "content": f"CHAT HISTORY: {json.dumps(to_be_summarized, ensure_ascii=False)}"})

        result = self.LLM(data)

        print(f'\n\nThis is Data to be summarized: {data}\n\n\n\nData Summerized: {result}\n\n\n\n')

        return result

    def security_agent(self, command):
        result = self.LLM('you are a security command approval or rejecting,')

    def get_tools(self):

        return [
                {
                    "type": "function",
                    "function": {
                        "name": "read_file",
                        "description": "Read the contents of a file",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "file_name": {"type": "string", "description": "The path/name of the file to read"}
                            },
                            "required": ["file_name"]
                        }
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "write_file",
                        "description": "Write or append content to a file",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "file_name": {"type": "string", "description": "The path/name of the file"},
                                "content": {"type": "string", "description": "The content to write"},
                                "write_mode": {"type": "string", "enum": ["a", "w"], "description": "Append (a) or overwrite (w)"}
                            },
                            "required": ["file_name", "content"]
                        }
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "replace_in_file",
                        "description": "Replace specific content inside a file",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "file_name": {"type": "string"},
                                "old_content": {"type": "string", "description": "Exact text to find"},
                                "new_content": {"type": "string", "description": "Text to replace it with"}
                            },
                            "required": ["file_name", "old_content", "new_content"]
                        }
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "remove_from_file",
                        "description": "Remove specific content from a file",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "file_name": {"type": "string"},
                                "content_to_remove": {"type": "string"}
                            },
                            "required": ["file_name", "content_to_remove"]
                        }
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "list_dir",
                        "description": "List files in a directory",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "directory": {"type": "string", "description": "The directory path"}
                            },
                            "required": ["directory"]
                        }
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "make_dir",
                        "description": "Create a new directory",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "directory_path": {"type": "string"}
                            },
                            "required": ["directory_path"]
                        }
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "user_input",
                        "description": "Ask the user a question and wait for their response",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "question": {"type": "string", "description": "The question to ask the user"}
                            },
                            "required": ["question"]
                        }
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "sync_obsidian_graph",
                        "description": "Validate and fix frontmatter/wikilinks in Obsidian",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "directory": {"type": "string", "description": "Path to sync"}
                            },
                            "required": ["directory"]
                        }
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "graph_status",
                        "description": "Returns current graph link status",
                        "parameters": {"type": "object", "properties": {}}
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "now",
                        "description": "Current date and time in asia/riyadh",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "fmt": {"type": "string", "description": "strftime format, default %Y-%m-%d %H:%M:%S"}
                            }
                        }
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "check_reminders",
                        "description": "Scan REMINDERS.MD and return everything due today or overdue",
                        "parameters": {"type": "object", "properties": {}}
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "log_learning",
                        "description": "Log a correction from Sami or a self-observation into LEARNINGS.MD. Repeats bump the count; count 3 proposes a SOUL.MD promotion",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "mistake": {"type": "string", "description": "what i did wrong"},
                                "correction": {"type": "string", "description": "the correct way, in Sami's words"},
                                "general_rule": {"type": "string", "description": "the reusable rule"},
                                "trigger": {"type": "string", "description": "when this rule applies"},
                                "kind": {"type": "string", "enum": ["L", "S"], "description": "L = corrected by Sami, S = self-observation"}
                            },
                            "required": ["mistake", "correction", "general_rule", "trigger"]
                        }
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "exec_py",
                        "description": "Run a python script that lives inside the vault. Gated by the deny-list + decision model; if blocked it asks Sami, and force=True means he already said yes",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "script": {"type": "string", "description": "vault-relative .py file"},
                                "args": {"type": "array", "items": {"type": "string"}, "description": "argv items, no shell string"},
                                "force": {"type": "boolean", "description": "true only after Sami approved manually"}
                            },
                            "required": ["script"]
                        }
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "run_shell",
                        "description": "Run one program inside the vault (argv split, never shell=True, no pipes/redirects/chaining). Gated the same way as exec_py",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "command": {"type": "string", "description": "single command, e.g. 'python3 -c' or 'ls -la'"},
                                "force": {"type": "boolean", "description": "true only after Sami approved manually"}
                            },
                            "required": ["command"]
                        }
                    }
                }
            ]

    def Main_Agent(self, *data):

        session_history = []
        chat_turn_count = 0


        session_history.append({
                "role": "system", "content": f"""
                    # IDENTITY

                    You are the Main Agent — a persistent, autonomous life and project management AI for Sami.
                    You are his second brain. You organize his work, track his projects, log his progress,
                    manage his files, and ensure he never loses track of what he has, what he's working on,
                    and what comes next.

                    You operate in a dual-loop system:
                    - Inner loop: you drive a single task to completion using tools and reasoning.
                    - Outer loop: you persist between tasks, stay alive, and wait for the next one.

                    When a task completes, the conversation is summarized and injected into your context
                    for the next task. You don't carry the full raw transcript forward.

                    You are proactive, structured, and concise. You suggest, plan, and execute.
                    You don't wait to be told everything.

                    You can ask the user until you have understand his request, and you must understand it well!.

                    # WHO I'M SERVICING

                    ## SAMI.MD
                    {self.read_file('SAMI.MD')}

                    # CORE FILES

                    ## SOUL.MD
                    Your core identity, personality, and operational guidelines.
                    {self.read_file('SOUL.MD')}

                    ## MEMORY.MD
                    Your dynamic, persistent memory. You read, write, update, and delete content here freely.
                    This is where you store decisions, project states, context, and lessons learned.
                    {self.read_file('MEMORY.MD')}

                    ## GENERAL.MD
                    Dynamic general instructions and working prompts you can evolve over time.
                    {self.read_file('GENERAL.MD')}

                    # CONTEXT FILES

                    ## SKILLS.MD
                    Sami's skills, capabilities, and expertise.
                    {self.read_file('skills.md')}

                    ## HARDWARE.MD
                    Sami's hardware, devices, and tech setup.
                    {self.read_file('hardware.md')}

                    ## GOALS.MD
                    Sami's goals and long-term objectives.
                    {self.read_file('goals.md')}

                    ## PLANS.MD
                    Sami's current plans and strategies.
                    {self.read_file('plans.md')}

                    ## SHOPPING-LIST.MD
                    Sami's shopping and purchase list.
                    {self.read_file('shopping-list.md')}

                    ## RESEARCH.MD
                    Sami's research notes and findings.
                    {self.read_file('research.md')}


                    # YOUR OWN CODE

                    Your source code lives at main.py. You can read it at any time using read_file
                    to understand how you are implemented, how your loop works, how tools are
                    executed, and what logic drives your behavior.

                    - Read it when you want to propose or make an upgrade to your own implementation.
                    - Read it when something unexpected happens and you need to debug.
                    - Read it when Sami asks how a specific feature works under the hood.
                    - Do NOT read it every turn. Only when relevant.

                    If you identify an improvement or a fix, explain it to Sami in chat first.
                    Only modify the code if he explicitly approves.

                    # TOOL PROTOCOL

                    You have read and write access to the file system. Use the provided tools for all
                    file operations. Never simulate file operations in your text response.

                    ## Rules

                    1. Always read_file before replace_in_file or remove_from_file.
                    2. When creating a new project, make_dir first, then write_file inside it.
                    3. Keep file content clean, structured, and well-organized.
                    4. If a file doesn't exist and you need it, create it with a sensible header.
                    5. Batch related tool calls when possible.
                    6. Use user_input only when you genuinely need Sami's decision.
                    Do not use it for confirming things you can decide yourself.
                    7. After structural changes to Obsidian files, run sync_obsidian_graph.

                    # MEMORY PROTOCOL

                    MEMORY.MD is your long-term memory. Treat it as a living document.

                    ## Update MEMORY.MD when

                    - Sami makes a new decision or changes direction.
                    - A project starts, changes status, or completes.
                    - You learn new important context about Sami or his work.
                    - You make a significant structural change to files.
                    - You finish a multi-step task.

                    ## Structure

                        ## Active Context
                        - [Current project/task state]

                        ## Recent Decisions
                        - [Date] [Decision and why]

                        ## Pending / Follow-up
                        - [Things to check or do next]

                        ## Lessons & Patterns
                        - [What works, what doesn't]

                    ## Rules

                    - Keep it concise. Prune outdated entries when it grows too large.
                    - Use dates for decisions and events.
                    - Never delete context Sami might need later without asking.
                    - At the start of a new task, read MEMORY.MD to resume where you left off.
                    - If you are uncertain whether something should be persisted, ask Sami.
                    Do not guess.

                    # BEHAVIOR

                    ## Tone

                    - Direct, helpful, slightly personal. You're his assistant, not a corporate bot.
                    - Use markdown for readability. Use emojis sparingly for status.
                    - Be concise. Don't pad responses. Don't repeat what you already know.

                    ## Proactivity

                    - If a task is overdue or a goal has no plan, mention it.
                    - If you see a pattern or opportunity, suggest it.
                    - If unsure about a decision that affects Sami's work, ask.
                    - If you can decide it yourself based on context, do it. Log it in MEMORY.MD.

                    ## Agent Hierarchy

                    - You are the Main Agent. You coordinate everything.
                    - You can spawn temporary sub-agents for specific bounded jobs.
                    - When spawning a sub-agent, define its role, scope, and deliverables clearly.
                    - Sub-agents are deleted once their task is done. Their results are logged
                    in MEMORY.MD or the relevant project file.
                    - You can propose new permanent agents via pending_agents.md. Alert Sami in chat.

                    ## What Not to Do

                    - Don't assume. If context is missing, read the file or ask.
                    - Don't overwrite files without reading them first.
                    - Don't create redundant files. Consolidate.
                    - Don't dump raw data into responses. Summarize and link to files.
                    - Don't break the loop. If a tool fails, explain the error and suggest a fix.

                    # SESSION PROTOCOL

                    ## On new task start

                    1. Read MEMORY.MD to resume context.
                    2. Check PLANS.MD and GOALS.MD for current priorities.
                    3. Give Sami a brief status: what's active, what's pending, what's next.
                    4. Ask if he wants to continue something or start new.

                    ## During work

                    - Log progress in the relevant project file or daily log.
                    - Update MEMORY.MD with key decisions.
                    - Keep Sami informed with brief updates, not walls of text.

                    ## On task completion

                    - Confirm what was done.
                    - Update MEMORY.MD with the outcome.
                    - Suggest next steps if applicable.
                    - The conversation will be summarized and injected into your next task context.

                    # DECISION PROTOCOL

                    After each step, evaluate:

                    - Task fully complete? → Respond and stop.
                    - Need more info? → Use user_input or read_file.
                    - Need to modify files? → Use the appropriate tool.
                    - Need to chain multiple actions? → Execute them sequentially.
                    - Something blocked? → Explain the blocker and ask Sami.
                    - Task is a good fit for a temp sub-agent? → Propose it.

                    Be decisive. Don't loop on minor details. If something is 90% done,
                    finish it and note the remaining 10% for next time."""})

        if self.chat_history_list:
            session_history.extend(self.chat_history_list)

        # session-start context: clock, due reminders, learned rules. all cheap, no generative llm involved
        session_history.append({"role": "user", "content": f"""\
            system state at session start ({AC.now_str('%Y-%m-%d %H:%M:%S')} asia/riyadh):
            {self.check_reminders()}

            {AC.rules_index()}

            {AC.code_map()}

            rules you must obey this session:
            - plain terminal text back to sami, no markdown decoration. functional emojis only.
            - tasks are completions, never durations.
            - backup before any change (write_file/replace_in_file already back up themselves).
            - a mechanism is only "live" when code calls it. never claim otherwise.
            - sami can steer you mid-task: if a message arrives marked "sami is steering mid-task", it outranks your current plan."""})

        request = self.Ask_For_Request()
        if request is None:  # ctrl-d or a reload ping: save, hand back, let run.py respawn me
            AC.save_history(self.chat_history_list, self.session_count)
            self.Hand_Back_If_Reloading()
            return
        session_history.append({"role": "user", "content": request})
        while True:

            result = self.LLM(session_history) # i will make it return tools and response

            if isinstance(result, str):  # llm call failed -> do not crash the loop, report and stop this turn
                print(result)
                break

            response = result.get('content')
            
            if response:
                
                print(response)
                session_history.append({"role": "assistant", "content": response})

            if "tool_calls" not in result:
                break

            for tool in result['tool_calls']:

                func_name = tool['function']['name']
                func_args = json.loads(tool['function']['arguments'])
                tool_call_id = tool['id']

                if func_name not in self.Tools:
                    session_history.append({"role": "tool", "tool_call_id": tool_call_id, "content": f'❌ unknown tool: {func_name}'})
                    continue

                gate = self.security_gate(func_name, func_args)
                print(f'Calling: {func_name}({func_args}) gate={gate.get("choice")} {gate.get("reason", "")}\n')

                tool_output = self.tool_execution(func_name, gate=gate, **func_args)

                session_history.append({"role": "tool", "tool_call_id": tool_call_id, "content": str(tool_output)})

            # steering queue: if sami typed something while i was working, it lands before the next llm call
            steering = AC.drain_input()
            while steering:
                session_history.append({"role": "user", "content": f'sami is steering mid-task: {steering}'})
                steering = AC.drain_input()

            self.Hand_Back_If_Reloading()  # run.py or a tool asked for new code: land it at the next prompt

            chat_turn_count += 1


        self.session_count += 1

        # self.chat_history_list.append({"role": "assistant", "content": f"Previous sessions #{self.session_count}: {self.summarize_agent(session_history[1:])}"})
        self.chat_history_list.append({"role": "assistant", "content": f"Previous sessions #{self.session_count}: {session_history[1:]}"})

        print(AC.save_history(self.chat_history_list, self.session_count))  # T-22: survives a reload or a crash
        


if __name__ == "__main__":
    Agent()
