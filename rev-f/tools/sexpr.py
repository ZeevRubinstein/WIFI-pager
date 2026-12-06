"""Small reader/writer for the KiCad S-expression files used by this project."""
import json
import re

class Atom(str):
    pass

def parse(text):
    tokens = re.findall(r'"(?:\\.|[^"\\])*"|[()]|[^\s()]+', text)
    stack = [[]]
    for token in tokens:
        if token == '(':
            node = []
            stack[-1].append(node)
            stack.append(node)
        elif token == ')':
            if len(stack) == 1:
                raise ValueError('Unmatched closing parenthesis')
            stack.pop()
        else:
            stack[-1].append(json.loads(token) if token.startswith('"') else Atom(token))
    if len(stack) != 1 or len(stack[0]) != 1:
        raise ValueError('Unbalanced or multiple expressions')
    return stack[0][0]

def dump(node, depth=0):
    if isinstance(node, Atom):
        return str(node)
    if isinstance(node, str):
        return json.dumps(node, ensure_ascii=False)
    if isinstance(node, (int, float)):
        return f'{node:g}'
    if not any(isinstance(item, list) for item in node):
        return '(' + ' '.join(dump(item) for item in node) + ')'
    head = []
    children = []
    for item in node:
        (children if isinstance(item, list) else head).append(item)
    return '(' + ' '.join(dump(item) for item in head) + ''.join('\n'+'  '*(depth+1)+dump(item,depth+1) for item in children) + '\n'+'  '*depth+')'

def child(node, key):
    return next((item for item in node if isinstance(item,list) and item and item[0] == key), None)

def children(node, key):
    return [item for item in node if isinstance(item,list) and item and item[0] == key]

def form(name, *args):
    return [Atom(name), *args]
