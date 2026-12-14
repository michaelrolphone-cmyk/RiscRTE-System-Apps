"""Replay the exact bounded product selection and the unchanged full assembler."""
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys

ROOT = Path('/workspace/scratch/54ebd8356555')
BASE = ROOT / 'validation/stopwatch-resident-delta'
SYSTEM = ROOT / 'system-stopwatch-resident-delta'
sys.path.insert(0, str(SYSTEM / 'scripts'))
from assemble_shared_home_cohort import add_home_symbol_evidence, overlay, read_home_package, read_lane, same_json
from check_resident_ui_cohort import check_cohort, load_symbol_evidence
from compose_shared_app_cohort import digest, encode

cohort = ROOT / 'validation/shared-home-recovery/cohort/composed'
home = ROOT / 'validation/home-joined-6fb0f639/closure/application'
packages = BASE / 'packages'
plans = json.loads((BASE / 'plan-final.json').read_text())
baseplans = json.loads((BASE / 'base-with-originals.json').read_text())
elf, common, build = read_home_package(home)
originals = add_home_symbol_evidence(home, build, elf,
    load_symbol_evidence(plans['resident_ui']['symbol_evidence'], packages))
products, preservation, drift = {}, {}, {}
for lane in ('watch', 'wave', 'x4'):
    before, sd = read_lane(cohort, lane)
    prior, prior_sd, _ = overlay(before, sd, baseplans[lane], elf, common, packages)
    after, after_sd, _ = overlay(before, sd, plans[lane], elf, common, packages)
    products[lane] = {'before': before, 'before_sd': sd, 'after': after, 'after_sd': after_sd}
    boot, oldboot = json.loads(after['boot.json']), json.loads(prior['boot.json'])
    current = next(row for row in boot['app_capabilities'] if row['manifest'] == 'stopwatch.json')
    old = next(row for row in oldboot['app_capabilities'] if row['manifest'] == 'stopwatch.json')
    assert {k: v for k, v in current.items() if k != 'grants'} == {k: v for k, v in old.items() if k != 'grants'}
    route = current.get('image_source')
    selected = after['stopwatch.elf'] if route is None else after_sd[route['path']]
    assert digest(selected) == '3efa24cda8ce071fa8ce4345052d26a13d3180c24647e7b1b7d43aa6627d3384'
    if route:
        mirror = str(PurePosixPath(route['path']).parent / 'manifest.json')
        assert after_sd[mirror] == after['stopwatch.json']
    internal_changes = sorted(name for name in set(prior) | set(after) if prior.get(name) != after.get(name))
    sd_changes = sorted(name for name in set(prior_sd) | set(after_sd) if prior_sd.get(name) != after_sd.get(name))
    assert internal_changes == (['boot.json', 'stopwatch.elf', 'stopwatch.json'] if lane == 'watch'
                                else ['boot.json', 'stopwatch.json'])
    assert sd_changes == ([] if lane == 'watch' else ['Apps/stopwatch/manifest.json', 'Apps/stopwatch/stopwatch.elf'])
    preservation[lane] = {'changed_internal': internal_changes, 'changed_sd': sd_changes,
        'all_other_internal_files_unchanged': True, 'all_other_sd_files_unchanged': True,
        'image_source': route, 'catalog_authority': current.get('catalog_authority', False),
        'all_non_grant_policy_fields_unchanged': True,
        'key_value_grants': [g for g in current['grants'] if g['capability'] == 'storage.key-value'],
        'clock_grants': [g for g in current['grants'] if g['capability'] in ('runtime.realtime', 'rtc.clock')],
        'namespace_migration': False, 'device_data_read_or_written': False}
    drift[lane] = []
    for row in boot['app_capabilities']:
        path = row.get('image_source', {}).get('path')
        if path:
            mirror = str(PurePosixPath(path).parent / 'manifest.json')
            if mirror in after_sd and not same_json(json.loads(after[row['manifest']]), json.loads(after_sd[mirror])):
                drift[lane].append({'manifest': row['manifest'], 'mirror': mirror,
                    'catalog_authority': row.get('catalog_authority', False),
                    'internal_sha256': digest(after[row['manifest']]), 'mirror_sha256': digest(after_sd[mirror])})
partial = check_cohort({k: v for k, v in products.items() if k in ('watch', 'wave')},
    {name: {k: v for k, v in lanes.items() if k in ('watch', 'wave')}
     for name, lanes in plans['resident_ui']['shared_apps'].items()}, originals)
partial.update(scope='Historical Watch/Wave structural selection after shared Calculator and Stopwatch',
    qualified_lanes=['watch', 'wave'], unqualified_lanes=['x4'], product_admission=False,
    complete_cohort_gate_required=True, hardware_tested=False)
(BASE / 'partial-composition.json').write_bytes(encode(partial))
(BASE / 'preservation.json').write_bytes(encode({'products': preservation, 'preexisting_catalog_drift': drift}))
command = [sys.executable, str(SYSTEM / 'scripts/assemble_shared_home_cohort.py'),
    '--cohort', str(cohort), '--plan', str(BASE / 'plan-final.json'), '--home', str(home),
    '--packages', str(packages), '--output', str(BASE / 'complete-candidate'),
    '--inputs', str(ROOT / 'validation/shared-home-recovery/cohort/inputs'),
    '--bootfs-tools', str(ROOT / 'validation/home-joined-6fb0f639/source/Bootfs/scripts'),
    '--encoded-storage']
result = subprocess.run(command, capture_output=True, text=True)
log = result.stdout + result.stderr
(BASE / 'complete-assembly.log').write_text(log)
complete = {'command': command, 'exit_code': result.returncode,
    'log': 'complete-assembly.log', 'log_sha256': digest((BASE / 'complete-assembly.log').read_bytes()),
    'output_created': (BASE / 'complete-candidate').exists(), 'product_admission': result.returncode == 0,
    'hardware_tested': False}
(BASE / 'complete-assembly.json').write_bytes(encode(complete))
print(json.dumps({'partial_passed': ['watch', 'wave'], 'complete': complete,
                  'last_output': log[-1800:]}, indent=2))
