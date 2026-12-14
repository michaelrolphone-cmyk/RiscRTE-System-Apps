#!/usr/bin/env python3
"""Explicit first resident policy for the preserved Watch/Wave cohort only.

This is historical software qualification, not a current product upgrade recipe.
The exact inventory fingerprints and role lists are reviewed inputs. No role is
inferred from an application name, and no legacy implementation is relabeled as
a foreground client. The unchanged complete-cohort assembler remains the final
gate, including every pre-existing X4 resident application.
"""
import copy
import json
from pathlib import Path

from assemble_shared_home_cohort import (
    add_home_symbol_evidence, checked_native, fingerprint, inventory, overlay,
    read_home_package, read_lane,
)
from check_resident_ui_cohort import (
    check_cohort, elf_file, load_symbol_evidence, read_inventory,
    resident_descriptor,
)
from compose_shared_app_cohort import digest, resident_roles

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / 'docs/shared-home/resident-first-adoption-baseline.json'
LANES = ('watch', 'wave', 'x4')
ADOPTED = ('watch', 'wave')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def prepare_first_adoption(plans, cohort, packages, home, evidence_spec, baseline=None):
    """Return a new plan and a separate, deliberately partial qualification.

    ``baseline`` is injectable for real-ELF unit fixtures. The CLI always uses
    the committed exact historical baseline; it accepts no replacement baseline.
    Original completeness/source provenance remains the owning build obligation
    documented by check_resident_ui_cohort, not a property inferred from symtab.
    """
    baseline = json.loads(BASELINE.read_text()) if baseline is None else baseline
    require(baseline.get('schema') == 1 and set(baseline.get('products', {})) == set(LANES),
            'Invalid first-adoption baseline')
    require(set(plans) == set(LANES), 'First adoption requires the complete original three-lane plan')
    selected = copy.deepcopy(plans)
    originals = load_symbol_evidence(evidence_spec, packages)
    elf, common, build = read_home_package(home)
    originals = add_home_symbol_evidence(home, build, elf, originals)
    products, adoption = {}, {}
    for lane in LANES:
        before, before_sd = read_lane(cohort, lane)
        expected = baseline['products'][lane]
        actual = fingerprint(inventory(before, before_sd))
        require(actual == expected['inventory_sha256'],
                lane + ': first-adoption inventory differs from the preserved cohort')
        require(selected[lane].get('inventory_sha256') == actual,
                lane + ': first-adoption plan inventory differs')
        if lane not in ADOPTED:
            require('resident_policy' not in selected[lane],
                    lane + ': first adoption cannot change the existing resident policy')
            continue
        boot, apps, _ = read_inventory(before, before_sd, lane + ' baseline')
        require('resident_shell' not in boot and 'resident_policy' not in selected[lane],
                lane + ': first adoption requires an unselected baseline policy')
        policy = expected['resident_policy']
        roles = resident_roles(policy)
        require(policy['host'] == boot.get('default_app') and set(roles) == set(apps),
                lane + ': first-adoption roles do not cover the exact installed inventory')
        for path, record in apps.items():
            wanted = {'host': 1, 'foreground': 2, 'legacy': None}[roles[path]]
            for storage, image_path, data in record['routes']:
                label = lane + '/' + image_path + ' ' + storage
                actual_role = resident_descriptor(elf_file(data, label), label, required=wanted is not None)
                require(actual_role == wanted,
                        label + ': first adoption cannot reclassify the compiled application')
        native_spec = selected[lane].get('native_metadata', {})
        require(native_spec.get('descriptor_sha256') == expected['native_descriptor_sha256'],
                lane + ': first-adoption native descriptor differs')
        native = checked_native(packages, native_spec['package'], native_spec['descriptor_sha256'])
        require(native['runtime_revision'] == expected['runtime_revision'] and
                native['runtime_version'] == expected['runtime_version'],
                lane + ': first-adoption resident Runtime differs')
        selected[lane]['resident_policy'] = {'before': None, 'after': copy.deepcopy(policy)}
        after, after_sd, _ = overlay(before, before_sd, selected[lane], elf, common, packages)
        products[lane] = {'before': before, 'before_sd': before_sd, 'after': after, 'after_sd': after_sd}
        adoption[lane] = {'inventory_sha256': actual, 'resident_policy': copy.deepcopy(policy),
                          'native_descriptor_sha256': native_spec['descriptor_sha256'],
                          'runtime_revision': native['runtime_revision'],
                          'runtime_version': native['runtime_version']}
    groups = baseline['shared_apps']
    require(isinstance(groups, dict) and all(isinstance(lanes, dict) and set(lanes) == set(LANES)
                                           for lanes in groups.values()),
            'Invalid first-adoption shared identity groups')
    partial_groups = {name: {lane: paths[lane] for lane in ADOPTED} for name, paths in groups.items()}
    qualification = check_cohort(products, partial_groups, originals)
    require(not qualification['all_applications_resident'],
            'First-adoption baseline must retain its explicit legacy exceptions')
    selected['resident_ui'] = {'symbol_evidence': copy.deepcopy(evidence_spec),
                               'shared_apps': copy.deepcopy(groups)}
    qualification.update({
        'scope': 'Preserved historical Watch/Wave software composition; not a current live-product upgrade',
        'adoption': adoption,
        'qualified_lanes': list(ADOPTED),
        'complete_cohort_gate_required': True,
        'unqualified_lanes': ['x4'],
        'product_admission': False,
        'hardware_tested': False,
        'home_build_receipt_sha256': digest((home / 'build.json').read_bytes()),
        'baseline_scope': baseline.get('scope'),
    })
    return selected, qualification
