def resolve_packages(catalog, roots):
    names = sorted(catalog)
    best_key, best = None, None

    def visit(chosen, pending):
        nonlocal best_key, best
        while pending:
            name, lower, upper = pending[-1]
            pending = pending[:-1]
            if name in chosen:
                if not lower <= chosen[name] <= upper:
                    return
                continue
            if name not in catalog:
                return
            for item in catalog[name]:
                version = item['version']
                if lower <= version <= upper:
                    visit({**chosen, name: version}, pending + item['deps'])
            return
        key = (len(chosen), tuple(-chosen.get(name, 0) for name in names))
        if best_key is None or key < best_key:
            best_key, best = key, chosen

    visit({}, list(roots))
    return best
