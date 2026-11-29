def _pieces(word, width):
    out = []
    while len(word) > width:
        out.append(word[:width - 1] + "-")
        word = word[width - 1:]
    out.append(word)
    return out


def _paragraph(words, width):
    lines, i = [], 0
    while i < len(words):
        j, length = i + 1, len(words[i])
        while j < len(words) and length + 1 + len(words[j]) <= width:
            length += 1 + len(words[j])
            j += 1
        line = words[i:j]
        if j == len(words) or len(line) == 1:
            text = " ".join(line)
            lines.append(text + " " * (width - len(text)))
        else:
            q, r = divmod(width - sum(len(w) for w in line), len(line) - 1)
            text = ""
            for k, w in enumerate(line[:-1]):
                text += w + " " * (q + (1 if k < r else 0))
            lines.append(text + line[-1])
        i = j
    return lines


def justify(words, width):
    lines, paragraph = [], []
    for word in list(words) + [""]:
        if word == "":
            lines.extend(_paragraph(paragraph, width))
            paragraph = []
        else:
            paragraph.extend(_pieces(word, width))
    return lines
