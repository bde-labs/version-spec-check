"""Command line interface."""
import json
import re
import sys
from pathlib import Path
from typing import Any
from .core import evaluate

class InputError(ValueError):
    pass

def unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError('duplicate JSON key')
        result[key] = value
    return result

def validate(data: Any) -> None:
    if not isinstance(data, dict) or set(data) != {'rows'} or not isinstance(data['rows'], list):
        raise InputError('expected an object containing only a rows list')
    ids = set()
    for row in data['rows']:
        if not isinstance(row, dict) or set(row) - {'id', 'specifier', 'candidate', 'candidates', 'installed', 'policy', 'stated', 'stated_by'}:
            raise InputError('invalid row object')
        ident = row.get('id')
        if not isinstance(ident, str) or not re.fullmatch(r'[\x21-\x7e]+', ident) or ident in ids:
            raise InputError('invalid or duplicate row id')
        ids.add(ident)
        if ('candidate' in row) == ('candidates' in row):
            raise InputError(f'row {ident} must define exactly one of candidate or candidates')
        if 'candidate' in row and not isinstance(row['candidate'], str):
            raise InputError(f'row {ident} has invalid candidate')
        if 'candidates' in row and not string_list(row['candidates']):
            raise InputError(f'row {ident} has invalid candidates')
        stated = row.get('stated')
        if isinstance(stated, dict):
            if set(stated) != {'normal'} or not isinstance(stated['normal'], str) or 'candidate' not in row or any(k in row for k in ('installed', 'policy', 'stated_by')) or ('specifier' in row and row['specifier'] != ''):
                raise InputError(f'row {ident} has invalid normalization fields')
        elif isinstance(stated, bool):
            if 'candidate' not in row or 'installed' in row or not isinstance(row.get('specifier'), str):
                raise InputError(f'row {ident} has invalid single-candidate fields')
        elif string_list(stated):
            if 'candidates' not in row or 'stated_by' in row or not isinstance(row.get('specifier'), str) or ('installed' in row and not string_list(row['installed'])):
                raise InputError(f'row {ident} has invalid candidate-list fields')
        else:
            raise InputError(f'row {ident} has invalid stated value')
        if 'policy' in row and row['policy'] not in ('spec-default', 'allow-pre', 'deny-pre'):
            raise InputError(f'row {ident} has invalid policy')
        if 'stated_by' in row and row['stated_by'] not in ('packaging-25', 'packaging-26'):
            raise InputError(f'row {ident} has invalid stated_by')

def string_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(x, str) for x in value)

def main(args: list[str]) -> int:
    if len(args) != 1 or args[0].startswith('-'):
        raise InputError('expected exactly one file path')
    path = args[0]
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=unique_pairs, parse_constant=lambda _: (_ for _ in ()).throw(InputError('invalid JSON')))
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        raise InputError('cannot read valid UTF-8 JSON') from exc
    validate(data)
    errors = False
    for row in data['rows']:
        for check, severity, expected, stated, rule in evaluate(row):
            line = f"{path} {row['id']} {check} {severity}: {expected} vs {stated} (rule: {rule})"
            print(line.encode('utf-8', errors='backslashreplace').decode('utf-8'))
            errors |= severity == 'error'
    return int(errors)

def main_cli() -> int:
    """Console-script entry point: run main() and map input errors to exit 2."""
    try:
        return main(sys.argv[1:])
    except InputError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2

if __name__ == '__main__':
    sys.exit(main_cli())
