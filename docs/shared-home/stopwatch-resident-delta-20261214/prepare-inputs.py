"""Executed recipe preparation; immutable inputs and app semantics are audited separately."""
import copy
import json
from pathlib import Path
import shutil
import sys

ROOT = Path('/workspace/scratch/54ebd8356555')
BASE = ROOT / 'validation/stopwatch-resident-delta'
SYSTEM = ROOT / 'system-stopwatch-resident-delta'
UTILITIES = ROOT / 'utilities-waterfall-resident'
sys.path.insert(0, str(SYSTEM / 'scripts'))
from assemble_shared_home_cohort import fingerprint, inventory, read_lane, read_home_package, overlay
from check_resident_ui_cohort import elf_file, quick_ownership, resident_descriptor
from compose_shared_app_cohort import digest, encode
from prepare_resident_app_delta import prepare_delta

cohort = ROOT / 'validation/shared-home-recovery/cohort/composed'
home = ROOT / 'validation/home-joined-6fb0f639/closure/application'
parent = ROOT / 'validation/calculator-resident-delta'
recovered = ROOT / 'validation/x4-original-provenance/adoption-replay-springboard'
packages = BASE / 'packages'
shutil.copytree(parent / 'packages', packages)
shutil.copytree(BASE / 'native-first/packages/stopwatch', packages / 'stopwatch')
plans = json.loads((parent / 'plan.json').read_text())
mapping = json.loads((recovered / 'plan.json').read_text())['resident_ui']['symbol_evidence']
added = {}
for selected_sha, reference in mapping.items():
    original = (recovered / 'packages' / reference['path']).read_bytes()
    assert digest(original) == reference['sha256']
    old = plans['resident_ui']['symbol_evidence'].get(selected_sha)
    if old:
        assert (packages / old['path']).read_bytes() == original
    else:
        destination = packages / reference['path']
        if destination.exists():
            assert destination.read_bytes() == original
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(original)
        plans['resident_ui']['symbol_evidence'][selected_sha] = reference
        added[selected_sha] = reference
(BASE / 'base-with-originals.json').write_bytes(encode(plans))
(BASE / 'base-originals-merge.json').write_bytes(encode({
    'schema': 1, 'parent': str(parent / 'plan.json'),
    'parent_sha256': digest((parent / 'plan.json').read_bytes()),
    'recovered_plan': str(recovered / 'plan.json'),
    'recovered_plan_sha256': digest((recovered / 'plan.json').read_bytes()),
    'added_originals': added, 'application_provider_and_policy_selections_changed': False,
    'result_sha256': digest((BASE / 'base-with-originals.json').read_bytes())}))

package = packages / 'stopwatch'
app = (package / 'stopwatch.elf').read_bytes()
manifest = json.loads((package / 'stopwatch.json').read_text())
assert app == (BASE / 'native-repeat/packages/stopwatch/stopwatch.elf').read_bytes()
assert app == (BASE / 'native-original-recipe/packages/stopwatch/stopwatch.elf').read_bytes()
actual = elf_file(app, 'Canonical Stopwatch')
symbols = next(section for section in actual.iter_sections() if section['sh_type'] == 'SHT_SYMTAB')
local_definitions = sum(symbol['st_info']['bind'] == 'STB_LOCAL' and
    symbol['st_info']['type'] in ('STT_FUNC', 'STT_OBJECT') and
    type(symbol['st_shndx']) is int and symbol['st_shndx'] > 0 for symbol in symbols.iter_symbols())
target = {'schema': 1, 'bytes': len(app), 'sha256': digest(app),
    'full_link_output': True, 'compaction_performed': False, 'local_definitions': local_definitions,
    'repeat_identical': True, 'original_public_recipe_identical': True,
    'resident_role': resident_descriptor(actual, 'Canonical Stopwatch'),
    'quick_ownership': quick_ownership(app, 2, 'Canonical Stopwatch', {digest(app): app}),
    'target_execution': False, 'hardware_tested': False}
(BASE / 'native-qualification.json').write_bytes(encode(target))

evidence_dir = package / 'evidence'
evidence_dir.mkdir()
sources = ['Apps/stopwatch_scene.c', 'Apps/stopwatch_scene.json', 'Apps/stopwatch_core.h',
           'Apps/stopwatch_native_utc_core.h', 'Apps/stopwatch.c', 'Apps/stopwatch_native_utc.inc']
source_receipt = {'schema': 1,
    'utilities_local_commit': '0f4a337eac4dbfce8613d889c680c8b67d9063e9',
    'utilities_published_commit': '3326ee2c762e726edf5a7439139a68d6a910d35c',
    'utilities_tree': '2eead668f8aba5461874ded4b0cbb48855a0a9eb',
    'sources': {name: digest((UTILITIES / name).read_bytes()) for name in sources},
    'production_controller_changed': False,
    'contract': 'Private KV2; raw-calendar SW01 and UTC SWU1 stay separate, each 20 bytes',
    'private_candidate_feature_parity': 'not established', 'device_data_read_or_written': False}
(evidence_dir / 'owning-source.json').write_bytes(encode(source_receipt))
for source, name in [(BASE / 'storage/results.json', 'storage-results.json'),
                     (BASE / 'runtime-normal/results.json', 'runtime-normal-results.json'),
                     (BASE / 'runtime-sanitized/results.json', 'runtime-sanitized-results.json'),
                     (BASE / 'native-qualification.json', 'native-qualification.json')]:
    shutil.copyfile(source, evidence_dir / name)
proof = [{'path': 'stopwatch/build.json', 'sha256': digest((package / 'build.json').read_bytes())}]
proof.extend({'path': path.relative_to(packages).as_posix(), 'sha256': digest(path.read_bytes())}
             for path in sorted(evidence_dir.iterdir()))
contract = {'schema': 1, 'application': 'stopwatch', 'elf_sha256': digest(app),
    'grants': [{'capability': 'storage.key-value', 'api': 1, 'instance_id': 2}],
    'records': [{'instance_id': 2, 'key': 'stopwatch', 'encoding': 'SW01', 'bytes': 20},
                {'instance_id': 2, 'key': 'stopwatch_utc', 'encoding': 'SWU1', 'bytes': 20}],
    'evidence': proof}
(package / 'storage-contract.json').write_bytes(encode(contract))
recipe = {'schema': 1, 'base_plan_sha256': fingerprint(plans),
    'application': {'package': 'stopwatch', 'manifest_file': 'stopwatch.json',
                    'elf_file': 'stopwatch.elf', 'manifest_sha256': digest((package / 'stopwatch.json').read_bytes()),
                    'elf_sha256': digest(app)},
    'original': {'path': 'stopwatch/stopwatch.elf', 'sha256': digest(app)},
    'build_receipt': {'path': 'stopwatch/build.json', 'sha256': digest((package / 'build.json').read_bytes())},
    'storage_contract': {'path': 'stopwatch/storage-contract.json',
                         'sha256': digest((package / 'storage-contract.json').read_bytes())}, 'products': {}}
elf, common, _ = read_home_package(home)
declared = {(row['capability'], row['api']) for field in ('requires', 'optional') for row in manifest[field]}
for lane, role, storage, path in [('watch', 'legacy', 'internal', 'stopwatch.elf'),
                                 ('wave', 'legacy', 'sd', 'Apps/stopwatch/stopwatch.elf'),
                                 ('x4', 'foreground', 'sd', 'Apps/stopwatch/stopwatch.elf')]:
    before, sd = read_lane(cohort, lane)
    entries, sd, _ = overlay(before, sd, plans[lane], elf, common, packages)
    boot = json.loads(entries['boot.json'])
    rows = [row for row in boot['app_capabilities'] if row['manifest'] == 'stopwatch.json']
    assert len(rows) == 1
    selected = copy.deepcopy(rows)
    selected[0]['grants'] = [grant for grant in selected[0]['grants']
                              if (grant['capability'], grant['api']) in declared]
    scene = {'capability': 'ui.scene', 'api': 1, 'instance_id': 0}
    added_grants = [] if scene in selected[0]['grants'] else [scene]
    selected[0]['grants'].extend(added_grants)
    retired = [grant for grant in rows[0]['grants'] if grant not in selected[0]['grants']]
    assert not any(grant['capability'] == 'storage.key-value' for grant in retired)
    update = {'manifest': 'stopwatch.json', 'route': {'storage': storage, 'path': path},
        'replace': {'manifest_sha256': digest(entries['stopwatch.json']),
                    'elf_sha256': digest((entries if storage == 'internal' else sd)[path])},
        'original_policy_rows': rows, 'policy_rows': selected,
        'resident_authority_delta': {'retired': retired, 'added': added_grants}}
    if storage == 'sd':
        mirror = 'Apps/stopwatch/manifest.json'
        update['external_manifest'] = {'path': mirror, 'before_sha256': digest(sd[mirror])}
    recipe['products'][lane] = {'inventory_sha256': fingerprint(inventory(entries, sd)),
        'resident_role': {'path': 'stopwatch.elf', 'before': role}, 'update': update}
(BASE / 'recipe.json').write_bytes(encode(recipe))
plan, result = prepare_delta(plans, cohort, home, packages, recipe)
(BASE / 'plan.json').write_bytes(encode(plan))
(BASE / 'selection.json').write_bytes(encode(result))
print(json.dumps({'native': target, 'selection': {
    lane: {'foreground': row['foreground_count'], 'legacy': row['legacy_count'],
           'changed': row['changed_files'], 'preserved_storage': row['preserved_storage']}
    for lane, row in result['products'].items()}}, indent=2))
