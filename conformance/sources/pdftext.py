# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read the rows of the tables in a PDF, without a PDF library. Standard library only.

Enough of PDF 1.4 for a typeset journal supplement: cross-reference tables,
Flate-compressed content streams, simple fonts, and text shown with Tj and
TJ. Text is returned as it is drawn, not laid out by position: a line is
the text shown before the next move to a new line, and is split into
cells wherever the text jumps along the line, as typesetting systems draw
tables row by row. Only files pinned by SHA-256 are read with it, and a
misread shows as a difference from the table it is checked against.

    for page in pages(path, symbols={"AdvPS586B": {"2": "-"}}):
        for cells in page: ...

`symbols` maps a font, by the end of its name, to the characters its codes
draw, for symbol fonts whose codes are not the characters they show; any
other code in such a font reads as U+FFFD.
"""

import re
import zlib

WHITESPACE = b" \t\r\n\f\x00"
DELIMITERS = b"()<>[]{}/%"
NUMBER = re.compile(rb"[+-]?(\d+\.?\d*|\.\d+)")
# Glyph names that /Differences arrays give, as text.
GLYPHS = {"uniFB01": "fi", "uniFB02": "fl", "fi": "fi", "fl": "fl", "minus": "-", "endash": "-", "emdash": "-"}
# A gap in TJ wider than this many thousandths of an em starts a new cell,
# and one wider than SPACE is a space within a cell.
CELL, SPACE = 600, 150


class Name(str):
    pass


class Keyword(str):
    pass


class Ref:
    def __init__(self, number):
        self.number = number


def tokens(data, at=0):
    """The tokens of PDF syntax in `data`, from `at`, with the offset after each."""
    n = len(data)
    while at < n:
        c = data[at]
        if c in WHITESPACE:
            at += 1
        elif c == ord("%"):
            while at < n and data[at] not in b"\r\n":
                at += 1
        elif c == ord("/"):
            end = at + 1
            while end < n and data[end] not in WHITESPACE and data[end] not in DELIMITERS:
                end += 1
            name = re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m.group(1), 16)]), data[at + 1:end])
            yield Name(name.decode("latin-1")), end
            at = end
        elif c == ord("("):
            text, at = literal_string(data, at)
            yield text, at
        elif data.startswith(b"<<", at) or data.startswith(b">>", at):
            yield Keyword(data[at:at + 2].decode()), at + 2
            at += 2
        elif c == ord("<"):
            end = data.index(b">", at)
            digits = re.sub(rb"\s", b"", data[at + 1:end])
            yield bytes.fromhex((digits + b"0" * (len(digits) % 2)).decode()), end + 1
            at = end + 1
        elif c in b"[]{}":
            yield Keyword(chr(c)), at + 1
            at += 1
        else:
            number = NUMBER.match(data, at)
            if number and (number.end() == n or data[number.end()] in WHITESPACE or data[number.end()] in DELIMITERS):
                text = number.group()
                yield (float(text) if b"." in text else int(text)), number.end()
                at = number.end()
                continue
            end = at + 1
            while end < n and data[end] not in WHITESPACE and data[end] not in DELIMITERS:
                end += 1
            word = Keyword(data[at:end].decode("latin-1"))
            if word == "ID":
                # An inline image's data runs to "EI" on its own.
                image_end = re.compile(rb"\sEI(?=[\s]|$)").search(data, end + 1)
                end = image_end.end() if image_end else n
            yield word, end
            at = end


ESCAPES = {ord("n"): b"\n", ord("r"): b"\r", ord("t"): b"\t", ord("b"): b"\b", ord("f"): b"\f", ord("("): b"(", ord(")"): b")", ord("\\"): b"\\"}


def literal_string(data, at):
    """A literal string starting at the "(" at `at`, as bytes, and the offset after it."""
    out, depth, at = bytearray(), 1, at + 1
    while True:
        c = data[at]
        if c == ord("\\"):
            nxt = data[at + 1]
            if nxt in ESCAPES:
                out += ESCAPES[nxt]
                at += 2
            elif ord("0") <= nxt <= ord("7"):
                octal = re.match(rb"[0-7]{1,3}", data[at + 1:at + 4]).group()
                out.append(int(octal, 8) & 0xFF)
                at += 1 + len(octal)
            elif nxt in b"\r\n":
                at += 3 if data[at + 1:at + 3] == b"\r\n" else 2
            else:
                out.append(nxt)
                at += 2
            continue
        if c == ord("("):
            depth += 1
        elif c == ord(")"):
            depth -= 1
            if depth == 0:
                return bytes(out), at + 1
        out.append(c)
        at += 1


class Tokens:
    """Tokens from `at`, with the offset after each, any of which can be put back."""

    def __init__(self, data, at=0):
        self.iterator = tokens(data, at)
        self.back = []

    def next(self):
        return self.back.pop() if self.back else next(self.iterator)

    def push(self, item):
        self.back.append(item)


def parse(stream):
    """One object from a Tokens stream; references are resolved later."""
    token, _ = stream.next()
    if token in ("[", "<<") and isinstance(token, Keyword):
        closing, items = ("]" if token == "[" else ">>"), []
        while True:
            item = stream.next()
            if item[0] == closing and isinstance(item[0], Keyword):
                items = fold_refs(items)
                return items if closing == "]" else dict(zip(items[0::2], items[1::2]))
            stream.push(item)
            items.append(parse(stream))
    if isinstance(token, Keyword):
        return {"true": True, "false": False, "null": None}.get(token, token)
    return token


def fold_refs(items):
    """Replace each "N G R" in a list of parsed items with a Ref."""
    out = []
    for item in items:
        if item == "R" and isinstance(item, Keyword) and len(out) >= 2 and isinstance(out[-1], int) and isinstance(out[-2], int):
            out[-2:] = [Ref(out[-2])]
        else:
            out.append(item)
    return out


class Document:
    def __init__(self, data):
        self.data = data
        self.offsets = {}
        self.trailer = {}
        self.read_xref(int(re.findall(rb"startxref\s+(\d+)", data)[-1]))

    def read_xref(self, at):
        while at is not None:
            if not self.data.startswith(b"xref", at):
                raise ValueError("only cross-reference tables are supported, not streams")
            at += 4
            while True:
                header = re.compile(rb"\s*(\d+)\s+(\d+)\s*?(\r\n|\r|\n)").match(self.data, at)
                if not header:
                    break
                first, count = int(header.group(1)), int(header.group(2))
                at = header.end()
                for i in range(count):
                    entry = re.compile(rb"\s*(\d{10}) (\d{5}) ([nf])").match(self.data, at)
                    at = entry.end()
                    if entry.group(3) == b"n" and first + i not in self.offsets:
                        self.offsets[first + i] = int(entry.group(1))
            trailer = re.compile(rb"\s*trailer\s*").match(self.data, at)
            section = parse(Tokens(self.data, trailer.end()))
            for key, value in section.items():
                self.trailer.setdefault(key, value)
            at = section.get("Prev")

    def resolve(self, value):
        while isinstance(value, Ref):
            value = self.object(value.number)
        return value

    def object(self, number):
        stream = Tokens(self.data, self.offsets[number])
        heading = [stream.next()[0] for _ in range(3)]
        if not (isinstance(heading[0], int) and isinstance(heading[1], int) and heading[2] == "obj"):
            raise ValueError(f"object {number} is not where the cross-reference table says")
        value = parse(stream)
        token, at = stream.next()
        if token == "stream":
            return Stream(self, value, at)
        return value

    def pages(self, node=None, inherited=None):
        """The page dictionaries, in order, with inherited resources filled in."""
        node = self.resolve(node or self.resolve(self.trailer["Root"])["Pages"])
        resources = node.get("Resources", inherited)
        if node.get("Type") == "Page":
            return [dict(node, Resources=self.resolve(resources))]
        return [page for kid in node["Kids"] for page in self.pages(kid, resources)]


class Stream:
    def __init__(self, document, info, after_keyword):
        data = document.data
        start = after_keyword + (2 if data.startswith(b"\r\n", after_keyword) else 1)
        self.info = info
        self.raw = data[start:start + document.resolve(info["Length"])]

    def decoded(self):
        data, filters = self.raw, self.info.get("Filter", [])
        for name in filters if isinstance(filters, list) else [filters]:
            if name != "FlateDecode":
                raise ValueError(f"unsupported stream filter {name}")
            data = zlib.decompress(data)
        return data


class Font:
    def __init__(self, document, info, symbols):
        info = document.resolve(info)
        self.name = str(info.get("BaseFont", ""))
        self.symbols = next((table for suffix, table in symbols.items() if self.name.endswith(suffix)), None)
        self.differences = {}
        encoding = document.resolve(info.get("Encoding"))
        if isinstance(encoding, dict):
            code = 0
            for item in document.resolve(encoding.get("Differences", [])):
                if isinstance(item, int):
                    code = item
                else:
                    self.differences[code] = GLYPHS.get(item, "\ufffd")
                    code += 1

    def text(self, raw):
        if self.symbols is not None:
            return "".join(self.symbols.get(chr(b), "\ufffd") for b in raw)
        return "".join(self.differences.get(b) or bytes([b]).decode("cp1252", errors="replace") for b in raw)


class Page:
    """The lines of one page: each a list of cells, in the order drawn."""

    def __init__(self, document, page, symbols):
        resources = page.get("Resources") or {}
        fonts = document.resolve(resources.get("Font", {}))
        self.fonts = {name: Font(document, info, symbols) for name, info in fonts.items()}
        contents = document.resolve(page.get("Contents"))
        parts = contents if isinstance(contents, list) else [contents] if contents else []
        content = b"\n".join(document.resolve(part).decoded() for part in parts)
        self.lines, self.cells, self.cell = [], [], ""
        self.run(content)

    def end_cell(self, line_ends=False):
        # A sign drawn on its own, as a symbol font's minus often is, stays
        # with the number that follows it.
        if self.cell.strip() in ("-", "+") and not line_ends:
            return
        if self.cell.strip():
            self.cells.append(self.cell.strip())
        self.cell = ""

    def end_line(self):
        self.end_cell(line_ends=True)
        if self.cells:
            self.lines.append(self.cells)
        self.cells = []

    def run(self, content):
        font, size, leading = None, 1.0, 0.0
        line = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
        y = None

        def move_to(matrix):
            nonlocal line, y
            line = matrix
            if y is None or abs(matrix[5] - y) > 0.1 * size * abs(matrix[3] or 1):
                self.end_line()
            else:
                self.end_cell()
            y = matrix[5]

        def move_by(tx, ty):
            a, b, c, d, e, f = line
            move_to([a, b, c, d, e + tx * a + ty * c, f + tx * b + ty * d])

        operands = []
        stream = Tokens(content)
        while True:
            try:
                token, at = stream.next()
            except StopIteration:
                break
            if token in ("[", "<<") and isinstance(token, Keyword):
                stream.push((token, at))
                operands.append(parse(stream))
                continue
            if not isinstance(token, Keyword):
                operands.append(token)
                continue
            op = token
            if op in ("BT", "ET"):
                self.end_line()
                y = None
                line = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
            elif op == "Tf":
                font, size = self.fonts.get(operands[0]), float(operands[1])
            elif op == "TL":
                leading = float(operands[0])
            elif op == "Tm":
                move_to([float(v) for v in operands[:6]])
            elif op == "Td":
                move_by(float(operands[0]), float(operands[1]))
            elif op == "TD":
                leading = -float(operands[1])
                move_by(float(operands[0]), float(operands[1]))
            elif op == "T*":
                move_by(0.0, -leading)
            elif op in ("Tj", "'", '"', "TJ"):
                if op in ("'", '"'):
                    move_by(0.0, -leading)
                shown = operands[-1]
                for item in shown if isinstance(shown, list) else [shown]:
                    if isinstance(item, bytes):
                        self.cell += font.text(item) if font else item.decode("latin-1")
                    elif -item > CELL:
                        self.end_cell()
                    elif -item > SPACE:
                        self.cell += " "
            operands = []
        self.end_line()


def pages(path, symbols=None):
    """Each page's lines, each a list of its cells' text, as drawn."""
    document = Document(path.read_bytes())
    return [Page(document, page, symbols or {}).lines for page in document.pages()]
