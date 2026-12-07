"""Parsing and evaluation of the supported version specifier rules."""
import json
import re
from dataclasses import dataclass
from typing import Any

WS = ' \t\r\n\f\v'
VERSION = re.compile(r'''^[ \t\r\n\f\v]*v?(?:(?P<epoch>[0-9]+)!)?(?P<release>[0-9]+(?:\.[0-9]+)*)(?:[-_.]?(?P<pre_l>alpha|beta|preview|pre|rc|a|b|c)(?:[-_.]?(?P<pre_n>[0-9]+))?)?(?:(?:-(?P<post_n1>[0-9]+))|(?:[-_.]?(?P<post_l>post|rev|r)(?:[-_.]?(?P<post_n2>[0-9]+))?))?(?:[-_.]?(?P<dev_l>dev)(?:[-_.]?(?P<dev_n>[0-9]+))?)?(?:\+(?P<local>[a-z0-9]+(?:[-_.][a-z0-9]+)*))?[ \t\r\n\f\v]*$''', re.VERBOSE | re.IGNORECASE | re.ASCII)
CLAUSE = re.compile(r'^(===|~=|==|!=|<=|>=|<|>)[ \t\r\n\f\v]*(.+)$', re.ASCII | re.DOTALL)
ARBITRARY = re.compile(r'^[\x21-\x2b\x2d-\x7e]+$', re.ASCII)

@dataclass(frozen=True)
class Version:
    epoch: int
    raw_release: tuple[int, ...]
    stripped_release: tuple[int, ...]
    pre: tuple[str, int] | None
    post: int | None
    dev: int | None
    local: tuple[int | str, ...] | None

    @property
    def is_prerelease(self) -> bool:
        return self.pre is not None or self.dev is not None

    @property
    def base(self) -> tuple[int, tuple[int, ...]]:
        return self.epoch, self.stripped_release

    @property
    def public_key(self) -> tuple[Any, ...]:
        pre = (-1, '', 0) if self.pre is None and self.post is None and self.dev is not None else ((1, '', 0) if self.pre is None else (0, *self.pre))
        return (*self.base, pre, (-1, 0) if self.post is None else (0, self.post), (1, 0) if self.dev is None else (0, self.dev))

    @property
    def full_key(self) -> tuple[Any, ...]:
        local = () if self.local is None else tuple((1, x, '') if isinstance(x, int) else (0, 0, x) for x in self.local)
        return (*self.public_key, local)

    @property
    def normal(self) -> str:
        result = (decimal_text(self.epoch) + '!' if self.epoch else '') + '.'.join(map(decimal_text, self.raw_release))
        if self.pre is not None:
            result += self.pre[0] + decimal_text(self.pre[1])
        if self.post is not None:
            result += '.post' + decimal_text(self.post)
        if self.dev is not None:
            result += '.dev' + decimal_text(self.dev)
        if self.local is not None:
            result += '+' + '.'.join(decimal_text(x) if isinstance(x, int) else x for x in self.local)
        return result

def decimal_int(value: str) -> int:
    # Convert in small chunks to support components beyond Python's digit limit.
    result = 0
    for start in range(0, len(value), 9):
        chunk = value[start:start + 9]
        result = result * (10 ** len(chunk)) + int(chunk)
    return result


def decimal_text(value: int) -> str:
    if value == 0:
        return '0'
    chunks = []
    while value:
        value, remainder = divmod(value, 1000000000)
        chunks.append(remainder)
    return str(chunks[-1]) + ''.join(f'{chunk:09d}' for chunk in reversed(chunks[:-1]))


def parse_version(raw: str) -> Version | None:
    m = VERSION.fullmatch(raw)
    if not m:
        return None
    d = m.groupdict()
    release = tuple(decimal_int(x) for x in d['release'].split('.'))
    stripped = release
    while stripped and stripped[-1] == 0:
        stripped = stripped[:-1]
    pre = None
    if d['pre_l']:
        label = d['pre_l'].lower()
        label = {'alpha': 'a', 'beta': 'b', 'c': 'rc', 'pre': 'rc', 'preview': 'rc'}.get(label, label)
        pre = (label, decimal_int(d['pre_n'] or '0'))
    post = decimal_int(d['post_n1'] or d['post_n2'] or '0') if d['post_n1'] is not None or d['post_l'] else None
    dev = decimal_int(d['dev_n'] or '0') if d['dev_l'] else None
    local = tuple(decimal_int(x) if x.isdigit() else x.lower() for x in re.split('[-_.]', d['local'])) if d['local'] else None
    return Version(decimal_int(d['epoch'] or '0'), release, stripped, pre, post, dev, local)

RULES = {'===': ('match-ops', 'Arbitrary equality'), '==': ('match-ops', 'Version matching'), '!=': ('match-ops', 'Version exclusion'), '~=': ('compatible', 'Compatible release'), '<=': ('ordered-ops', 'Inclusive ordered comparison'), '>=': ('ordered-ops', 'Inclusive ordered comparison'), '<': ('ordered-ops', 'Exclusive ordered comparison'), '>': ('ordered-ops', 'Exclusive ordered comparison')}

@dataclass(frozen=True)
class Clause:
    op: str
    rhs: str
    version: Version | None
    prefix: bool = False

    def matches(self, raw: str, cand: Version | None) -> bool:
        if self.op == '===':
            return raw.translate(LOWER) == self.rhs.translate(LOWER)
        spec = self.version
        if self.op in ('==', '!='):
            if self.prefix and spec.pre is not None:
                result = (cand.epoch, cand.stripped_release, cand.pre) == (spec.epoch, spec.stripped_release, spec.pre)
            elif self.prefix:
                result = cand.epoch == spec.epoch and padded_prefix(cand.raw_release, spec.raw_release)
            else:
                result = cand.public_key == spec.public_key and (spec.local is None or cand.local == spec.local)
            return result if self.op == '==' else not result
        if self.op == '~=':
            return cand.public_key >= spec.public_key and cand.epoch == spec.epoch and padded_prefix(cand.raw_release, spec.raw_release[:-1])
        if self.op == '<=':
            return cand.public_key <= spec.public_key
        if self.op == '>=':
            return cand.public_key >= spec.public_key
        if self.op == '<':
            return cand.public_key < spec.public_key and not (spec.pre is None and spec.post is None and spec.dev is None and cand.base == spec.base and cand.is_prerelease) and not (not spec.is_prerelease and cand.dev is not None and (cand.base, cand.pre, cand.post) == (spec.base, spec.pre, spec.post))
        return cand.public_key > spec.public_key and not (spec.post is None and spec.dev is None and cand.post is not None and cand.base == spec.base and cand.pre == spec.pre)

LOWER = str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')

def padded_prefix(release: tuple[int, ...], prefix: tuple[int, ...]) -> bool:
    return (release + (0,) * max(0, len(prefix) - len(release)))[:len(prefix)] == prefix

def parse_specifier(text: str) -> tuple[list[Clause] | None, str | None]:
    clauses = []
    for part in text.split(','):
        part = part.strip(WS)
        m = CLAUSE.fullmatch(part)
        if not m:
            return None, 'Version specifiers'
        op, rhs = m.groups()
        rule = RULES[op][1]
        if op == '===':
            if not ARBITRARY.fullmatch(rhs):
                return None, rule
            clauses.append(Clause(op, rhs, None))
            continue
        prefix = rhs.endswith('.*') and op in ('==', '!=')
        if '*' in rhs and (not prefix or rhs.count('*') != 1 or not rhs[:-2] or rhs[:-2][-1] in WS):
            return None, rule
        version = parse_version(rhs[:-2] if prefix else rhs)
        if version is None or (prefix and (version.local is not None or version.post is not None or version.dev is not None)) or (op in ('~=', '<=', '>=', '<', '>') and version.local is not None) or (op == '~=' and len(version.raw_release) < 2):
            return None, rule
        clauses.append(Clause(op, rhs, version, prefix))
    return clauses, None

def evaluate(row: dict[str, Any]) -> list[tuple[str, str, str, str, str]]:
    findings = []
    def add(check: str, severity: str, expected: str, stated: str, rule: str) -> None:
        findings.append((check, severity, expected, stated, rule))
    if isinstance(row['stated'], dict):
        version = parse_version(row['candidate'])
        if version is None:
            add('invalid-version', 'error', 'valid-version', row['candidate'], 'Normalization')
        elif version.normal != row['stated']['normal']:
            add('parse-normalize', 'error', version.normal, row['stated']['normal'], 'Normalization')
        return findings
    specifier = row['specifier']
    clauses, rule = parse_specifier(specifier)
    if clauses is None:
        add('invalid-specifier', 'error', 'valid-specifier', specifier, rule)
        return findings
    arbitrary = all(c.op == '===' for c in clauses)
    candidates = [row['candidate']] if 'candidate' in row else row['candidates']
    parsed = {}
    for raw in candidates + row.get('installed', []):
        parsed[raw] = parse_version(raw)
        if not arbitrary and parsed[raw] is None:
            add('invalid-version', 'error', 'valid-version', raw, 'Normalization')
            return findings
    def matches(raw: str) -> bool:
        return all(c.matches(raw, parsed.get(raw)) for c in clauses)
    names_pre = any(c.op not in ('!=', '===') and c.version.is_prerelease for c in clauses)
    if any(c.op == '===' for c in clauses):
        add('match-ops', 'info', 'tools MAY warn on ===', specifier, 'Arbitrary equality')
    pre_prefix = next((c for c in clauses if c.prefix and c.version.pre is not None), None)
    if pre_prefix:
        add('match-ops', 'warn', 'packaging-26 rejects pre-release prefix', specifier, RULES[pre_prefix.op][1])
    if any(c.version is not None and c.version.epoch > 0 for c in clauses):
        add('ordered-ops', 'info', 'epochs discouraged (Jan 2026)', specifier, 'Version epochs')
    policy = row.get('policy', 'spec-default')
    if 'candidate' in row:
        raw = candidates[0]
        raw_match = matches(raw)
        is_pre = parsed[raw] is not None and parsed[raw].is_prerelease
        p25 = p26 = raw_match
        if policy == 'deny-pre':
            p25 = p26 = raw_match and not is_pre
        elif not arbitrary and policy == 'spec-default':
            p25 = raw_match and (not is_pre or names_pre)
        stated_by = row.get('stated_by')
        if stated_by and p25 != p26:
            add('prerelease-policy', 'warn', f'packaging-25={p25},packaging-26={p26}', f"{stated_by}={row['stated']}", 'Handling of pre-releases')
        expected = p25 if stated_by == 'packaging-25' else p26
        if expected != row['stated']:
            if is_pre and raw_match and (not arbitrary or policy == 'deny-pre'):
                check, rule = 'prerelease-policy', 'Handling of pre-releases'
            else:
                clause = next((c for c in clauses if not c.matches(raw, parsed.get(raw))), clauses[0])
                check, rule = RULES[clause.op]
            add(check, 'error', str(expected), str(row['stated']), rule)
    else:
        raw_matches = [raw for raw in candidates if matches(raw)]
        expected = raw_matches
        if policy == 'deny-pre':
            expected = [raw for raw in raw_matches if not (parsed[raw] is not None and parsed[raw].is_prerelease)]
        elif not arbitrary and policy == 'spec-default':
            installed = {parsed[raw].full_key for raw in row.get('installed', [])}
            no_final = not any(not parsed[raw].is_prerelease for raw in raw_matches)
            expected = [raw for raw in raw_matches if not parsed[raw].is_prerelease or parsed[raw].full_key in installed or names_pre or no_final]
        if expected != row['stated']:
            differing = set(expected) ^ set(row['stated'])
            pre_diff = (not arbitrary or policy == 'deny-pre') and any((parsed.get(raw) or parse_version(raw)) is not None and (parsed.get(raw) or parse_version(raw)).is_prerelease for raw in differing)
            if pre_diff:
                check, rule = 'prerelease-policy', 'Handling of pre-releases'
            else:
                raw = next((x for x in candidates + row['stated'] if x in differing), None)
                version = (parsed.get(raw) or parse_version(raw)) if raw is not None and not arbitrary else None
                clause = next((c for c in clauses if version is not None and not c.matches(raw, version)), clauses[0])
                check, rule = RULES[clause.op]
            add(check, 'error', json.dumps(expected, separators=(',', ':')), json.dumps(row['stated'], separators=(',', ':')), rule)
    return findings
