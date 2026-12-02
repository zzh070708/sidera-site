import ast
import sys

src = open(sys.argv[1], encoding='utf-8').read()
tree = ast.parse(src)
diag = None
for node in tree.body:
    if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == 'DIAG':
        diag = ast.literal_eval(node.value)
print('LEN', len(diag))
lo = max(0, int(sys.argv[2]) - 120)
print('--- %d..%d ---' % (lo, lo + 240))
print(diag[lo:lo + 240])
open(sys.argv[1] + '.diag.js', 'w', encoding='utf-8').write('var x=' + diag + '\n')
print('WROTE js')
