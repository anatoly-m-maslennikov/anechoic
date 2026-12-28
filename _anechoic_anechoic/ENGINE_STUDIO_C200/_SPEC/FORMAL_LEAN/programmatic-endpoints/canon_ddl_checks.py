"""Emit Lean guards that bind regular Canon owner rosters to Active DDL."""

from pathlib import Path
import json
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'policy-library'))
from studio_atoms import by_id

ROSTERS = (
    (213, 'model', [5884, 5885, 5905, 5906, 5907], [5919, 5920, 5921]),
    (214, 'structure', [5886, 5887, 5888, 5908, 5909, 5910], [5922, 5923]),
    (215, 'formalSpec', [5889, 5911, 5912, 5913], [5918]),
)


def selected_object(path, owner, kind):
    text = path.read_text(encoding='utf-8')
    header = text.split('---\n', 2)[1]
    declared = re.search(r'^container:\n  component: (C\d+)$', header, re.M)
    identity = re.search(r'SchemaIdentity := ⟨"(C\d+)", "(canon\.[a-z_]+)"⟩', text)
    tail = r' \(' if kind == 'table' else r' AS\b'
    _, _, body = text.partition('\n## Formal DDL\n')
    target = re.match(rf'\s*```sql\nCREATE {kind.upper()} IF NOT EXISTS (canon\.[a-z_]+){tail}', body)
    if (not declared or not identity or not target or declared[1] != f'C{owner}'
            or identity.groups() != (f'C{owner}', target[1]) or '\n  status: active\n' not in header
            or f'\n  template: {kind}_ddl\n' not in header):
        raise ValueError(f'{path}: compilation requires an Active, exact-owner {kind} declaration')
    return target[1]


def main():
    project = Path(sys.argv[1])
    numbers = [number for _, _, tables, views in ROSTERS for number in (*tables, *views)]
    paths = dict(zip(numbers, by_id(project, [f'AN-S-{number}' for number in numbers]), strict=True))
    print('import OwnedSchemaAdmission\nopen Anechoic.Programmatic.Endpoint.CanonOwnedTables')
    print('open Anechoic.SchemaInstallation.Owned\nopen Anechoic.Programmatic.Endpoint (DataObject)')
    for owner, name, table_ids, view_ids in ROSTERS:
        tables = [selected_object(paths[number], owner, 'table') for number in table_ids]
        views = [selected_object(paths[number], owner, 'view') for number in view_ids]
        actual = f'(regularViews "C{owner}").map DataObject.qualifiedName'
        print(f'#guard (Builder.{name}).tables == {json.dumps(tables)}')
        print(f'#guard ({actual}).length == {len(views)} && {json.dumps(views)}.all ({actual}).contains')


if __name__ == '__main__':
    main()
