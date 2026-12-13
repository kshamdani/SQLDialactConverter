"""Token-based T-SQL -> SQLite / PostgreSQL converter.

The converter never edits raw text with regular expressions. It first splits the
input into tokens (strings, comments, quoted identifiers, words, ...) so that
rewrites can never touch the inside of a string literal or a comment, and so
that function arguments can be split correctly even when they are nested.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import List, Optional, Tuple

SQLITE = "sqlite"
POSTGRES = "postgres"
SUPPORTED_DIALECTS = (SQLITE, POSTGRES)
_DIALECT_ALIASES = {
    "sqlite": SQLITE, "sqlite3": SQLITE,
    "postgres": POSTGRES, "postgresql": POSTGRES, "pg": POSTGRES,
}

# Token kinds
WS, COMMENT, STRING, QIDENT, BRACKET, WORD, NUM, PUNCT = (
    "ws", "comment", "string", "qident", "bracket", "word", "num", "punct",
)

_WORD_RE = re.compile(r"[^\W\d][\w$#@]*|[#@][\w$#@]*")
_NUM_RE = re.compile(r"(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")

_SET_OPS = {"UNION", "INTERSECT", "EXCEPT"}
_RENAMES = {"ISNULL": "COALESCE", "LEN": "LENGTH"}
_NOW_FUNCS = {"GETDATE", "SYSDATETIME", "GETUTCDATE", "SYSUTCDATETIME"}
_UTC_NOW_FUNCS = {"GETUTCDATE", "SYSUTCDATETIME"}
_TABLE_HINTS = {"NOLOCK", "READUNCOMMITTED"}
_UNSUPPORTED_FUNCS = {
    "DATEADD", "DATEDIFF", "DATEPART", "DATENAME", "CONVERT",
    "FORMAT", "STUFF", "NEWID", "EOMONTH", "DATEFROMPARTS",
}


@dataclass
class Token:
    kind: str
    text: str

    @property
    def upper(self) -> str:
        return self.text.upper()


@dataclass
class ConversionResult:
    """Converted SQL plus a list of constructs that need manual attention."""
    sql: str
    warnings: List[str] = field(default_factory=list)

    def __str__(self) -> str:
        return self.sql


# --------------------------------------------------------------------------- #
# Tokenizer
# --------------------------------------------------------------------------- #

def _is_word_char(ch: str) -> bool:
    return ch.isalnum() or ch in "_$#@"


def _scan_delimited(sql: str, start: int, close: str) -> int:
    """Return the index just past the closing delimiter (doubled = escaped)."""
    j = start + 1
    n = len(sql)
    while j < n:
        if sql[j] == close:
            if sql[j + 1:j + 2] == close:
                j += 2
                continue
            return j + 1
        j += 1
    return n  # unterminated: consume the rest


def tokenize(sql: str) -> List[Token]:
    tokens: List[Token] = []
    i, n = 0, len(sql)
    while i < n:
        c = sql[i]
        if c.isspace():
            j = i
            while j < n and sql[j].isspace():
                j += 1
            tokens.append(Token(WS, sql[i:j]))
            i = j
        elif sql.startswith("--", i):
            j = sql.find("\n", i)
            j = n if j == -1 else j
            tokens.append(Token(COMMENT, sql[i:j]))
            i = j
        elif sql.startswith("/*", i):
            depth, j = 1, i + 2  # T-SQL block comments nest
            while j < n and depth:
                if sql.startswith("/*", j):
                    depth += 1
                    j += 2
                elif sql.startswith("*/", j):
                    depth -= 1
                    j += 2
                else:
                    j += 1
            tokens.append(Token(COMMENT, sql[i:j]))
            i = j
        elif c == "'" or (c in "Nn" and sql[i + 1:i + 2] == "'"
                          and (i == 0 or not _is_word_char(sql[i - 1]))):
            start = i if c == "'" else i + 1  # drop the N'' prefix
            j = _scan_delimited(sql, start, "'")
            tokens.append(Token(STRING, sql[start:j]))
            i = j
        elif c == '"':
            j = _scan_delimited(sql, i, '"')
            tokens.append(Token(QIDENT, sql[i:j]))
            i = j
        elif c == "[":
            j = _scan_delimited(sql, i, "]")
            tokens.append(Token(BRACKET, sql[i:j]))
            i = j
        elif c.isdigit() or (c == "." and sql[i + 1:i + 2].isdigit()):
            m = _NUM_RE.match(sql, i)
            tokens.append(Token(NUM, m.group(0)))
            i = m.end()
        else:
            m = _WORD_RE.match(sql, i)
            if m:
                tokens.append(Token(WORD, m.group(0)))
                i = m.end()
            else:
                tokens.append(Token(PUNCT, c))
                i += 1
    return tokens


def _join(tokens: List[Token]) -> str:
    return "".join(t.text for t in tokens)


# --------------------------------------------------------------------------- #
# Token helpers
# --------------------------------------------------------------------------- #

def _is_punct(tok: Optional[Token], ch: str) -> bool:
    return tok is not None and tok.kind == PUNCT and tok.text == ch


def _is_word(tok: Optional[Token], *names: str) -> bool:
    return tok is not None and tok.kind == WORD and tok.upper in names


def _next_sig(tokens: List[Token], i: int) -> Optional[int]:
    j = i + 1
    while j < len(tokens) and tokens[j].kind in (WS, COMMENT):
        j += 1
    return j if j < len(tokens) else None


def _prev_sig(tokens: List[Token], i: int) -> Optional[int]:
    j = i - 1
    while j >= 0 and tokens[j].kind in (WS, COMMENT):
        j -= 1
    return j if j >= 0 else None


def _last_sig(tokens: List[Token]) -> Optional[Token]:
    idx = _prev_sig(tokens, len(tokens))
    return tokens[idx] if idx is not None else None


def _trim(tokens: List[Token]) -> List[Token]:
    s, e = 0, len(tokens)
    while s < e and tokens[s].kind == WS:
        s += 1
    while e > s and tokens[e - 1].kind == WS:
        e -= 1
    return tokens[s:e]


def _split_call(tokens: List[Token], open_idx: int) -> Tuple[Optional[int], Optional[List[List[Token]]]]:
    """Split ``( a, b, f(c, d) )`` into top-level argument token lists."""
    depth = 0
    args: List[List[Token]] = []
    cur: List[Token] = []
    for j in range(open_idx, len(tokens)):
        t = tokens[j]
        if _is_punct(t, "("):
            depth += 1
            if depth > 1:
                cur.append(t)
        elif _is_punct(t, ")"):
            depth -= 1
            if depth == 0:
                args.append(cur)
                return j, args
            cur.append(t)
        elif _is_punct(t, ",") and depth == 1:
            args.append(cur)
            cur = []
        else:
            cur.append(t)
    return None, None  # unbalanced parentheses


def _word(text: str) -> Token:
    return Token(WORD, text)


def _arg(tokens: List[Token]) -> List[Token]:
    """Trim an argument; keep a trailing ``--`` comment from swallowing what follows."""
    tokens = _trim(tokens)
    if tokens and tokens[-1].kind == COMMENT and tokens[-1].text.startswith("--"):
        tokens = tokens + [Token(WS, "\n")]
    return tokens


def _warn(warnings: List[str], message: str) -> None:
    if message not in warnings:
        warnings.append(message)


# --------------------------------------------------------------------------- #
# Rewrite passes
# --------------------------------------------------------------------------- #

def _normalize_identifiers(tokens: List[Token]) -> None:
    """[name] -> "name" (R7)."""
    for t in tokens:
        if t.kind == BRACKET:
            inner = t.text[1:-1] if t.text.endswith("]") and len(t.text) > 1 else t.text[1:]
            inner = inner.replace("]]", "]").replace('"', '""')
            t.kind, t.text = QIDENT, '"' + inner + '"'


def _strip_dbo(tokens: List[Token]) -> List[Token]:
    """dbo.table -> table (R8). Leaves db.dbo.table alone."""
    out: List[Token] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        is_dbo = (t.kind == WORD and t.text.lower() == "dbo") or \
                 (t.kind == QIDENT and t.text.lower() == '"dbo"')
        if is_dbo and _is_punct(tokens[i + 1] if i + 1 < len(tokens) else None, "."):
            if not _is_punct(_last_sig(out), "."):
                i += 2
                continue
        out.append(t)
        i += 1
    return out


def _strip_table_hints(tokens: List[Token]) -> List[Token]:
    """WITH (NOLOCK) -> (nothing) (R9)."""
    out: List[Token] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if _is_word(t, "WITH"):
            j1 = _next_sig(tokens, i)
            j2 = _next_sig(tokens, j1) if j1 is not None else None
            j3 = _next_sig(tokens, j2) if j2 is not None else None
            if (j3 is not None and _is_punct(tokens[j1], "(")
                    and _is_word(tokens[j2], *_TABLE_HINTS) and _is_punct(tokens[j3], ")")):
                while out and out[-1].kind == WS:
                    out.pop()
                i = j3 + 1
                continue
        out.append(t)
        i += 1
    return out


def _warn_string_plus(tokens: List[Token], warnings: List[str]) -> None:
    for idx, t in enumerate(tokens):
        if _is_punct(t, "+"):
            p, n = _prev_sig(tokens, idx), _next_sig(tokens, idx)
            if (p is not None and tokens[p].kind == STRING) or \
               (n is not None and tokens[n].kind == STRING):
                _warn(warnings, "'+' next to a string literal looks like string concatenation; "
                                "use '||' (or CONCAT) manually - not converted automatically")
                return


def _rewrite_functions(tokens: List[Token], dialect: str, warnings: List[str]) -> List[Token]:
    """Simple function renames: GETDATE (R2), ISNULL (R3), LEN (R4)."""
    out: List[Token] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t.kind == WORD and not _is_punct(_last_sig(out), "."):
            up = t.upper
            nxt = _next_sig(tokens, i)
            if nxt is not None and _is_punct(tokens[nxt], "("):
                if up in _NOW_FUNCS:
                    close = _next_sig(tokens, nxt)
                    if close is not None and _is_punct(tokens[close], ")"):
                        if up in _UTC_NOW_FUNCS and dialect == POSTGRES:
                            out.append(_word("(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')"))
                        else:
                            out.append(_word("CURRENT_TIMESTAMP"))
                        i = close + 1
                        continue
                elif up in _RENAMES:
                    out.append(_word(_RENAMES[up]))
                    i += 1
                    continue
                elif up in _UNSUPPORTED_FUNCS:
                    _warn(warnings, "%s() has no automatic conversion - rewrite manually" % up)
        out.append(t)
        i += 1
    return out


def _rewrite_calls(tokens: List[Token], dialect: str, warnings: List[str]) -> List[Token]:
    """Calls that need argument re-ordering or restructuring: IIF (R6), CHARINDEX (R5)."""
    out: List[Token] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t.kind == WORD and t.upper in ("IIF", "CHARINDEX") and not _is_punct(_last_sig(out), "."):
            nxt = _next_sig(tokens, i)
            if nxt is not None and _is_punct(tokens[nxt], "("):
                close, args = _split_call(tokens, nxt)
                if close is not None:
                    up = t.upper
                    if up == "IIF" and len(args) == 3:
                        c, a, b = [_arg(_rewrite_calls(x, dialect, warnings)) for x in args]
                        out += [_word("CASE WHEN ")] + c + [_word(" THEN ")] + a + \
                               [_word(" ELSE ")] + b + [_word(" END")]
                        i = close + 1
                        continue
                    if up == "CHARINDEX" and len(args) == 2:
                        sub, string = [_arg(_rewrite_calls(x, dialect, warnings)) for x in args]
                        if dialect == SQLITE:
                            out += [_word("INSTR(")] + string + [_word(", ")] + sub + [_word(")")]
                        else:
                            out += [_word("STRPOS(")] + string + [_word(", ")] + sub + [_word(")")]
                        i = close + 1
                        continue
                    _warn(warnings, "%s with %d argument(s) is not supported - left unchanged"
                          % (up, len(args)))
        out.append(t)
        i += 1
    return out


def _in_compound_before(tokens: List[Token], i: int) -> bool:
    p = _prev_sig(tokens, i)
    if p is None:
        return False
    if _is_word(tokens[p], *_SET_OPS):
        return True
    if _is_word(tokens[p], "ALL"):
        q = _prev_sig(tokens, p)
        return q is not None and _is_word(tokens[q], *_SET_OPS)
    return False


def _rewrite_top_at(tokens: List[Token], i: int, warnings: List[str]) -> None:
    """Rewrite the SELECT at index ``i`` in place: drop TOP n, append LIMIT n (R1)."""
    j = _next_sig(tokens, i)
    if j is not None and _is_word(tokens[j], "DISTINCT", "ALL"):
        j = _next_sig(tokens, j)
    if j is None or not _is_word(tokens[j], "TOP"):
        return
    top_idx = j

    k = _next_sig(tokens, top_idx)
    if k is None:
        return
    if _is_punct(tokens[k], "("):
        close, args = _split_call(tokens, k)
        if close is None or len(args) != 1:
            return
        n_expr, end_idx = _trim(args[0]), close
    elif tokens[k].kind in (NUM, WORD):
        n_expr, end_idx = [tokens[k]], k
    else:
        return
    if not n_expr:
        return

    m = _next_sig(tokens, end_idx)
    if m is not None and _is_word(tokens[m], "PERCENT"):
        _warn(warnings, "TOP ... PERCENT has no LIMIT equivalent - left unchanged")
        return
    if m is not None and _is_word(tokens[m], "WITH"):
        m2 = _next_sig(tokens, m)
        if m2 is not None and _is_word(tokens[m2], "TIES"):
            _warn(warnings, "TOP ... WITH TIES has no LIMIT equivalent - left unchanged")
            return

    if _in_compound_before(tokens, i):
        _warn(warnings, "TOP inside a UNION/INTERSECT/EXCEPT branch cannot be expressed "
                        "with a trailing LIMIT - left unchanged")
        return

    # Find where this SELECT's scope ends: ';', an unmatched ')', or end of input.
    depth, end = 0, len(tokens)
    for idx in range(end_idx + 1, len(tokens)):
        t = tokens[idx]
        if _is_punct(t, "("):
            depth += 1
        elif _is_punct(t, ")"):
            if depth == 0:
                end = idx
                break
            depth -= 1
        elif depth == 0 and _is_punct(t, ";"):
            end = idx
            break
        elif depth == 0 and _is_word(t, *_SET_OPS):
            _warn(warnings, "TOP inside a UNION/INTERSECT/EXCEPT branch cannot be expressed "
                            "with a trailing LIMIT - left unchanged")
            return

    ins = end
    while ins > end_idx + 1 and tokens[ins - 1].kind in (WS, COMMENT):
        ins -= 1
    tokens[ins:ins] = [_word(" LIMIT ")] + n_expr

    del_start, del_end = top_idx, end_idx + 1
    following = tokens[del_end] if del_end < len(tokens) else None
    if following is not None and following.kind == WS:
        if "\n" in following.text:
            if del_start > 0 and tokens[del_start - 1].kind == WS:
                del_start -= 1
        else:
            del_end += 1
    del tokens[del_start:del_end]


def _rewrite_top(tokens: List[Token], warnings: List[str]) -> None:
    # Walk right to left so edits never shift indices we have yet to visit,
    # and inner (sub)queries are finished before the outer query's scope is measured.
    for i in range(len(tokens) - 1, -1, -1):
        if _is_word(tokens[i], "SELECT"):
            _rewrite_top_at(tokens, i, warnings)


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #

def convert(sql: str, dialect: str = SQLITE) -> ConversionResult:
    """Convert T-SQL text to ``dialect`` ("sqlite" or "postgres")."""
    key = _DIALECT_ALIASES.get(dialect.lower() if isinstance(dialect, str) else dialect)
    if key is None:
        raise ValueError("Unsupported dialect %r; choose one of %s"
                         % (dialect, ", ".join(SUPPORTED_DIALECTS)))
    warnings: List[str] = []

    tokens = tokenize(sql)
    _normalize_identifiers(tokens)
    tokens = _strip_dbo(tokens)
    tokens = _strip_table_hints(tokens)
    _warn_string_plus(tokens, warnings)
    tokens = _rewrite_functions(tokens, key, warnings)
    tokens = _rewrite_calls(tokens, key, warnings)
    _rewrite_top(tokens, warnings)
    return ConversionResult(_join(tokens), warnings)


def convert_sql(sql: str, dialect: str = SQLITE) -> str:
    """Convenience wrapper returning only the converted SQL string."""
    return convert(sql, dialect).sql
