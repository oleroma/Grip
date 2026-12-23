"""Syntax of the override table's text fields: a value field ('15\\B\\*|x_*') read into a value and its naming
templates and written back, a block naming field ('\\C\\2|B'), and the naming of new values (ARCHITECTURE.md,
Expression Fields). Text only: the property callbacks that use it are in props."""
import math
import re

from .common import MAX_SWEEP_STEPS
from .naming import SCOPE_KINDS, VALUE_SLOT, value_parts

# --- Value fields ----------------------------------------------------------------------------------------------------
# The override table edits a value and its naming in one text field (BatchSTLValue.expr): the value, then its folders
# after '\' (or '/'), then its filename tokens after '|'. In the names '*' is the place of the value (VALUE_SLOT):
#   15            the value only
#   15\*          a folder per value: 15/                  15|*         a filename token per value: Box_15
#   15\big        folder big (the name replaces the value)  15|big       token big
#   15\*_mm       one folder joining value and text         15|*_mm      token 15_mm
#   15\B\*        folder B, then a folder per value         15|B_*       token B, then the value: Box_B_15
#   15\*|*        folder and token                          15\big|*     folder big, token 15
#   0:1:5\*  {a, b}|*  *\*   sweeps: numbers start:step:count, strings {a, b}, menus and booleans *
# - Nothing is guessed: the value is only ever what stands before the first mark, and every name is typed text apart
#   from its '*'. A name that exists upstream merges into that folder / token (B in 15\B\*, big in 15\big).
# - Without a value before the marks ('\big') the field keeps the value it holds.
# - A folder section that is empty or ends in its separator goes on with the value: 15\ = 15\*, 15\B\ = 15\B\*. So
#   does an empty filename section: 15| = 15|*. '_' is plain text everywhere.
# - Double quotes make a text value or menu item literal when it holds a mark, a quote or edge spaces, or would read as
#   a sweep: "a/b"\*, "{x}". A quote inside quotes is written twice. Names never need quotes: a file name cannot hold
#   any character with a meaning here. A space inside a name becomes '_', as in the files.
# - Spaces around the parts do not matter. The field shows one after the value: 15 \*|*.
# Node group and node blocks use the sections without a value (BatchSTLNodeGroup.naming): \C\2|B.
DIR_MARKS, TAG_MARK = "\\/", "|"
MARKS = DIR_MARKS + TAG_MARK

def lex_expr(text):
    """[(char, quoted, position in text)] of a field. '""' inside quotes is a quote; a quote left open runs to the end."""
    chars, quoted, i = [], False, 0
    while i < len(text):
        c = text[i]
        if c == '"':
            if quoted and text[i + 1:i + 2] == '"':
                chars.append(('"', True, i))
                i += 1
            else: quoted = not quoted
        else: chars.append((c, quoted, i))
        i += 1
    return chars

def bare(ch, marks): return not ch[1] and ch[0] in marks
def is_space(ch): return not ch[1] and ch[0].isspace()

def expr_strip(chars):
    """Lexed chars without the unquoted spaces at their edges."""
    start, end = 0, len(chars)
    while start < end and is_space(chars[start]): start += 1
    while end > start and is_space(chars[end - 1]): end -= 1
    return chars[start:end]

def expr_text(chars): return "".join(ch[0] for ch in chars)

def _value_end(chars):
    """Index where the value part of a field ends: at its first mark, or after the '}' of a string sweep, whose strings
    may hold marks ('{a/b, c}|*')."""
    n = len(chars)
    first = next((k for k in range(n) if not is_space(chars[k])), n)
    if first < n and bare(chars[first], "{"):
        close = next((k + 1 for k in range(first, n) if bare(chars[k], "}")), None)
        if close is not None:
            rest = expr_strip(chars[close:])
            if not rest or bare(rest[0], MARKS): return close
    return next((k for k in range(n) if bare(chars[k], MARKS)), n)

def split_field(chars, has_value=True):
    """(value chars, [(kind, chars, mark index)]) of a lexed field: its value part, then each section with its text (edge
    spaces stripped) and the index of its mark in `chars`. In a block field (`has_value` False) text before the first
    mark is a folder section (mark index None). Raises ValueError for a section given twice."""
    k, n = _value_end(chars) if has_value else 0, len(chars)
    value, sections = expr_strip(chars[:k]), []
    while k < n and is_space(chars[k]): k += 1
    while k < n:
        kind = "tag" if bare(chars[k], TAG_MARK) else "dir"
        start = k if bare(chars[k], MARKS) else None
        body = k if start is None else k + 1
        # A folder section goes on to the '|', a filename section to the next '\' ('/' separates its tokens)
        end = TAG_MARK if kind == "dir" else MARKS.replace("/", "")
        k = next((j for j in range(body, n) if bare(chars[j], end)), n)
        if any(s[0] == kind for s in sections): raise ValueError("a section is given twice")
        sections.append((kind, expr_strip(chars[body:k]), start))
    return value, sections

_NAME_ERRORS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

def split_names(chars, seps):
    """[lexed name] of a section's text between bare `seps`, without edge spaces; empty names are left out."""
    names, s = [], 0
    for k in range(len(chars) + 1):
        if k == len(chars) or bare(chars[k], seps):
            name = expr_strip(chars[s:k])
            if name: names.append(name)
            s = k + 1
    return names

def _name_text(chars, slots=False):
    """Text of a typed name, a space written as '_'. A name is a file name: none of <>:"/\\|?*, except a bare '*' for
    the value with `slots`."""
    for ch in chars:
        if _NAME_ERRORS.search(ch[0]) and not (slots and bare(ch, VALUE_SLOT)): raise ValueError(f"a name cannot hold {ch[0]!r}")
    return expr_text(chars).replace(" ", "_")

def is_open(kind, chars):
    """Whether a value field's section goes on with the value: an empty one, or folders ending in their separator."""
    return not chars or (kind == "dir" and bare(chars[-1], DIR_MARKS))

def section_template(kind, chars):
    """Template (see VALUE_SLOT) of a value field's section. ValueError for a name that cannot be a file name."""
    names = [_name_text(nm, slots=True) for nm in split_names(chars, DIR_MARKS if kind == "dir" else "/")]
    return "/".join(names + [VALUE_SLOT] if is_open(kind, chars) or not names else names)

# What a socket can hold: 32-bit integers and floats
INT_RANGE = (-2**31, 2**31 - 1)
FLOAT_MAX = (2 - 2**-23) * 2.0**127

def check_number(value, override_type):
    """ValueError for a number a socket cannot hold: outside its 32 bits, or nan and inf, which give no usable geometry.
    No file should be named after them."""
    low, high = (-FLOAT_MAX, FLOAT_MAX) if override_type == 'FLOAT' else INT_RANGE
    if not low <= value <= high: raise ValueError(f"{value} is out of range")
    return value

def parse_number(text, override_type):
    """The number in a FLOAT / INT field. ValueError for other text and for numbers a socket cannot hold (check_number)."""
    return check_number(float(text) if override_type == 'FLOAT' else int(text), override_type)

def sweep_numbers(start, step, count, override_type):
    """The values of a number sweep start:step:count (floats rounded to 8 decimals, `+ 0.0` turns -0.0 into 0.0)."""
    if override_type == 'FLOAT': return [round(start + i * step, 8) + 0.0 for i in range(count)]
    return [int(start + i * step) for i in range(count)]

def string_sweep_values(sweep_range):
    """The strings of a string sweep '{a, b}' (the text inside the braces), blanks left out."""
    return [s.strip() for s in sweep_range.split(",") if s.strip()]

def steps_differ(values):
    """Whether every step of a sweep is a different, finite value. A step of 0 (or one lost in the rounding) repeats
    the start, and every repeat would write the same files again."""
    return len(set(values)) == len(values) and all(math.isfinite(v) for v in values if isinstance(v, float))

def number_sweep_values(start, step, count, override_type):
    """The values of the number sweep with the texts start:step:count. ValueError when they are not valid: numbers (see
    parse_number), a count from 1 to MAX_SWEEP_STEPS, and values that all fit the socket and differ (steps_differ)."""
    count = int(count)
    if not 1 <= count <= MAX_SWEEP_STEPS: raise ValueError(f"a sweep has 1 to {MAX_SWEEP_STEPS} steps")
    values = sweep_numbers(parse_number(start, override_type), parse_number(step, override_type), count, override_type)
    for value in values: check_number(value, override_type)
    if not steps_differ(values): raise ValueError("every step of a sweep must be a different finite value")
    return values

def read_expr_value(chars, override_type, items=None):
    """{property: value} the value text (lexed chars) sets on a BatchSTLValue. Raises ValueError when it does not fit
    the input type. `items` are the menu items, when they are known (a menu value is then one of them)."""
    text = expr_text(chars)
    if not text: raise ValueError("no value")
    if override_type in ('FLOAT', 'INT'):
        if "_" in text: raise ValueError("a number holds no '_'")  # int() and float() would accept '1_0'
        if ":" in text:
            pieces = [p.strip() for p in text.split(":")]
            if len(pieces) != 3: raise ValueError("a number sweep is start:step:count")
            number_sweep_values(*pieces, override_type)
            return {"use_sweep": True, "sweep_start": pieces[0], "sweep_step": pieces[1], "sweep_count": pieces[2]}
        parse_number(text, override_type)
        return {"use_sweep": False, "value_string": text}
    if override_type == 'STRING':
        if len(chars) > 1 and bare(chars[0], "{") and bare(chars[-1], "}"):
            inner = expr_text(chars[1:-1])
            strings = string_sweep_values(inner)
            if not strings: raise ValueError("an empty list")
            if not steps_differ(strings): raise ValueError("a list holds a string twice")
            return {"use_sweep": True, "sweep_range": inner}
        return {"use_sweep": False, "value_string": text}
    if override_type in ('BOOLEAN', 'MENU'):
        if len(chars) == 1 and bare(chars[0], "*"): return {"use_sweep": True}
        if override_type == 'BOOLEAN': items = ['True', 'False']
        if items:
            match = text if text in items else next((i for i in items if i.lower() == text.lower()), None)
            if match is None: raise ValueError(f"'{text}' is not an item")
            text = match
        return {"use_sweep": False, "value_menu": text}
    raise ValueError("unsupported socket type")

def same_value(override_type, a, b):
    if override_type in ('FLOAT', 'INT'):
        try: return float(a) == float(b)
        except ValueError: pass
    return a == b

def same_fields(override_type, a, b):
    """Whether two values in read_expr_value's form are the same value."""
    if a["use_sweep"] != b["use_sweep"]: return False
    if a["use_sweep"]:
        if override_type in ('FLOAT', 'INT'): return all(same_value(override_type, a[k], b[k]) for k in ("sweep_start", "sweep_step", "sweep_count"))
        if override_type == 'STRING': return [s.strip() for s in a["sweep_range"].split(",")] == [s.strip() for s in b["sweep_range"].split(",")]
        return True
    if override_type in ('BOOLEAN', 'MENU'): return a["value_menu"].lower() == b["value_menu"].lower()
    return same_value(override_type, a["value_string"], b["value_string"])

def value_fields(val, override_type):
    """A stored value in read_expr_value's form, or None when it is blank."""
    if val.use_sweep:
        if override_type in ('FLOAT', 'INT'): return {"use_sweep": True, "sweep_start": val.sweep_start, "sweep_step": val.sweep_step, "sweep_count": val.sweep_count}
        if override_type == 'STRING': return {"use_sweep": True, "sweep_range": val.sweep_range}
        return {"use_sweep": True}
    prop = "value_menu" if override_type in ('BOOLEAN', 'MENU') else "value_string"
    text = getattr(val, prop)
    return {"use_sweep": False, prop: text} if text else None

def fields_text(fields, override_type):
    """A value (read_expr_value's form) as written in a field, without quotes."""
    if fields["use_sweep"]:
        if override_type in ('FLOAT', 'INT'): return f"{fields['sweep_start']}:{fields['sweep_step']}:{fields['sweep_count']}"
        if override_type == 'STRING': return "{" + fields["sweep_range"].strip() + "}"
        return "*"
    return fields.get("value_menu", fields.get("value_string", ""))

def parse_value_field(text, override_type, items=None, stored=None):
    """(fields, {kind: template or None}) of a value field (see the comment above lex_expr): the value in
    read_expr_value's form, and its folder / tag templates (None: no section). `stored` is the value the field holds
    (value_fields), kept when none is written. Raises ValueError for text that does not fit the input, a name that
    cannot be a file name, a section given twice, or no value at all."""
    value, sections = split_field(lex_expr(text))
    fields = read_expr_value(value, override_type, items) if value else stored
    if fields is None: raise ValueError("no value")
    templates = dict.fromkeys(SCOPE_KINDS)
    for kind, chars, _start in sections: templates[kind] = section_template(kind, chars)
    return fields, templates

def _quote(text):
    return '"' + text.replace('"', '""') + '"'

def _value_text(fields, override_type):
    """A value as written before the sections: quoted when it would not read back (see the comment above lex_expr)."""
    text = fields_text(fields, override_type)
    if override_type in ('FLOAT', 'INT'): return text
    if fields["use_sweep"]: return "{" + _quote(text[1:-1]) + "}" if override_type == 'STRING' and any(c in text[1:-1] for c in '"}') else text
    if text != text.strip() or text[:1] == "{" or any(c in text for c in MARKS + '"') or (text == "*" and override_type != 'STRING'): return _quote(text)
    return text

def compose_value_field(fields, templates, override_type):
    """Text of a value field (see the comment above lex_expr), which parse_value_field reads back as the same value and
    templates, with a space between the value and its names. `fields` None is a blank value."""
    out = _value_text(fields, override_type) if fields else ""
    d, t = templates.get("dir"), templates.get("tag")
    if out and (d is not None or t is not None): out += " "
    # '.' is a folder that gives no name, unlike an empty section
    if d is not None: out += "\\" + ("\\".join(n for n in (d or VALUE_SLOT).split("/") if n) or ".")
    if t is not None: out += TAG_MARK + (t or VALUE_SLOT).replace("\\", "/")
    return out

def value_specs(val):
    """{kind: template or None} of a value's folder and tag naming (None: turned off), see VALUE_SLOT."""
    return {"dir": (val.dir_tag or VALUE_SLOT) if val.use_dir else None, "tag": (val.tag or VALUE_SLOT) if val.use_tag else None}

def value_expr(val, override_type):
    return compose_value_field(value_fields(val, override_type), value_specs(val), override_type)

# --- Block naming ----------------------------------------------------------------------------------------------------
# A node group / node row has one naming field with the sections of a value field and no value: '\C\2' folders C/2,
# '|B' token B, '\C\2|B' both. Text without a mark is a folder ('C/2').

def parse_block_naming(text):
    """(sub_path, tag) of a block naming field. Raises ValueError for a name that cannot be a file name or a section
    given twice."""
    names = {"dir": "", "tag": ""}
    for kind, chars, _start in split_field(lex_expr(text), has_value=False)[1]:
        names[kind] = "/".join(_name_text(nm) for nm in split_names(chars, DIR_MARKS))
    return names["dir"], names["tag"].strip("_")

def compose_block_naming(sub_path, tag):
    """Text of a block naming field."""
    return "".join("\\" + n for n in re.split(r"[\\/]", sub_path) if n) + (TAG_MARK + tag if tag else "")

# --- New values ------------------------------------------------------------------------------------------------------
# A new input starts with a plain value ('15'): one value applies to every export and needs no folder or token. Once
# the input permutes (a second value, or a sweep), values without naming would all write the same file, so they get
# a folder per value ('15\*', '16\*') or the naming the input already uses ('15|*' gives '16|*').
FOLDER_PER_VALUE = {"dir": VALUE_SLOT, "tag": None}

def set_value_specs(val, specs):
    """Write a value's folder and tag naming ({kind: template or None}, see value_specs)."""
    val.use_dir, val.dir_tag = specs["dir"] is not None, specs["dir"] or ""
    val.use_tag, val.tag = specs["tag"] is not None, specs["tag"] or ""

def has_naming(val): return val.use_dir or val.use_tag

def names_each_value(val):
    """True when the value's naming gives each value its own folder or token ('15\\*', '15\\B\\*', '15|x_*'); a typed
    name alone ('15\\big') or no naming gives every value the same path."""
    return any(names for _anchors, names in value_parts(val, "x").values())

def add_value(values):
    """A new plain value of an input."""
    val = values.add()
    val.use_dir = False  # the RNA default stays True: .blend files and older presets do not store unedited fields
    return val

def name_permutations(values, idx):
    """Name values[idx], a value that just made its input permute (added next to other values, or turned into a sweep).
    While every value is plain, all of them get a folder per value. Otherwise a plain values[idx] takes the naming of
    the last other value that names each value, else a folder per value; naming already set is kept."""
    if not any(has_naming(v) for v in values):
        for v in values: set_value_specs(v, FOLDER_PER_VALUE)
        return
    if has_naming(values[idx]): return
    template = next((v for i, v in reversed(list(enumerate(values))) if i != idx and names_each_value(v)), None)
    set_value_specs(values[idx], value_specs(template) if template else FOLDER_PER_VALUE)
