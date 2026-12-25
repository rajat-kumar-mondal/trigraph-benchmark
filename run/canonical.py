# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""Canonical form and hash of a SPARQL JSON result, so answers of different stores can be compared in full.

canonical(body_bytes) -> {"rows", "sha256", "first_row", "vars", "blank_nodes"}

Rules (PROTOCOL.md section 5):
- Variables in sorted order; one line per solution, terms joined by a tab; an unbound variable is empty.
- IRI: <value>.
- Blank node: _: (labels are not compared; their number is reported as blank_nodes).
- Literal with a language: "value"@lang, the tag in lower case.
- Literal without datatype, or xsd:string: "value" (RDF 1.1 makes them the same).
- Numeric datatypes: the number is written in one form (integers as integers, other numbers with 12 significant
  digits), the datatype is kept. So "07"^^xsd:int and "7"^^xsd:int are the same, and 2.5 and 2.50 are the same.
- Lines are sorted before hashing, so the order of solutions does not matter. ORDER BY results are compared as sets.
- An ASK result is one line, true or false.
- sha256_values is a second hash in which every numeric datatype is written as one ("8"^^xsd:int and
  "8"^^xsd:integer are the same). A store whose sha256 differs from the majority but whose sha256_values matches it
  gave the same values with another datatype (QLever types COUNT as xsd:int, the standard says xsd:integer).
"""

import hashlib
import json

XSD = "http://www.w3.org/2001/XMLSchema#"
INTEGERS = {XSD + t for t in ("integer", "int", "long", "short", "byte", "nonNegativeInteger", "nonPositiveInteger",
                              "positiveInteger", "negativeInteger", "unsignedLong", "unsignedInt", "unsignedShort",
                              "unsignedByte")}
DECIMALS = {XSD + t for t in ("decimal", "float", "double")}


def _quote(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t") + '"'


def _number(value, datatype):
    try:
        if datatype in INTEGERS:
            return str(int(value.strip()))
        return format(float(value.strip()), ".12g")
    except ValueError:
        return value


def term(b, merge_numbers=False):
    """The canonical text of one binding. merge_numbers=True writes every numeric datatype as one, for the value hash."""
    if b is None:
        return ""
    kind = b.get("type")
    value = b.get("value", "")
    if kind == "uri":
        return "<" + value + ">"
    if kind == "bnode":
        return "_:"
    if kind in ("literal", "typed-literal"):
        lang = b.get("xml:lang") or b.get("lang")
        if lang:
            return _quote(value) + "@" + lang.lower()
        dt = b.get("datatype")
        if not dt or dt == XSD + "string":
            return _quote(value)
        if dt in INTEGERS or dt in DECIMALS:
            value = _number(value, dt)
            if merge_numbers:
                return _quote(format(float(value), ".12g") if value.lstrip("-").replace(".", "", 1).isdigit() else value) + "^^number"
        return _quote(value) + "^^<" + dt + ">"
    if kind == "triple":                                  # RDF-star, not used by the queries
        return "<<" + json.dumps(value, sort_keys=True) + ">>"
    return kind + ":" + value


def canonical(body):
    doc = json.loads(body)
    if "boolean" in doc:
        line = "true" if doc["boolean"] else "false"
        h = hashlib.sha256(line.encode()).hexdigest()
        return {"rows": 1, "sha256": h, "sha256_values": h, "first_row": line, "vars": [], "blank_nodes": 0}
    variables = sorted(doc.get("head", {}).get("vars", []))
    bindings = doc.get("results", {}).get("bindings", [])
    lines, values = [], []
    blanks = 0
    for sol in bindings:
        terms = [term(sol.get(v)) for v in variables]
        blanks += sum(1 for t in terms if t == "_:")
        lines.append("\t".join(terms))
        values.append("\t".join(term(sol.get(v), True) for v in variables))
    first = lines[0][:300] if lines else ""
    return {"rows": len(lines), "sha256": _digest(lines), "sha256_values": _digest(values), "first_row": first,
            "vars": variables, "blank_nodes": blanks}


def _digest(lines):
    lines.sort()
    h = hashlib.sha256()
    for line in lines:
        h.update(line.encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()
