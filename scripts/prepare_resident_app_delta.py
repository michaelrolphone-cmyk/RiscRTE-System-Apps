#!/usr/bin/env python3
"""Select one reviewed shared foreground over an exact existing Home plan.

This prepares a bounded application delta, not complete product admission. The
unchanged assembler must still check every installed resident original and the
complete product composition. Source completeness of the supplied original ELF
remains the owning build's obligation; the pinned receipt makes that input
reviewable and the ELF checks establish its relation to the selected bytes.
"""
import argparse
import copy
import json
from pathlib import Path

from assemble_shared_home_cohort import (
    fingerprint, inventory, overlay, read_home_package, read_lane, same_json,
)
from check_resident_ui_cohort import (
    check_bindings, elf_file, hardware_bindings, quick_ownership, read_inventory,
    resident_descriptor,
)
from compose_shared_app_cohort import digest, encode, resident_roles, safe

LANES = ('watch', 'wave', 'x4')
PACKAGE_FIELDS = {'package', 'manifest_file', 'elf_file', 'manifest_sha256', 'elf_sha256'}
UPDATE_FIELDS = {'manifest', 'route', 'replace', 'original_policy_rows', 'policy_rows',
                 'resident_authority_delta'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked_bytes(root, spec, label):
    require(isinstance(spec, dict) and set(spec) == {'path', 'sha256'},
            label + ': exact path and digest required')
    data = (root / safe(spec['path'])).read_bytes()
    require(digest(data) == spec['sha256'], label + ': bytes differ')
    return data


def read_storage_contract(packages, reference, manifest, app):
    """Freeze an owning app's existing namespace/record contract, not a migration.

    Record semantics are proven by the owning source and behavior evidence.
    This structural gate pins those receipts to these bytes, checks explicit
    namespace authority, and never invents, reads or rewrites device data.
    """
    declared = {(row['capability'], row['api']) for field in ('requires', 'optional')
                for row in manifest.get(field, [])}
    if reference is None:
        require(not any(name == 'storage.key-value' for name, _ in declared),
                'Stateful shared foreground needs an explicit existing storage contract')
        return None
    contract = json.loads(checked_bytes(packages, reference, 'Existing storage contract'))
    require(isinstance(contract, dict) and set(contract) == {
        'schema', 'application', 'elf_sha256', 'grants', 'records', 'evidence'},
        'Invalid existing storage contract')
    require(type(contract['schema']) is int and contract['schema'] == 1 and
            contract['application'] == manifest['id'] and contract['elf_sha256'] == digest(app),
            'Storage contract application or ELF differs')
    grants = contract['grants']
    require(isinstance(grants, list) and grants, 'Storage contract needs existing namespace grants')
    identities = set()
    for grant in grants:
        require(isinstance(grant, dict) and set(grant) == {'capability', 'api', 'instance_id'} and
                grant['capability'] == 'storage.key-value' and type(grant['api']) is int and
                grant['api'] == 1 and type(grant['instance_id']) is int and grant['instance_id'] > 0,
                'Storage contract requires an exact private key-value namespace')
        require((grant['capability'], grant['api']) in declared,
                'Storage contract namespace is not declared')
        identity = (grant['capability'], grant['api'], grant['instance_id'])
        require(identity not in identities, 'Duplicate storage contract namespace')
        identities.add(identity)
    records = contract['records']
    require(isinstance(records, list) and records, 'Storage contract needs reviewed record keys')
    keys, covered = set(), set()
    for record in records:
        require(isinstance(record, dict) and set(record) == {'instance_id', 'key', 'encoding', 'bytes'} and
                type(record['instance_id']) is int and
                ('storage.key-value', 1, record['instance_id']) in identities and
                isinstance(record['key'], str) and 0 < len(record['key']) <= 64 and
                all(c.isascii() and (c.isalnum() or c in '_.-') for c in record['key']) and
                isinstance(record['encoding'], str) and bool(record['encoding']) and
                type(record['bytes']) is int and record['bytes'] > 0,
                'Invalid reviewed storage record')
        key = (record['instance_id'], record['key'])
        require(key not in keys, 'Duplicate reviewed storage record')
        keys.add(key); covered.add(record['instance_id'])
    require(covered == {grant['instance_id'] for grant in grants},
            'Storage contract namespace has no reviewed records')
    require(isinstance(contract['evidence'], list) and contract['evidence'],
            'Storage contract needs owning source and behavior evidence')
    for item in contract['evidence']:
        checked_bytes(packages, item, 'Storage contract owning evidence')
    return contract


def preserve_storage_contract(contract, previous, selected, label):
    if contract is None:
        return None
    before, after = previous['policy']['grants'], selected['policy']['grants']
    for grant in contract['grants']:
        require(sum(value == grant for value in before) == 1 and
                sum(value == grant for value in after) == 1,
                label + ': reviewed private namespace authority changed or was absent')
    # All existing KV grants (for example shared preferences) stay exactly
    # authorized. This preservation-only contract cannot add a namespace or API.
    # Grant ordering does not convey authority, but duplicates still do matter.
    retained = [grant for grant in before if grant.get('capability') == 'storage.key-value']
    candidate = [grant for grant in after if grant.get('capability') == 'storage.key-value']
    require(sorted(encode(grant) for grant in retained) == sorted(encode(grant) for grant in candidate),
            label + ': existing key-value namespace authority changed')
    return {'grants': copy.deepcopy(contract['grants']), 'records': copy.deepcopy(contract['records']),
            'all_existing_key_value_grants_preserved': copy.deepcopy(retained),
            'owning_source_and_behavior_evidence': copy.deepcopy(contract['evidence']),
            'namespace_migration': False, 'device_data_read_or_written': False}


def prepare_delta(plans, cohort, home, packages, spec):
    fields = {'schema', 'base_plan_sha256', 'application', 'original', 'build_receipt', 'products'}
    require(isinstance(spec, dict) and fields <= set(spec) and set(spec) <= fields | {'storage_contract'},
        'Invalid resident application delta recipe')
    require(type(spec['schema']) is int and spec['schema'] == 1 and
            set(plans) == {*LANES, 'resident_ui'} and set(spec['products']) == set(LANES),
            'Resident application delta requires the complete existing three-lane plan')
    require(fingerprint(plans) == spec['base_plan_sha256'], 'Reviewed base plan differs')
    package_spec = spec['application']
    require(isinstance(package_spec, dict) and set(package_spec) == PACKAGE_FIELDS,
            'Invalid shared application package selection')
    package = packages / safe(package_spec['package'])
    manifest_bytes = checked_bytes(package, {'path': package_spec['manifest_file'],
        'sha256': package_spec['manifest_sha256']}, 'Shared application manifest')
    app = checked_bytes(package, {'path': package_spec['elf_file'],
        'sha256': package_spec['elf_sha256']}, 'Shared application ELF')
    manifest = json.loads(manifest_bytes)
    require(manifest.get('type') == 'application' and manifest.get('entry') == 'app_main' and
            manifest.get('architecture') == 'xtensa-esp32s3' and
            manifest.get('file_name') == package_spec['elf_file'] and
            isinstance(manifest.get('id'), str) and bool(manifest['id']),
            'Invalid shared foreground identity')
    require(resident_descriptor(elf_file(app, 'Shared application'), 'Shared application') == 2,
            'Shared application must export the foreground descriptor')
    original = checked_bytes(packages, spec['original'], 'Original application symbol evidence')
    ownership = quick_ownership(app, 2, 'Shared application', {digest(app): original})
    build = json.loads(checked_bytes(packages, spec['build_receipt'], 'Owning application build receipt'))
    require(all(build.get(key) == value for key, value in {
        'id': manifest['id'], 'version': manifest.get('version'),
        'file': manifest['file_name'], 'sha256': digest(app), 'size_bytes': len(app),
    }.items()) and build.get('defines') == [] and
            set(build.get('exports', [])) == {'app_main', 'risc_resident_app_descriptor_v1'},
            'Owning build receipt differs from the device-neutral foreground')
    storage_contract = read_storage_contract(packages, spec.get('storage_contract'), manifest, app)
    selected = copy.deepcopy(plans)
    resident = selected['resident_ui']
    require(isinstance(resident, dict) and set(resident) <= {'symbol_evidence', 'shared_apps'},
            'Invalid existing resident plan')
    evidence = resident.setdefault('symbol_evidence', {})
    if digest(app) in evidence:
        existing = checked_bytes(packages, evidence[digest(app)], 'Existing original evidence')
        require(existing == original, 'Conflicting application original evidence')
    evidence[digest(app)] = copy.deepcopy(spec['original'])
    home_elf, home_manifest, _ = read_home_package(home)
    products, group = {}, {}
    for lane in LANES:
        item = spec['products'][lane]
        require(isinstance(item, dict) and set(item) == {'inventory_sha256', 'resident_role', 'update'},
                lane + ': invalid application delta selection')
        update = item['update']
        require(isinstance(update, dict) and UPDATE_FIELDS <= set(update) and
                set(update) <= UPDATE_FIELDS | {'external_manifest'}, lane + ': invalid application update')
        before, before_sd = read_lane(cohort, lane)
        previous, previous_sd, _ = overlay(before, before_sd, plans[lane], home_elf, home_manifest, packages)
        require(fingerprint(inventory(previous, previous_sd)) == item['inventory_sha256'],
                lane + ': application delta inventory differs')
        boot, apps, _ = read_inventory(previous, previous_sd, lane + ' application baseline')
        role = item['resident_role']
        require(isinstance(role, dict) and set(role) == {'path', 'before'} and
                role['before'] in ('legacy', 'foreground'), lane + ': explicit previous foreground/legacy role required')
        roles = resident_roles(boot.get('resident_shell'))
        path = safe(role['path'])
        require(roles.get(path) == role['before'] and path in apps and
                apps[path]['manifest'] == update['manifest'], lane + ': installed application role differs')
        record = apps[path]
        require(record['declaration'].get('id') == manifest['id'], lane + ': installed application identity differs')
        if storage_contract is not None:
            # Check the reviewed preservation boundary before the ordinary
            # authority/provider gate; then verify the actual overlay below.
            rows = update['policy_rows']
            require(isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict) and
                    rows[0].get('manifest') == update['manifest'] and
                    isinstance(rows[0].get('grants'), list) and
                    all(isinstance(grant, dict) for grant in rows[0]['grants']),
                    lane + ': storage contract needs one explicit application policy')
            preserve_storage_contract(storage_contract, record, {'policy': rows[0]}, lane)
        for storage, image_path, data in record['routes']:
            actual = resident_descriptor(elf_file(data, lane + '/' + image_path),
                                         lane + '/' + image_path, required=role['before'] == 'foreground')
            require(actual == (2 if role['before'] == 'foreground' else None),
                    lane + ': previous compiled application role differs')
        existing = {a['manifest'] for a in selected[lane].get('app_updates', [])}
        require(update['manifest'] not in existing and
                update['manifest'] not in {a['manifest'] for a in selected[lane]['aliases']},
                lane + ': application already selected by the base plan')
        selected[lane].setdefault('app_updates', []).append({**copy.deepcopy(package_spec), **copy.deepcopy(update)})
        if role['before'] == 'legacy':
            policy = copy.deepcopy(boot['resident_shell'])
            policy['legacy'].remove(path)
            policy['foreground'].append(path)
            if 'resident_policy' in selected[lane]:
                selected[lane]['resident_policy']['after'] = policy
            else:
                selected[lane]['resident_policy'] = {'before': copy.deepcopy(boot['resident_shell']), 'after': policy}
        after, after_sd, receipt = overlay(before, before_sd, selected[lane], home_elf, home_manifest, packages)
        result_boot, result_apps, drivers = read_inventory(after, after_sd, lane + ' application candidate')
        require(set(result_apps) == set(apps) and resident_roles(result_boot['resident_shell'])[path] == 'foreground',
                lane + ': application delta changed the installed inventory')
        result = result_apps[path]
        require(all(data == app for _, _, data in result['routes']), lane + ': application route differs from shared ELF')
        storage = preserve_storage_contract(storage_contract, record, result, lane)
        # The complete inventory is retained for binding checks, including the
        # provider dependency chain and real board bindings. No missing grants
        # or storage ownership are inferred from the new manifest.
        bindings = check_bindings(result_apps, drivers, lane, hardware_bindings(after, result_boot, lane))
        old_boot = copy.deepcopy(boot)
        old_boot['resident_shell'] = copy.deepcopy(result_boot['resident_shell'])
        for index, row in enumerate(old_boot['app_capabilities']):
            if row['manifest'] == update['manifest']:
                old_boot['app_capabilities'][index] = copy.deepcopy(result['policy'])
        require(same_json(old_boot, result_boot), lane + ': unrelated boot authority changed')
        internal = {update['manifest'], 'boot.json'} | {p for s, p, _ in [*record['routes'], *result['routes']] if s in ('internal', 'internal-fallback')}
        external = {p for s, p, _ in [*record['routes'], *result['routes']] if s == 'external'}
        if 'external_manifest' in update:
            external.add(update['external_manifest']['path'])
        changed = {}
        for name, old_files, new_files, allowed in (
            ('internal', previous, after, internal), ('sd', previous_sd, after_sd, external)):
            require(set(old_files) <= set(new_files), lane + ': application delta deleted installed files')
            changed[name] = [p for p in sorted(set(old_files) | set(new_files)) if old_files.get(p) != new_files.get(p)]
            require(set(changed[name]) <= allowed, lane + ': unrelated ' + name + ' bytes changed')
        if update['route']['storage'] == 'sd':
            require('external_manifest' in update, lane + ': installed SD application needs an explicit manifest update')
        group[lane] = update['manifest']
        products[lane] = {'before_inventory_sha256': item['inventory_sha256'],
                         'after_inventory_sha256': fingerprint(inventory(after, after_sd)),
                         'previous_role': role['before'], 'role': 'foreground',
                         'manifest': update['manifest'], 'elf_sha256': digest(app),
                         'routes': [{'storage': s, 'path': p, 'sha256': digest(data)} for s, p, data in result['routes']],
                         'authority_delta': copy.deepcopy(update['resident_authority_delta']),
                         'changed_files': changed, 'checked_ui_bindings': bindings,
                         'foreground_count': len(result_boot['resident_shell']['foreground']),
                         'legacy_count': len(result_boot['resident_shell']['legacy']),
                         'all_applications_resident': not result_boot['resident_shell']['legacy'],
                         'application_update': receipt['application_updates'][-1]}
        if storage is not None:
            products[lane]['preserved_storage'] = storage
    groups = resident.setdefault('shared_apps', {})
    require(manifest['id'] not in groups or same_json(groups[manifest['id']], group),
            'Conflicting existing shared application group')
    groups[manifest['id']] = group
    return selected, {'schema': 1, 'application': manifest['id'], 'version': manifest['version'],
                      'base_plan_sha256': fingerprint(plans), 'plan_sha256': fingerprint(selected),
                      'recipe_sha256': fingerprint(spec), 'elf_sha256': digest(app),
                      'original': copy.deepcopy(spec['original']), 'quick_ownership': ownership,
                      'build_receipt': copy.deepcopy(spec['build_receipt']), 'products': products,
                      **({'storage_contract': copy.deepcopy(spec['storage_contract'])} if storage_contract else {}),
                      'scope': 'Exact shared application selection, authority delta and UI bindings only',
                      'complete_cohort_gate_required': True, 'product_admission': False,
                      'hardware_tested': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('cohort', 'plan', 'home', 'packages', 'recipe', 'output', 'receipt'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.receipt.exists():
        parser.error('Use new plan and receipt paths; prior qualifications remain immutable')
    plan, receipt = prepare_delta(json.loads(args.plan.read_text()), args.cohort, args.home,
                                 args.packages, json.loads(args.recipe.read_text()))
    args.output.write_bytes(encode(plan))
    args.receipt.write_bytes(encode(receipt))
