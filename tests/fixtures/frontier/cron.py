"""Reference solution for the frontier cron family: month-by-month, day-by-day search."""

import calendar

LIMITS = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
DAYS = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"]


def _number(token, idx):
    up = token.upper()
    if idx == 3 and len(token) == 3 and up in MONTHS:
        return MONTHS.index(up) + 1
    if idx == 4 and len(token) == 3 and up in DAYS:
        return DAYS.index(up)
    if token == "" or any(ch not in "0123456789" for ch in token):
        raise ValueError("value")
    v = int(token)
    if not LIMITS[idx][0] <= v <= LIMITS[idx][1]:
        raise ValueError("range")
    return v


def _field(text, idx):
    lo, hi = LIMITS[idx]
    allowed = set()
    for part in text.split(","):
        step = 1
        if "/" in part:
            part, step_text = part.split("/", 1)
            if step_text == "" or any(ch not in "0123456789" for ch in step_text) or int(step_text) == 0:
                raise ValueError("step")
            step = int(step_text)
            open_end = True
        else:
            open_end = False
        if part == "*":
            first, last = lo, hi
        elif "-" in part:
            a, b = part.split("-", 1)
            first, last = _number(a, idx), _number(b, idx)
            if first > last:
                raise ValueError("order")
        else:
            first = _number(part, idx)
            last = hi if open_end else first
        v = first
        while v <= last:
            allowed.add(0 if idx == 4 and v == 7 else v)
            v += step
    return allowed


def _parse_start(start):
    if not isinstance(start, str) or len(start) != 16 or start[4] != "-" or start[7] != "-" or start[10] != " " \
            or start[13] != ":":
        raise ValueError("start")
    parts = [start[0:4], start[5:7], start[8:10], start[11:13], start[14:16]]
    if any(len(p) == 0 or any(ch not in "0123456789" for ch in p) for p in parts):
        raise ValueError("start")
    y, mo, d, h, mi = (int(p) for p in parts)
    if not (1900 <= y <= 2399 and 1 <= mo <= 12 and 1 <= d <= calendar.monthrange(y, mo)[1] and h <= 23
            and mi <= 59):
        raise ValueError("start")
    return y, mo, d, h, mi


def next_fires(expression, start, count):
    if not isinstance(expression, str):
        raise ValueError("expression")
    for ch in expression:
        if not (ch in " ,-*/0123456789" or "a" <= ch <= "z" or "A" <= ch <= "Z"):
            raise ValueError("character")
    fields = expression.split()
    if len(fields) != 5:
        raise ValueError("fields")
    sets = [_field(f, i) for i, f in enumerate(fields)]
    y0, mo0, d0, h0, mi0 = _parse_start(start)
    if type(count) is not int or not 1 <= count <= 50:
        raise ValueError("count")
    minutes, hours, doms, months, dows = sets
    dom_any, dow_any = fields[2] == "*", fields[4] == "*"
    slots = sorted(h * 60 + m for h in hours for m in minutes)
    found = []
    for year in range(y0, y0 + 9):
        for month in range(1, 13):
            if (year, month) < (y0, mo0) or month not in months:
                continue
            first_weekday, ndays = calendar.monthrange(year, month)  # Monday == 0
            for day in range(1, ndays + 1):
                if (year, month, day) < (y0, mo0, d0):
                    continue
                weekday = (first_weekday + day - 1) % 7
                cron_dow = (weekday + 1) % 7
                in_dom, in_dow = day in doms, cron_dow in dows
                if dom_any and dow_any:
                    hit = True
                elif dom_any or dow_any:
                    hit = in_dow if dom_any else in_dom
                else:
                    hit = in_dom or in_dow
                if not hit:
                    continue
                floor = h0 * 60 + mi0 if (year, month, day) == (y0, mo0, d0) else -1
                for slot in slots:
                    if slot > floor:
                        found.append(f"{year:04d}-{month:02d}-{day:02d} {slot // 60:02d}:{slot % 60:02d}")
                        if len(found) == count:
                            return found
    return found
