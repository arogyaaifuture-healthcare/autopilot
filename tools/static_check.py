"""Static checks used in CI and by hand: every internal import resolves, no undefined names, every settings.X exists."""
import ast, builtins, os, re, sys
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "api")
root = os.path.abspath(root)
mods = {}
for dp, _, fs in os.walk(os.path.join(root, "app")):
    for f in fs:
        if f.endswith(".py"):
            p = os.path.join(dp, f); name = os.path.relpath(p, root)[:-3].replace(os.sep, ".")
            if name.endswith(".__init__"): name = name[:-9]
            tree = ast.parse(open(p).read()); defs = set()
            for n in tree.body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): defs.add(n.name)
                elif isinstance(n, ast.Assign):
                    for t in n.targets:
                        if isinstance(t, ast.Name): defs.add(t.id)
                elif isinstance(n, (ast.Import, ast.ImportFrom)):
                    for a in n.names: defs.add((a.asname or a.name).split(".")[0])
            mods[name] = (p, tree, defs)
bad = 0
for name, (p, tree, defs) in mods.items():
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.level:
            base = name.split("."); pkg = base[:-n.level] if not p.endswith("__init__.py") else base[:len(base) - n.level + 1]
            target = ".".join(pkg + ([n.module] if n.module else []))
            for a in n.names:
                if target in mods and a.name not in mods[target][2] and f"{target}.{a.name}" not in mods:
                    print("UNRESOLVED", name, a.name, "from", target); bad += 1
            if n.module and target not in mods and not any(m.startswith(target + ".") for m in mods):
                print("MISSING MODULE", name, target); bad += 1
print("import check:", "OK" if not bad else f"{bad} problems")
B = set(dir(builtins)); problems = 0
def targets(n, out):
    if isinstance(n, ast.Name): out.add(n.id)
    elif isinstance(n, (ast.Tuple, ast.List)):
        for e in n.elts: targets(e, out)
    elif isinstance(n, ast.Starred): targets(n.value, out)
files = [os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs if f.endswith(".py")] + [os.path.join(root, "..", "workers", "worker.py")]
for p in files:
    tree = ast.parse(open(p).read()); names = set(B)
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): names.add(n.name)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            a = n.args
            for x in a.args + a.kwonlyargs + a.posonlyargs + ([a.vararg] if a.vararg else []) + ([a.kwarg] if a.kwarg else []): names.add(x.arg)
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names: names.add((a.asname or a.name).split(".")[0])
        if isinstance(n, ast.Assign):
            for t in n.targets: targets(t, names)
        if isinstance(n, (ast.AnnAssign, ast.AugAssign)): targets(n.target, names)
        if isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)): targets(n.target, names)
        if isinstance(n, (ast.With, ast.AsyncWith)):
            for i in n.items:
                if i.optional_vars: targets(i.optional_vars, names)
        if isinstance(n, ast.ExceptHandler) and n.name: names.add(n.name)
        if isinstance(n, ast.NamedExpr): targets(n.target, names)
        if isinstance(n, (ast.Global, ast.Nonlocal)): names.update(n.names)
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in names:
            print(os.path.relpath(p, root), n.lineno, "UNDEFINED", n.id); problems += 1
print("undefined-name scan:", "clean" if not problems else f"{problems} problems")
cfg = open(os.path.join(root, "app", "config.py")).read()
fields = set(re.findall(r"^\s{4}(\w+):", cfg, re.M))
used = set()
for p in files: used |= set(re.findall(r"settings\.(\w+)", open(p).read()))
missing = sorted(u for u in used if u not in fields)
print("settings attributes used but not defined:", missing or "none")
# model attributes referenced as Model.attr must exist
mt = ast.parse(open(os.path.join(root, "app", "models.py")).read()); cols = {}
for n in mt.body:
    if isinstance(n, ast.ClassDef):
        cols[n.name] = {t.target.id for t in n.body if isinstance(t, ast.AnnAssign) and isinstance(t.target, ast.Name)} | {"metadata", "__table__"}
badattr = 0
for p in files:
    for n in ast.walk(ast.parse(open(p).read())):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in cols and n.attr not in cols[n.value.id] and not n.attr.startswith("__"):
            print(os.path.relpath(p, root), n.lineno, f"{n.value.id}.{n.attr} is not a column"); badattr += 1
print("model column references:", "OK" if not badattr else f"{badattr} problems")
sys.exit(1 if (bad or problems or missing or badattr) else 0)
