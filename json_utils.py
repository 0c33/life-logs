import json
import re
from typing import Any, Optional, Tuple


class JsonFixer:
    """Robust JSON validator with multiple auto-fix strategies."""

    # ── Fix Strategies ───────────────────────────────────────────────

    @staticmethod
    def strip_code_blocks(text: str) -> str:
        """Remove markdown code fences (```json ... ```)."""
        text = text.strip()
        text = re.sub(r'^```(?:json)?\s*', '', text)
        text = re.sub(r'\s*```$', '', text)
        return text

    @staticmethod
    def strip_comments(text: str) -> str:
        """Remove single-line (//) and multi-line (/* */) comments."""
        # Multi-line comments
        text = re.sub(r'/\*.*?\*/', '', text, flags=re.DOTALL)
        # Single-line comments (not inside strings)
        lines = text.split('\n')
        cleaned = []
        for line in lines:
            in_string = False
            escape = False
            result = []
            i = 0
            while i < len(line):
                ch = line[i]
                if escape:
                    result.append(ch)
                    escape = False
                    i += 1
                    continue
                if ch == '\\':
                    escape = True
                    result.append(ch)
                    i += 1
                    continue
                if ch == '"':
                    in_string = not in_string
                    result.append(ch)
                    i += 1
                    continue
                if not in_string and line[i:i+2] == '//':
                    break
                result.append(ch)
                i += 1
            cleaned.append(''.join(result))
        return '\n'.join(cleaned)

    @staticmethod
    def fix_trailing_commas(text: str) -> str:
        """Remove trailing commas before } or ]."""
        return re.sub(r',\s*([}\]])', r'\1', text)

    @staticmethod
    def fix_single_quotes(text: str) -> str:
        """Convert single-quoted strings to double-quoted."""
        # Match 'key': 'value' patterns
        text = re.sub(r"(?<!['\w])'([^'\\]*(?:\\.[^'\\]*)*)'\s*:", r'"\1":', text)
        text = re.sub(r":\s*'([^'\\]*(?:\\.[^'\\]*)*)'(?!['\w])", r': "\1"', text)
        return text

    @staticmethod
    def fix_missing_commas(text: str) -> str:
        """Insert missing commas between key-value pairs or array items."""
        # Between "value" and "key" or } or ]
        text = re.sub(r'("[^"]*"|\d+|true|false|null)\s+("[^"]*")', r'\1, \2', text)
        # Between } and {
        text = re.sub(r'\}\s*\{', '}, {', text)
        # Between ] and [
        text = re.sub(r'\]\s*\[', '], [', text)
        # Between } and [
        text = re.sub(r'\}\s*\[', '}, [', text)
        # Between ] and {
        text = re.sub(r'\]\s*\{', '], {', text)
        return text

    @staticmethod
    def fix_unescaped_newlines(text: str) -> str:
        """Escape literal newlines inside string values."""
        def replace_in_string(match):
            return match.group(0).replace('\n', '\\n').replace('\r', '\\r')

        # Only fix inside quoted strings
        result = []
        i = 0
        while i < len(text):
            if text[i] == '"':
                j = i + 1
                s = '"'
                while j < len(text) and text[j] != '"':
                    if text[j] == '\\':
                        s += text[j]
                        j += 1
                        if j < len(text):
                            s += text[j]
                            j += 1
                        continue
                    s += text[j]
                    j += 1
                if j < len(text):
                    s += '"'
                    result.append(replace_in_string(type('M', (), {'group': lambda *a: s})()))
                    # Simpler: just replace newlines in the extracted string
                    fixed = s.replace('\n', '\\n').replace('\r', '\\r')
                    result.append(fixed)
                    i = j + 1
                else:
                    result.append(s)
                    i = j
            else:
                result.append(text[i])
                i += 1
        return ''.join(result)

    # ── Main Pipeline ────────────────────────────────────────────────

    @classmethod
    def validate_and_fix(cls, data: str, llm_callback=None) -> Tuple[Any, bool, str]:
        """
        Validate JSON with progressive auto-fix strategies.

        Returns:
            (parsed_object, success, error_message)
        """
        original = data
        errors = []

        # ── Step 0: Clean code blocks ──
        cleaned = cls.strip_code_blocks(original)
        if cleaned != original:
            errors.append('Stripped code blocks')

        # ── Step 1: Try parsing as-is ──
        for attempt, modifier in [
            ('original',      lambda t: t),
            ('strip_comments', cls.strip_comments),
            ('fix_trailing',  cls.fix_trailing_commas),
            ('fix_single',    cls.fix_single_quotes),
            ('fix_missing',   cls.fix_missing_commas),
            ('fix_newlines',  cls.fix_unescaped_newlines),
        ]:
            candidate = modifier(cleaned)
            try:
                return json.loads(candidate), True, '; '.join(errors) if errors else 'OK'
            except json.JSONDecodeError as e:
                errors.append(f'{attempt}: {e}')

        # ── Step 2: Combine all fixes ──
        combined = cls.fix_unescaped_newlines(
            cls.fix_missing_commas(
                cls.fix_single_quotes(
                    cls.fix_trailing_commas(
                        cls.strip_comments(cleaned)
                    )
                )
            )
        )
        try:
            return json.loads(combined), True, '; '.join(errors) + f'; combined fix applied'
        except json.JSONDecodeError as e:
            errors.append(f'combined: {e}')

        # ── Step 3: LLM Fallback ──
        if llm_callback:
            try:
                llm_result = llm_callback(original, errors)
                parsed = json.loads(llm_result)
                return parsed, True, 'LLM fallback fix'
            except Exception as llm_err:
                errors.append(f'LLM fallback failed: {llm_err}')

        # ── All strategies exhausted ──
        return None, False, '; '.join(errors)

    # ── Convenience ──────────────────────────────────────────────────

    @classmethod
    def loads(cls, data: str, llm_callback=None) -> Any:
        """Parse JSON string with auto-fix. Raises on total failure."""
        result, success, msg = cls.validate_and_fix(data, llm_callback)
        if not success:
            raise json.JSONDecodeError(f'JSON fix failed: {msg}', data, 0)
        return result

    @classmethod
    def load_file(cls, filepath: str, llm_callback=None) -> Any:
        """Read and parse a JSON file with auto-fix."""
        with open(filepath, 'r') as f:
            return cls.loads(f.read(), llm_callback)

    @classmethod
    def dumps(cls, obj: Any, indent: int = 2) -> str:
        """Safe JSON serialization with error handling."""
        try:
            return json.dumps(obj, indent=indent, ensure_ascii=False)
        except (TypeError, ValueError) as e:
            # Try serializing non-standard types
            class FallbackEncoder(json.JSONEncoder):
                def default(self, o):
                    return str(o)
            return json.dumps(obj, indent=indent, cls=FallbackEncoder, ensure_ascii=False)


def demo():
    """Quick demo of the fixer."""
    test_cases = [
        # Trailing comma
        '{"a": 1, "b": 2,}',
        # Single quotes
        "{'key': 'value', 'num': 42}",
        # Missing comma
        '{"a": 1 "b": 2}',
        # Code blocks
        '```json\n{"x": 1,}\n```',
        # Comments
        '{// comment\n"a": 1\n}',
        # Realistic LLM output with errors
        '''{
  "thought": "fixing json",
  "response": "done",
  "actions": [
    {'tool_use': {'tool_name': 'read_file'}}
  ],
}''',
    ]

    for i, tc in enumerate(test_cases, 1):
        print(f'--- Test {i} ---')
        print(f'Input:  {tc[:80]}...')
        result, ok, msg = JsonFixer.validate_and_fix(tc)
        print(f'OK: {ok} | {msg}')
        if ok:
            print(f'Output: {json.dumps(result, indent=2)[:120]}...')
        print()


if __name__ == '__main__':
    demo()
