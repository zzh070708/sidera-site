import ast
import sys

src = open(sys.argv[1], encoding='utf-8').read()
for node in ast.parse(src).body:
    if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == sys.argv[2]:
        s = ast.literal_eval(node.value)
        break
else:
    raise SystemExit('not found ' + sys.argv[2])

depth = {'(': 0, '[': 0, '{': 0}
pairs = {')': '(', ']': '[', '}': '{'}
in_str = None
i = 0
for i, ch in enumerate(s):
    if in_str:
        if ch == '\\':
            i += 0
        elif ch == in_str:
            in_str = None
        continue
    if ch in '"\'':
        in_str = ch
        continue
    if ch in '([{':
        depth[ch] += 1
    elif ch in ')]}':
        op = pairs[ch]
        if depth[op] == 0:
            print('EXTRA %s at %s :: %s' % (ch, i, s[max(0, i - 90):i + 30]))
            break
        depth[op] -= 1
print('final depth', depth, 'len', len(s))
