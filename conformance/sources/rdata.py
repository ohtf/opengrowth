# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read the data frames in an R .rda file, without R. Standard library only.

Enough of R's serialization format, versions 2 and 3, for data tables:
vectors, lists, pairlists, attributes, references, and the ALTREP compact
sequences R writes for row names. Anything else, such as functions,
raises an error. Only files pinned by SHA-256 are read with it.

    frames = read_rda(path)       # {name: {column: [values]}}, from a path or the file's bytes
"""

import bz2
import gzip
import lzma
import math
import struct

NA_INTEGER = -(2**31)

# SEXP types, and the special codes of R's serialize.c.
SYMSXP, LISTSXP, CLOSXP, ENVSXP, PROMSXP, LANGSXP = 1, 2, 3, 4, 5, 6
CHARSXP, LGLSXP, INTSXP, REALSXP, CPLXSXP, STRSXP = 9, 10, 13, 14, 15, 16
DOTSXP, VECSXP, EXPRSXP = 17, 19, 20
EXTPTRSXP, WEAKREFSXP, RAWSXP, S4SXP = 22, 23, 24, 25
REFSXP, NILVALUE_SXP, GLOBALENV_SXP, UNBOUNDVALUE_SXP = 255, 254, 253, 252
MISSINGARG_SXP, BASENAMESPACE_SXP, NAMESPACESXP, PACKAGESXP = 251, 250, 249, 248
EMPTYENV_SXP, BASEENV_SXP, ATTRLANGSXP, ATTRLISTSXP, ALTREP_SXP = 242, 241, 240, 239, 238
SPECIAL_VALUES = {NILVALUE_SXP, GLOBALENV_SXP, UNBOUNDVALUE_SXP, MISSINGARG_SXP, BASENAMESPACE_SXP, EMPTYENV_SXP, BASEENV_SXP}


class Vector:
    """An R vector: its values and its attributes."""

    def __init__(self, kind, values, attributes=None):
        self.kind = kind
        self.values = values
        self.attributes = attributes or {}


class Symbol:
    def __init__(self, name):
        self.name = name


class Pairlist:
    """An R pairlist, as (tag, value) items."""

    def __init__(self, items, attributes=None):
        self.items = items
        self.attributes = attributes or {}


class Reader:
    def __init__(self, data):
        self.data = data
        self.at = 0
        self.refs = []

    def take(self, n):
        chunk = self.data[self.at : self.at + n]
        if len(chunk) != n:
            raise ValueError("truncated R data")
        self.at += n
        return chunk

    def int(self):
        return struct.unpack(">i", self.take(4))[0]

    def length(self):
        n = self.int()
        if n == -1:
            upper, lower = self.int(), self.int()
            n = (upper << 32) + lower
        return n

    def attributes(self, has_attr):
        if not has_attr:
            return {}
        found = self.item()
        if not isinstance(found, Pairlist):
            raise ValueError("attributes are not a pairlist")
        return {tag: value for tag, value in found.items}

    def item(self):
        flags = self.int()
        kind = flags & 0xFF
        has_attr, has_tag = bool(flags & (1 << 9)), bool(flags & (1 << 10))
        if kind in SPECIAL_VALUES:
            return None
        if kind == REFSXP:
            index = flags >> 8 or self.int()
            return self.refs[index - 1]
        if kind == SYMSXP:
            symbol = Symbol(self.item())
            self.refs.append(symbol)
            return symbol
        if kind in (PACKAGESXP, NAMESPACESXP):
            if self.int() != 0:
                raise ValueError("unexpected namespace information")
            names = [self.item() for _ in range(self.int())]
            self.refs.append(names)
            return names
        if kind == ENVSXP:
            self.int()
            environment = {}
            self.refs.append(environment)
            self.item(), self.item(), self.item(), self.item()
            return environment
        if kind in (LISTSXP, LANGSXP, CLOSXP, PROMSXP, DOTSXP, ATTRLISTSXP, ATTRLANGSXP):
            return self.pairlist(kind, has_attr, has_tag)
        if kind == CHARSXP:
            n = self.int()
            text = None if n == -1 else self.take(n).decode("latin-1" if flags & (1 << 14) else "utf-8")
            if has_attr:
                self.item()
            return text
        if kind in (EXTPTRSXP, WEAKREFSXP):
            # A pointer, such as data.table's self-reference: R restores it
            # empty, so only its slot in the reference table matters.
            placeholder = Vector(kind, None)
            self.refs.append(placeholder)
            if kind == EXTPTRSXP:
                self.item(), self.item()
            placeholder.attributes = self.attributes(has_attr)
            return placeholder
        if kind == ALTREP_SXP:
            info, state, attributes = self.item(), self.item(), self.item()
            vector = altrep(info, state)
            if isinstance(attributes, Pairlist):
                vector.attributes = {tag: value for tag, value in attributes.items}
            return vector
        if kind in (LGLSXP, INTSXP):
            n = self.length()
            values = list(struct.unpack(f">{n}i", self.take(4 * n)))
            values = [None if v == NA_INTEGER else v for v in values]
        elif kind == REALSXP:
            n = self.length()
            values = list(struct.unpack(f">{n}d", self.take(8 * n)))
        elif kind == CPLXSXP:
            n = self.length()
            pairs = struct.unpack(f">{2 * n}d", self.take(16 * n))
            values = [complex(pairs[i], pairs[i + 1]) for i in range(0, 2 * n, 2)]
        elif kind == STRSXP:
            values = [self.item() for _ in range(self.length())]
        elif kind in (VECSXP, EXPRSXP):
            values = [self.item() for _ in range(self.length())]
        elif kind == RAWSXP:
            values = self.take(self.length())
        elif kind == S4SXP:
            values = None
        else:
            raise ValueError(f"unsupported R object type {kind}")
        return Vector(kind, values, self.attributes(has_attr))

    def pairlist(self, kind, has_attr, has_tag):
        items, attributes = [], {}
        while True:
            if has_attr:
                found = self.item()
                if isinstance(found, Pairlist) and not attributes:
                    attributes = {tag: value for tag, value in found.items}
            tag = self.item() if has_tag else None
            value = self.item()
            items.append((tag.name if isinstance(tag, Symbol) else tag, value))
            flags = self.int()
            kind = flags & 0xFF
            if kind == NILVALUE_SXP:
                return Pairlist(items, attributes)
            if kind not in (LISTSXP, LANGSXP, ATTRLISTSXP, ATTRLANGSXP):
                self.at -= 4
                rest = self.item()
                if rest is not None:
                    items.append((None, rest))
                return Pairlist(items, attributes)
            has_attr, has_tag = bool(flags & (1 << 9)), bool(flags & (1 << 10))


def altrep(info, state):
    """The few ALTREP classes R writes for data: compact sequences and wrappers."""
    name = info.items[0][1].name if isinstance(info, Pairlist) else None
    if name in ("compact_intseq", "compact_realseq"):
        n, start, step = state.values
        values = [start + step * i for i in range(int(n))]
        if name == "compact_intseq":
            return Vector(INTSXP, [int(v) for v in values])
        return Vector(REALSXP, values)
    if name and name.startswith("wrap_") and isinstance(state, Pairlist):
        return state.items[0][1]
    raise ValueError(f"unsupported ALTREP class {name}")


def load(source):
    """Every object in an .rda file, given its path or its bytes, by name."""
    raw = source if isinstance(source, bytes) else open(source, "rb").read()
    for decompress in (gzip.decompress, bz2.decompress, lzma.decompress):
        try:
            raw = decompress(raw)
            break
        except (OSError, EOFError, ValueError, lzma.LZMAError):
            continue
    if raw[:5] not in (b"RDX2\n", b"RDX3\n") or raw[5:7] != b"X\n":
        raise ValueError(f"{'data' if isinstance(source, bytes) else source}: not an XDR .rda file")
    reader = Reader(raw)
    reader.at = 7
    version = reader.int()
    reader.int(), reader.int()
    if version == 3:
        reader.take(reader.int())
    top = reader.item()
    return {tag: value for tag, value in top.items}


def strings(vector):
    return [v.name if isinstance(v, Symbol) else v for v in vector.values] if isinstance(vector, Vector) else []


def column(vector):
    """A column's values, with factors as their level names and NA as None."""
    classes = strings(vector.attributes.get("class"))
    if "factor" in classes:
        levels = strings(vector.attributes["levels"])
        return [None if v is None else levels[v - 1] for v in vector.values]
    if vector.kind == REALSXP:
        return [None if math.isnan(v) else v for v in vector.values]
    return list(vector.values)


def read_rda(source):
    """The data frames in an .rda file, given its path or its bytes: {name: {column: [values]}}."""
    frames = {}
    for name, value in load(source).items():
        if isinstance(value, Vector) and value.kind == VECSXP and "names" in value.attributes:
            names = strings(value.attributes["names"])
            frames[name] = {n: column(v) for n, v in zip(names, value.values)}
    return frames
