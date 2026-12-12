#!/usr/bin/env python3
"""Switch the existing GitHub Actions backend test job to the root uv lockfile."""
from pathlib import Path
import re

files = [*Path('.github/workflows').glob('*.yml'), *Path('.github/workflows').glob('*.yaml')]
choices = [(p, p.read_text()) for p in files if 'Install test dependencies' in p.read_text() and 'just ci' in p.read_text()]
if len(choices) != 1:
    raise SystemExit(f'Expected exactly one matching CI workflow, found {len(choices)}. No changes written.')
path, original = choices[0]
lines = original.splitlines(keepends=True)
start = next((i for i, line in enumerate(lines) if re.match(r'^\s*- name: Install test dependencies\s*$', line)), None)
if start is None:
    raise SystemExit('Installation step not found; no changes written.')
indent = len(lines[start]) - len(lines[start].lstrip(' '))
end = next((i for i in range(start + 1, len(lines)) if re.match(r'^ {' + str(indent) + r'}- name:', lines[i])), len(lines))
# Only replace installation step; do not modify neighboring jobs.
replacement = [
    ' ' * indent + '- name: Install uv\n',
    ' ' * (indent + 2) + 'uses: astral-sh/setup-uv@v6\n',
    '\n',
    ' ' * indent + '- name: Install locked root dependencies\n',
    ' ' * (indent + 2) + 'run: uv sync --frozen --python python3.13\n',
    '\n',
]
lines[start:end] = replacement
ci_steps = [i for i, line in enumerate(lines) if re.match(r'^\s*- name: Run (?:shared )?CI\s*$', line)]
if len(ci_steps) != 1:
    raise SystemExit('Could not identify one Run CI step; no changes written.')
idx = ci_steps[0]
next_idx = next((i for i in range(idx + 1, len(lines)) if re.match(r'^ {' + str(indent) + r'}- name:', lines[i])), len(lines))
positions = [i for i in range(idx + 1, next_idx) if 'just ci' in lines[i]]
if len(positions) != 1:
    raise SystemExit('Expected exactly one just ci command in Run CI step; no changes written.')
lines[positions[0]] = lines[positions[0]].replace('just ci', 'uv run --frozen just ci', 1)
path.write_text(''.join(lines))
print(f'Updated {path}; review git diff before committing.')
