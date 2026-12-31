"""Scan an exported tree for infrastructure details that must stay out of the public mirror."""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

K_EXIT_FINDINGS = 1
K_EXIT_USAGE = 2
K_BINARY_PROBE_BYTES = 8192
K_DOTTED_QUAD = re.compile(
    r"(?<![\d.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(/\d{1,2})?(?!\.?\d)"
)
K_MAX_OCTET = 255
K_MAX_PREFIX = 32
K_PRIVATE_KEY = re.compile(r"-----BEGIN (?:(?:RSA|EC|OPENSSH|DSA|ENCRYPTED|PGP) )?PRIVATE KEY")
K_FORBIDDEN_NAMES = (
    "*.pem",
    "*.key",
    "id_rsa*",
    "id_ed25519*",
    "*.p12",
    "*.pfx",
    ".env",
    ".env.local",
    ".env.*.local",
)
K_FORBIDDEN_PATH_PARTS = frozenset({"plans", "archive", "archives"})
K_DATED_DOC_NAME = re.compile(r"\d{4}-\d{2}-\d{2}.*\.md$", re.IGNORECASE)
K_ALLOWED_NAME_SUFFIX = ".example"


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str
    excerpt: str

    def render(self) -> str:
        location = f"{self.path}:{self.line}" if self.line else self.path
        return f"{location}: {self.rule} ({self.excerpt})"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--denylist", type=Path)
    parser.add_argument("--require-denylist", action="store_true")
    options = parser.parse_args()
    terms = read_denylist(options.denylist)
    if options.require_denylist and not terms:
        print(
            "public export check: the denylist is missing or has no terms",
            file=sys.stderr,
        )
        return K_EXIT_USAGE
    findings = scan_tree(options.root.resolve(), terms)
    for finding in findings:
        print(finding.render())
    return K_EXIT_FINDINGS if findings else 0


def read_denylist(path: Path | None) -> list[str]:
    if path is None or not path.is_file():
        return []
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def scan_tree(root: Path, terms: list[str]) -> list[Finding]:
    combined = _combined_term_pattern(terms)
    folded_terms = [term.casefold() for term in terms]
    findings: list[Finding] = []
    for relative, file in _tree_files(root):
        findings.extend(_path_findings(relative, combined))
        text = _file_text(file)
        if text is None:
            continue
        if (
            K_DOTTED_QUAD.search(text) is None
            and K_PRIVATE_KEY.search(text) is None
            and not _contains_term(text, folded_terms)
        ):
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            findings.extend(_line_findings(relative, number, line, combined))
    return findings


def _tree_files(root: Path) -> Iterator[tuple[str, Path]]:
    for directory, subdirectories, names in os.walk(root):
        subdirectories[:] = sorted(name for name in subdirectories if name != ".git")
        for name in sorted(names):
            file = Path(directory) / name
            yield file.relative_to(root).as_posix(), file


def _file_text(file: Path) -> str | None:
    if file.is_symlink():
        return os.readlink(file)
    content = file.read_bytes()
    if b"\0" in content[:K_BINARY_PROBE_BYTES]:
        return None
    return content.decode("utf-8", errors="replace")


def _contains_term(text: str, folded_terms: list[str]) -> bool:
    """Cheap substring test; the slower word-boundary pattern runs only on files that pass."""
    folded = text.casefold()
    return any(term in folded for term in folded_terms)


def _term_pattern_fragment(term: str) -> str:
    leading = r"(?<![A-Za-z0-9])" if term[0].isalnum() else ""
    trailing = r"(?![A-Za-z0-9])" if term[-1].isalnum() else ""
    return leading + re.escape(term) + trailing


def _combined_term_pattern(terms: list[str]) -> re.Pattern[str] | None:
    if not terms:
        return None
    return re.compile("|".join(_term_pattern_fragment(term) for term in terms), re.IGNORECASE)


def _path_findings(relative: str, combined: re.Pattern[str] | None) -> list[Finding]:
    findings: list[Finding] = []
    parts = Path(relative).parts
    if _is_forbidden_name(parts[-1]):
        findings.append(Finding(relative, 0, "forbidden-file-name", _mask(relative)))
    if set(parts[:-1]) & K_FORBIDDEN_PATH_PARTS or K_DATED_DOC_NAME.search(parts[-1]):
        findings.append(Finding(relative, 0, "planning-or-archive-artifact", _mask(relative)))
    if combined is not None:
        match = combined.search(relative)
        if match:
            findings.append(Finding(relative, 0, "denylist-path", _mask(match.group())))
    return findings


def _is_forbidden_name(name: str) -> bool:
    if name.endswith(K_ALLOWED_NAME_SUFFIX):
        return False
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in K_FORBIDDEN_NAMES)


def _line_findings(
    relative: str, number: int, line: str, combined: re.Pattern[str] | None
) -> list[Finding]:
    findings: list[Finding] = []
    for match in K_DOTTED_QUAD.finditer(line):
        rule = _address_rule(match)
        if rule is not None:
            findings.append(Finding(relative, number, rule, _mask(match.group())))
    for match in K_PRIVATE_KEY.finditer(line):
        findings.append(Finding(relative, number, "private-key", _mask(match.group())))
    if combined is not None:
        for match in combined.finditer(line):
            findings.append(Finding(relative, number, "denylist-term", _mask(match.group())))
    return findings


def _address_rule(match: re.Match[str]) -> str | None:
    octets = [int(match.group(index)) for index in range(1, 5)]
    if any(octet > K_MAX_OCTET for octet in octets):
        return None
    if not _is_internal_address(octets[0], octets[1]):
        return None
    prefix = match.group(5)
    if prefix is None:
        return "private-ipv4"
    return "private-cidr" if int(prefix[1:]) <= K_MAX_PREFIX else None


def _is_internal_address(first: int, second: int) -> bool:
    return (
        first == 10
        or (first == 172 and 16 <= second <= 31)
        or (first == 192 and second == 168)
        or (first == 100 and 64 <= second <= 127)
        or (first == 169 and second == 254)
    )


def _mask(value: str) -> str:
    visible = min(3, len(value) // 3)
    return value[:visible] + "*" * (len(value) - visible)


if __name__ == "__main__":
    sys.exit(main())
