def replay_ledger(balances, events):
    accounts = balances.copy()
    records = {}
    statuses = []
    for event in sorted(events, key=lambda item: (item['seq'], item['id'])):
        key = event['id']
        if key in records:
            statuses.append('duplicate')
            continue
        records[key] = None
        if event['kind'] == 'transfer':
            src, dst, amount = event['src'], event['dst'], event['amount']
            ok = src in accounts and dst in accounts and src != dst and amount > 0 and accounts[src] >= amount
            if ok:
                accounts[src] -= amount
                accounts[dst] += amount
                records[key] = [src, dst, amount, False]
        else:
            previous = records.get(event['target'])
            ok = previous is not None and not previous[3] and accounts[previous[1]] >= previous[2]
            if ok:
                src, dst, amount, _ = previous
                accounts[src] += amount
                accounts[dst] -= amount
                previous[3] = True
        statuses.append('applied' if ok else 'rejected')
    return {'balances': accounts, 'statuses': statuses}
