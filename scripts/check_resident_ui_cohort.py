#!/usr/bin/env python3
"""Check complete resident UI compositions without changing product authority.

This is an offline structural gate, not Runtime admission or target execution.
Every boot-admitted app and every preferred/fallback image is checked. Legacy
exceptions are explicit in boot.json and must retain their original bytes and
policy. Every resident ELF needs an explicitly supplied original symbol-bearing
ELF as evidence. For compacted images the existing compactor verifies that loaded
sections, exports and relocations agree. A remaining .symtab cannot establish
that other local symbols were never discarded, so originals are never inferred.

plan.resident_ui fields:
  symbol_evidence: {deployed_sha256: {path: package_relative_path, sha256: ...}}
  shared_apps: {logical_name: {lane: installed_manifest_path, ...}}
Shared-app groups must cover all supplied lanes. The base UI host is always
checked for identical executable bytes across those lanes. Receipts name every
foreground app without a caller-declared identity group; resident role selection
alone does not establish shared application/controller/view binaries.
"""
import argparse
import io
import json
from pathlib import Path, PurePosixPath
import re
import struct

from compose_shared_app_cohort import digest, encode, resident_roles, safe, tree

DESCRIPTOR = 'risc_resident_app_descriptor_v1'
UI_PREFIXES = ('ui.', 'display.', 'input.')
QUICK_SYMBOL = re.compile(r'(?:^|_)(?:pqa_|quick_ref_|quick_paper_render)')
QUICK_RENDERER = re.compile(r'(?:^|_)pqa_render(?:$|[.$])')
# PortableQuickPreferences.h is a shared data contract used by Contexts,
# radio policy and background controllers. Its serializers are not sheet UI.
QUICK_PREFERENCE_SYMBOL = re.compile(
    r'(?:^|_)pqa_(?:preferences_valid|preference_load|preference_save|dnd_load|dnd_save)(?:$|[.$])')


def quick_ui_symbol(name):
    return bool(QUICK_SYMBOL.search(name) and not QUICK_PREFERENCE_SYMBOL.search(name))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def object_json(data, label):
    try:
        result = json.loads(data)
    except (ValueError, UnicodeError) as error:
        raise ValueError(label + ': invalid JSON') from error
    require(isinstance(result, dict), label + ': expected JSON object')
    return result


def array(value, label):
    require(isinstance(value, list), label + ': expected array')
    return value


def uint(value, label):
    require(type(value) is int and 0 <= value < 2**64, label + ': invalid integer')
    return value


def capability(row, label):
    require(isinstance(row, dict), label + ': invalid capability row')
    name = row.get('capability')
    require(isinstance(name, str) and name, label + ': missing capability')
    api = uint(row.get('api'), label + ' API')
    require(api > 0, label + ': invalid API')
    return name, api


def declarations(manifest, field, label):
    rows = array(manifest.get(field, []), label + ' ' + field)
    result = [capability(row, label) for row in rows]
    require(len(result) == len(set(result)), label + ': duplicate ' + field)
    return set(result)


def elf_file(data, label):
    # pyelftools is already used by compact_current_elf and target build tools.
    # Import lazily so inventory-only/overlay callers need no ELF dependency.
    from elftools.elf.elffile import ELFFile
    try:
        elf = ELFFile(io.BytesIO(data))
        require(elf.little_endian and elf['e_type'] == 'ET_DYN',
                label + ': expected a little-endian shared ELF')
        # Eagerly validate section data before any absence-of-symbol decision.
        for section in elf.iter_sections():
            if section['sh_type'] != 'SHT_NOBITS':
                require(len(section.data()) == section['sh_size'], label + ': truncated ELF section')
        return elf
    except ValueError:
        raise
    except Exception as error:
        raise ValueError(label + ': malformed ELF') from error


def resident_descriptor(elf, label, required=True):
    """Inspect the public object Runtime actually resolves with dlsym()."""
    symbols = [symbol for section in elf.iter_sections() if section['sh_type'] == 'SHT_DYNSYM'
               for symbol in section.iter_symbols() if symbol.name == DESCRIPTOR]
    if not symbols and not required:
        return None
    require(len(symbols) == 1, label + ': missing or ambiguous exported resident descriptor')
    symbol = symbols[0]
    index = symbol['st_shndx']
    require(symbol['st_info']['bind'] == 'STB_GLOBAL' and
            symbol['st_info']['type'] == 'STT_OBJECT' and
            symbol['st_other']['visibility'] == 'STV_DEFAULT' and
            symbol['st_size'] == 16 and type(index) is int and 0 < index < elf.num_sections(),
            label + ': invalid exported resident descriptor')
    section = elf.get_section(index)
    start = symbol['st_value'] - section['sh_addr']
    require(section['sh_type'] == 'SHT_PROGBITS' and section['sh_flags'] & 6 == 2 and
            0 <= start <= section['sh_size'] - 16,
            label + ': resident descriptor is not loaded non-executable data')
    value = struct.unpack('<4I', section.data()[start:start + 16])
    require(value[0:2] == (1, 16) and value[2] in (1, 2) and value[3] == 0,
            label + ': resident descriptor ABI/role differs')
    return value[2]


def quick_ownership(data, role, label, symbol_evidence):
    """Reuse the X4 named-renderer check, with exact pre-compaction evidence."""
    image_hash = digest(data)
    require(image_hash in symbol_evidence, label + ': missing explicit original symbol evidence for Quick ownership')
    original = symbol_evidence[image_hash]
    if original != data:
        from compact_current_elf import evidence
        require(evidence(original) == evidence(data),
                label + ': symbol evidence changes loaded ELF semantics')
    elf = elf_file(original, label + ' symbol evidence')
    tables = [s for s in elf.iter_sections() if s['sh_type'] == 'SHT_SYMTAB']
    require(len(tables) == 1, label + ': missing original symbol evidence for Quick ownership')
    symbols = list(tables[0].iter_symbols())
    # objcopy can retain STT_FILE entries referenced by debug metadata even
    # after --discard-all. Those alone are not local implementation evidence.
    require(any(s['st_info']['type'] == 'STT_FILE' and s.name for s in symbols) and
            any(s['st_info']['bind'] == 'STB_LOCAL' and
                s['st_info']['type'] in ('STT_FUNC', 'STT_OBJECT') and
                type(s['st_shndx']) is int and s['st_shndx'] > 0 for s in symbols),
            label + ': local symbols were discarded; provide original symbol evidence')
    definitions = [s.name for s in symbols if type(s['st_shndx']) is int and s['st_shndx'] > 0
                   and elf.get_section(s['st_shndx'])['sh_flags'] & 2]
    quick = sorted({name for name in definitions if quick_ui_symbol(name)})
    renderers = sorted({name for name in definitions if QUICK_RENDERER.search(name)})
    title = any(b'QUICK ACTIONS' in s.data() for s in elf.iter_sections()
                if s['sh_flags'] & 2 and s['sh_type'] != 'SHT_NOBITS')
    if role == 1:
        # One host can contain both semantic Home views and their adapters.
        require(renderers, label + ': base UI host has no Quick renderer evidence')
    else:
        require(not quick and not title, label + ': foreground contains compiled Quick implementation: ' +
                ', '.join(quick[:8] or ['QUICK ACTIONS asset']))
    return {'symbol_evidence_sha256': digest(original), 'quick_renderers': renderers}


def image_routes(entries, sd, row, manifest, label):
    filename = manifest.get('file_name')
    require(isinstance(filename, str) and filename, label + ': missing executable filename')
    internal = safe(str(PurePosixPath(row['manifest']).parent / safe(filename)))
    source = row.get('image_source')
    routes = []
    if source is not None:
        require(isinstance(source, dict) and set(source) <= {'volume_instance', 'path', 'internal_fallback', 'capability'},
                label + ': invalid external image source')
        uint(source.get('volume_instance'), label + ' volume instance')
        require(source.get('capability', 'storage.volume') in ('storage.volume', 'storage.files'),
                label + ': invalid external image source capability')
        path = safe(source.get('path', ''))
        require(type(source.get('internal_fallback', False)) is bool, label + ': invalid fallback policy')
        require(path in sd or source.get('internal_fallback', False),
                label + ': missing external executable inventory without admitted fallback ' + path)
        if path in sd:
            routes.append(('external', path, sd[path]))
    if source is None or source.get('internal_fallback', False):
        require(internal in entries, label + ': missing internal executable inventory ' + internal)
        routes.append(('internal' if source is None else 'internal-fallback', internal, entries[internal]))
    return internal, routes


def read_inventory(entries, sd, label):
    require('boot.json' in entries, label + ': missing boot inventory')
    boot = object_json(entries['boot.json'], label + '/boot.json')
    apps, drivers, ids = {}, {}, set()
    for field, kind in (('app_capabilities', 'application'), ('drivers', 'driver')):
        for row in array(boot.get(field), label + ' ' + field):
            require(isinstance(row, dict), label + ': invalid ' + field + ' row')
            name = safe(row.get('manifest', ''))
            require(name in entries, label + ': missing installed manifest ' + name)
            manifest = object_json(entries[name], label + '/' + name)
            require(manifest.get('type') == kind, label + ': manifest type differs ' + name)
            ident = manifest.get('id')
            require(isinstance(ident, str) and ident, label + ': missing manifest ID ' + name)
            path, routes = image_routes(entries, sd, row, manifest, label + '/' + name)
            record = {'manifest': name, 'declaration': manifest, 'policy': row,
                      'path': path, 'routes': routes}
            if kind == 'application':
                require(path not in apps and (kind, ident) not in ids,
                        label + ': duplicate application path or ID ' + name)
                apps[path] = record
                ids.add((kind, ident))
            else:
                instance = uint(row.get('instance_id', 0), label + '/' + name + ' instance')
                key = (name, instance)
                require(key not in drivers, label + ': duplicate driver instance ' + name)
                drivers[key] = record
    admitted = {r['manifest'] for r in apps.values()}
    installed = set()
    for name, data in entries.items():
        if not name.endswith('.json'):
            continue
        try:
            candidate = json.loads(data)
        except (ValueError, UnicodeError):
            continue  # User data and non-manifest metadata do not define apps.
        if isinstance(candidate, dict) and candidate.get('type') == 'application':
            installed.add(name)
    require(installed == admitted, label + ': installed/admitted application inventories differ: ' +
            ', '.join(sorted(installed ^ admitted)))
    require(apps, label + ': empty application inventory')
    return boot, apps, drivers


def hardware_bindings(entries, boot, label):
    path = safe(boot.get('board', ''))
    require(path in entries, label + ': missing board inventory ' + path)
    board = object_json(entries[path], label + '/' + path)
    result = {}
    for device in array(board.get('devices'), label + ' board devices'):
        require(isinstance(device, dict), label + ': invalid board device')
        instance = uint(device.get('instance_id'), label + ' board instance')
        require(instance and instance not in result, label + ': duplicate/invalid board instance')
        bindings = device.get('bindings', {})
        require(isinstance(bindings, dict), label + ': invalid hardware bindings')
        result[instance] = bindings
    return result


def check_bindings(apps, drivers, label, hardware=None):
    """Check declared app grants and installed UI bindings, not native brokers."""
    providers = {}
    for key, record in drivers.items():
        for cap, api in declarations(record['declaration'], 'provides', label + '/' + key[0]):
            identity = (cap, api, key[1])
            require(identity not in providers, label + ': duplicate capability provider ' + repr(identity))
            providers[identity] = record
        for _, path, data in record['routes']:
            elf_file(data, label + '/' + path)

    checked = set()
    resolved_bindings = []
    hardware = hardware or {}

    def provider(binding, owner, unique_instance=False):
        cap, api = capability(binding, owner)
        instance = uint(binding.get('instance_id', 0), owner + ' instance')
        matches = [(key, value) for key, value in providers.items()
                   if key[:2] == (cap, api) and (key[2] == instance or unique_instance and not instance)]
        require(len(matches) == 1, owner + ': missing or ambiguous provider binding ' + repr((cap, api, instance)))
        return matches[0]

    def inspect(record, stack=()):
        identity = (record['manifest'], record['policy'].get('instance_id', 0))
        require(identity not in stack, label + ': cyclic UI provider bindings ' + repr(identity))
        if identity in checked:
            return
        owner = label + '/' + record['manifest']
        require(not identity[1] or 'bindings' not in record['policy'],
                owner + ': hardware provider cannot carry software bindings')
        required = declarations(record['declaration'], 'requires', owner)
        optional = declarations(record['declaration'], 'optional', owner)
        require(not required & optional, owner + ': duplicate required/optional declaration')
        bindings = array(record['policy'].get('bindings', []), owner + ' bindings')
        bound = {}
        for binding in bindings:
            cap = capability(binding, owner)
            require(cap in required | optional and cap not in bound, owner + ': undeclared or duplicate provider binding')
            bound[cap] = binding
        for cap in required | set(bound):
            if not cap[0].startswith(UI_PREFIXES):
                continue  # Native/platform admission remains the owning gate.
            # Physical dependencies use board-owned bindings. A software
            # dependency without a binding may resolve one unique provider;
            # an explicitly selected zero still means the singleton instance.
            if identity[1]:
                target = hardware.get(identity[1], {}).get(cap[0])
                require(type(target) is int and target > 0, owner + ': missing hardware UI binding ' + repr(cap))
                binding = {'capability': cap[0], 'api': cap[1], 'instance_id': target}
                selection = 'hardware'
            elif cap in bound:
                binding, selection = bound[cap], 'explicit'
            else:
                binding, selection = {'capability': cap[0], 'api': cap[1], 'instance_id': 0}, 'unique'
            target_key, target = provider(binding, owner, unique_instance=selection == 'unique')
            resolved_bindings.append({'manifest': identity[0], 'instance_id': identity[1],
                'capability': cap[0], 'api': cap[1], 'provider': target['manifest'],
                'provider_instance_id': target_key[2], 'selection': selection})
            inspect(target, (*stack, identity))
        checked.add(identity)

    for record in drivers.values():
        if any(cap.startswith(UI_PREFIXES) for cap, _ in declarations(record['declaration'], 'provides', label)):
            inspect(record)
    for record in apps.values():
        owner = label + '/' + record['manifest']
        required = declarations(record['declaration'], 'requires', owner)
        optional = declarations(record['declaration'], 'optional', owner)
        require(not required & optional, owner + ': duplicate required/optional declaration')
        granted, seen = set(), set()
        for grant in array(record['policy'].get('grants'), owner + ' grants'):
            cap = capability(grant, owner)
            instance = uint(grant.get('instance_id', 0), owner + ' grant instance')
            require(cap in required | optional, owner + ': undeclared app grant ' + repr(cap))
            require((*cap, instance) not in seen, owner + ': duplicate app grant')
            require(not cap[0].startswith(UI_PREFIXES) or cap not in granted,
                    owner + ': multiple grants for one UI capability ' + repr(cap))
            seen.add((*cap, instance))
            granted.add(cap)
            if cap[0].startswith(UI_PREFIXES):
                _, target = provider(grant, owner, unique_instance=True)
                inspect(target)
        require(required <= granted, owner + ': missing required app grant ' + repr(sorted(required - granted)))
    for record in [*apps.values(), *drivers.values()]:
        source = record['policy'].get('image_source')
        if source:
            provider({'capability': source.get('capability', 'storage.volume'), 'api': 1,
                      'instance_id': source['volume_instance']},
                     label + '/' + record['manifest'] + ' external image')
    return {'providers': [{'manifest': name, 'instance_id': instance} for name, instance in sorted(checked)],
            'bindings': sorted(resolved_bindings, key=lambda row: (row['manifest'], row['instance_id'], row['capability'], row['api']))}


def check_lane(before, before_sd, after, after_sd, label, symbol_evidence=None):
    symbol_evidence = symbol_evidence or {}
    previous_boot, previous, _ = read_inventory(before, before_sd, label + ' baseline')
    boot, apps, drivers = read_inventory(after, after_sd, label)
    require({r['manifest'] for r in previous.values()} == {r['manifest'] for r in apps.values()},
            label + ': complete installed application inventory changed')
    policy = boot.get('resident_shell')
    require(isinstance(policy, dict), label + ': missing explicit resident_shell boot policy')
    try:
        roles = resident_roles(policy)
        old_roles = resident_roles(previous_boot['resident_shell']) if 'resident_shell' in previous_boot else None
    except ValueError as error:
        raise ValueError(label + ': ' + str(error)) from error
    host = policy['host']
    require(host == boot.get('default_app'), label + ': resident host is not the configured default')
    foreground = [path for path, role in roles.items() if role == 'foreground']
    legacy = [path for path, role in roles.items() if role == 'legacy']
    require(old_roles is None or all(old_roles.get(path) == 'legacy' for path in legacy),
            label + ': legacy membership grew or a resident application was demoted')
    require(set(roles) == set(apps), label + ': resident roles do not cover complete app inventory: ' +
            ', '.join(sorted(set(roles) ^ set(apps))))
    host_contract = declarations(apps[host]['declaration'], 'requires', label + '/' + host)
    require({('ui.home-presentation', 1), ('ui.canvas.raster', 1)} <= host_contract,
            label + ': base UI host lacks shared presentation/raster requirements')
    checked_bindings = check_bindings(apps, drivers, label, hardware_bindings(after, boot, label))
    receipts = {}
    for path, record in apps.items():
        role = 1 if path == host else 2 if path in foreground else None
        if role is None:
            old = previous.get(path)
            require(old is not None and old['manifest'] == record['manifest'] and
                    before[old['manifest']] == after[record['manifest']] and
                    encode(old['policy']) == encode(record['policy']) and old['routes'] == record['routes'],
                    label + '/' + path + ': legacy exception was not preserved exactly')
        routes = []
        for storage, image_path, data in record['routes']:
            owner = label + '/' + path + ' ' + storage
            elf = elf_file(data, owner)
            actual_role = resident_descriptor(elf, owner, required=role is not None)
            require(actual_role == role if role is not None else actual_role != 1,
                    owner + ': compiled resident role differs from boot policy')
            result = {'storage': storage, 'path': image_path, 'sha256': digest(data)}
            if role is not None:
                result.update(quick_ownership(data, role, owner, symbol_evidence))
            routes.append(result)
        receipts[record['manifest']] = {'path': path,
            'role': 'host' if role == 1 else 'foreground' if role == 2 else 'preserved-legacy',
            'manifest_sha256': digest(after[record['manifest']]), 'routes': routes}
    inventories = {'before': before, 'before_sd': before_sd, 'after': after, 'after_sd': after_sd}
    unavailable_preferred = []
    for record in [*apps.values(), *drivers.values()]:
        source = record['policy'].get('image_source')
        if source and source['path'] not in after_sd:
            unavailable_preferred.append({'manifest': record['manifest'], 'path': source['path'],
                'capability': source.get('capability', 'storage.volume'), 'volume_instance': source['volume_instance'],
                'admitted_internal_fallback': record['path']})
    return {'inventory_sha256': {name: digest(encode({path: digest(data) for path, data in entries.items()}))
                                for name, entries in inventories.items()},
            'application_count': len(apps), 'driver_count': len(drivers),
            'host': apps[host]['manifest'], 'foreground_count': len(foreground),
            'legacy_exceptions': sorted(legacy), 'all_applications_resident': not legacy,
            'applications': receipts, 'checked_ui_providers': checked_bindings['providers'],
            'checked_ui_bindings': checked_bindings['bindings'],
            'unavailable_preferred_images': sorted(unavailable_preferred, key=lambda row: row['manifest']),
            'native_dependency_closure_verified': False, 'target_execution': False}


def load_symbol_evidence(spec, packages):
    require(isinstance(spec, dict), 'Invalid symbol_evidence mapping')
    result = {}
    for image_hash, item in spec.items():
        require(isinstance(image_hash, str) and re.fullmatch('[0-9a-f]{64}', image_hash),
                'Invalid symbol evidence deployed digest')
        require(isinstance(item, dict) and set(item) == {'path', 'sha256'}, 'Invalid symbol evidence record')
        data = (packages / safe(item['path'])).read_bytes()
        require(digest(data) == item['sha256'], 'Original symbol evidence digest differs: ' + item['path'])
        result[image_hash] = data
    return result


def check_cohort(products, shared_apps=None, symbol_evidence=None):
    require(isinstance(products, dict) and len(products) >= 2, 'At least two complete modality lanes required')
    shared_apps = {} if shared_apps is None else shared_apps
    require(isinstance(shared_apps, dict), 'Invalid shared_apps mapping')
    results = {}
    for lane, product in products.items():
        require(set(product) == {'before', 'before_sd', 'after', 'after_sd'}, lane + ': incomplete lane inventory')
        results[lane] = check_lane(**product, label=lane, symbol_evidence=symbol_evidence)
    groups = {'base_ui': {lane: item['host'] for lane, item in results.items()}}
    require('base_ui' not in shared_apps, 'base_ui identity is checked automatically')
    groups.update(shared_apps)
    identities = {}
    covered = {lane: set() for lane in results}
    for name, lanes in groups.items():
        require(isinstance(name, str) and name.strip(), 'Invalid shared application name')
        require(isinstance(lanes, dict) and set(lanes) == set(results),
                name + ': shared application must name every modality lane')
        hashes = set()
        for lane, manifest in lanes.items():
            manifest = safe(manifest)
            app = results[lane]['applications'].get(manifest)
            require(app is not None and app['role'] != 'preserved-legacy',
                    name + ': missing resident shared application ' + lane + '/' + manifest)
            hashes.update(route['sha256'] for route in app['routes'])
            covered[lane].add(manifest)
        require(len(hashes) == 1, name + ': controller/view ELF bytes differ across lanes or fallback routes')
        identities[name] = {'sha256': hashes.pop(), 'manifests': lanes}
    coverage = {}
    for lane, product in results.items():
        foreground = {name for name, app in product['applications'].items() if app['role'] == 'foreground'}
        coverage[lane] = {'verified_foreground_manifests': sorted(foreground & covered[lane]),
                          'unclaimed_foreground_manifests': sorted(foreground - covered[lane])}
    return {'schema': 1, 'products': results, 'shared_binaries': identities,
            'shared_identity_coverage': coverage,
            'symbol_evidence_scope': 'Known loaded Quick symbol/asset families in explicitly supplied link originals; '
                                     'original completeness and source provenance remain owning-build obligations.',
            'all_applications_resident': all(not r['legacy_exceptions'] for r in results.values()),
            'native_dependency_closure_verified': False, 'target_execution': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cohort', type=Path, required=True)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--packages', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    spec = object_json(args.plan.read_bytes(), 'plan').get('resident_ui', {})
    require(isinstance(spec, dict) and set(spec) <= {'symbol_evidence', 'shared_apps'}, 'Invalid resident_ui plan')
    products = {}
    for lane in ('watch', 'wave', 'x4'):
        root = args.cohort / lane
        # The assembler retains its cumulative before separately. This baseline
        # is the immediate input to this gate, including explicit empty SD trees.
        require(all((root / part).is_dir() for part in
                    ('resident-baseline', 'resident-baseline-sd', 'after', 'after-sd')),
                lane + ': missing complete before/after store or SD inventory')
        products[lane] = {key: tree(root / directory) for key, directory in
                          (('before', 'resident-baseline'), ('before_sd', 'resident-baseline-sd'),
                           ('after', 'after'), ('after_sd', 'after-sd'))}
    result = check_cohort(products, spec.get('shared_apps'),
                          load_symbol_evidence(spec.get('symbol_evidence', {}), args.packages))
    require(not args.output.exists(), 'Output exists')
    args.output.write_bytes(encode(result))


if __name__ == '__main__':
    main()
