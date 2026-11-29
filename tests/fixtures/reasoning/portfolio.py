def choose_projects(projects, budget):
    n = len(projects)
    position = {p['id']: i for i, p in enumerate(projects)}
    requires = [sum(1 << position[x] for x in set(p['requires'])) for p in projects]
    conflicts = [sum(1 << position[x] for x in set(p['conflicts'])) for p in projects]
    best = (0, 0, ())
    answer = {'ids': [], 'cost': 0, 'value': 0}
    upper = [0] * (n + 1)
    for i in range(n - 1, -1, -1):
        upper[i] = upper[i + 1] + max(0, projects[i]['value'])

    def visit(index, mask, cost, value):
        nonlocal best, answer
        if cost > budget or value + upper[index] < -best[0]:
            return
        if index == n:
            ids = []
            for i in range(n):
                if mask & (1 << i):
                    if requires[i] & mask != requires[i] or conflicts[i] & mask:
                        return
                    ids.append(projects[i]['id'])
            ids.sort()
            key = (-value, cost, tuple(ids))
            if key < best:
                best = key
                answer = {'ids': ids, 'cost': cost, 'value': value}
            return
        project = projects[index]
        visit(index + 1, mask | (1 << index), cost + project['cost'], value + project['value'])
        visit(index + 1, mask, cost, value)

    visit(0, 0, 0, 0)
    return answer
