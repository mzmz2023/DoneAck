"""Business groups and bounded local import hints, never runtime call traces."""

import posixpath
import re

JS_EXT = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte")
JS_IMPORT = re.compile(
    r"""^\s*(?:(?:import|export)\s+(?:[^;'"]*?\bfrom\s*)?|"""
    r"""(?:const|let|var)\s+[^=]+?=\s*require\(\s*)['"](\.{1,2}/[^'"]+)['"]"""
)
PY_IMPORT = re.compile(r"^\s*(?:from\s+([.\w]+)\s+import\s+([\w]+)|import\s+([.\w]+)\b)")


def group(criteria):
    """Unlabelled criteria have no implied relationship, even with identical titles."""
    groups = {}
    for item in criteria:
        name = item.get("feature")
        key = (name, None if name else item["id"])
        groups.setdefault(key, {"name": name or item["title"], "ids": []})["ids"].append(item["id"])
    return list(groups.values())


def candidates(path, lines):
    """Collect only literal single-line references. Resolve after building the safe index."""
    parent, ext = posixpath.dirname(path), posixpath.splitext(path)[1].lower()
    if ext not in JS_EXT + (".py", ".pyw"):
        return
    for number, line in enumerate(lines, 1):
        if len(line) > 1000:
            continue
        if ext in JS_EXT:
            match = JS_IMPORT.match(line)
            if match:
                yield number, posixpath.normpath(posixpath.join(parent, match[1])), "js"
        else:
            match = PY_IMPORT.match(line)
            if not match:
                continue
            spec = match[1] or match[3]
            module = spec.lstrip(".")
            level = len(spec) - len(module)
            if level and (not parent or level > parent.count("/") + 1):
                continue
            base = parent.split("/") if level else []
            if level > 1:
                base = base[:1 - level]
            suffix = module or match[2]
            if suffix and all(s.isidentifier() for s in suffix.split(".")):
                yield number, "/".join(base + suffix.split(".")), "py"


def resolve(index):
    """Never open import paths. Only expose unique, current, in-index matches."""
    paths = {r["path"] for r in index if not r["deleted"]}
    remaining = 5000
    for row in index:
        seen = set()
        for number, stem, lang in row.pop("_refs", ()):
            if not remaining:
                break
            if lang == "py":
                options = [stem + ".py", stem + "/__init__.py"]
            elif stem in paths:
                options = [stem]
            else:
                options = [stem + mid + ext for mid in ("", "/index") for ext in JS_EXT]
            found = [p for p in options if p in paths]
            if len(found) == 1 and found[0] != row["path"] and found[0] not in seen:
                seen.add(found[0])
                row.setdefault("imports", []).append({"path": found[0], "line": number})
                remaining -= 1
