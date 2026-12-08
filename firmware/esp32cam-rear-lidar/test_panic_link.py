#!/usr/bin/env python3
"""Link the actual optional hook to actual pinned SDK panic objects, offline.

This is a non-runnable boundary fixture, NOT a firmware image. Only unrelated
SDK symbol addresses are supplied by a verified reference ELF. No partition or
binary is produced. The full production ELF must separately pass the same gate.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from check_panic_capture import Elf32, validate_link, validate_object, validate_sdk


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-elf", type=Path, required=True)
    parser.add_argument("--reference-sha256", required=True)
    parser.add_argument("--framework", type=Path,
                        default=Path.home()/".platformio/packages/framework-arduinoespressif32")
    parser.add_argument("--toolchain", type=Path,
                        default=Path.home()/".platformio/packages/toolchain-xtensa-esp32s3/bin")
    args = parser.parse_args()
    if hashlib.sha256(args.reference_elf.read_bytes()).hexdigest() != args.reference_sha256:
        raise ValueError("Reference ELF bytes differ from the recorded build")
    sdk = validate_sdk(args.framework)
    reference = Elf32(args.reference_elf)
    root = Path(__file__).resolve().parent
    tools = args.toolchain
    includes = [root/"gimbal/include", sdk/"qio_opi/include"] + [
        p for p in (sdk/"include").rglob("*") if p.is_dir() and p.name == "include"]
    compile_cmd = [str(tools/"xtensa-esp32s3-elf-g++"), "-std=gnu++11", "-O2",
                   "-mlongcalls", "-ffunction-sections", "-fdata-sections",
                   "-fno-exceptions", "-fno-rtti", "-Wall", "-Wextra", "-Werror"]
    for path in includes:
        compile_cmd += ["-I", str(path)]
    with tempfile.TemporaryDirectory(prefix="panic-link-not-firmware-") as directory:
        build = Path(directory)
        hook = build/"hook.o"
        subprocess.run(compile_cmd + ["-c", str(root/"gimbal/src/rover_panic_hook.cpp"),
                                      "-o", str(hook)], check=True)
        for name in ("panic.c.obj", "panic_handler.c.obj"):
            (build/name).write_bytes(subprocess.check_output([
                str(tools/"xtensa-esp32s3-elf-ar"), "p", str(sdk/"qio_opi/libesp_system.a"), name]))
        storage = build/"storage.cpp"
        storage.write_text('#include "rover_panic_record.h"\n#include <esp_attr.h>\n'
                           'namespace rover_diagnostics {\n'
                           'RTC_NOINIT_ATTR volatile rover_panic_record::Record panicRetained;\n'
                           'DRAM_ATTR volatile uint32_t panicArmed=0,panicBusy=0,panicBinding=0;\n}\n')
        subprocess.run(compile_cmd + ["-c", str(storage), "-o", str(build/"storage.o")], check=True)
        objects = [hook, build/"storage.o", build/"panic_handler.c.obj", build/"panic.c.obj"]
        undefined, defined = set(), set()
        for obj in objects:
            for line in subprocess.check_output([str(tools/"xtensa-esp32s3-elf-nm"), str(obj)], text=True).splitlines():
                fields = line.split()
                if len(fields) == 2 and fields[0] == "U": undefined.add(fields[1])
                elif len(fields) >= 3: defined.add(fields[-1])
        provides = ["PROVIDE(" + name + " = " + hex(reference.symbol(name)[0]) + ");"
                    for name in sorted(undefined - defined - {"__real_esp_panic_handler"})]
        script = """ENTRY(panicHandler)
SECTIONS {
 .iram0.text 0x403d0000 : { *(.iram1*.literal) *(.iram1*) }
 .flash.text 0x42f00000 : { *(.literal*) *(.text*) }
 .dram0.data 0x3fcf0000 : { *(.dram1*) *(.data*) *(.bss*) }
 .rtc_noinit 0x50000000 (NOLOAD) : { *(.rtc_noinit*) }
 .flash.rodata 0x3c800000 : { *(.rodata*) }
}
""" + "\n".join(provides)

        def link(name, text, wrapped=True):
            linker = build/(name+".ld"); linker.write_text(text)
            output = build/(name+".NOT_A_FIRMWARE.elf")
            flags = ["--wrap=esp_panic_handler"] if wrapped else ["--defsym=__real_esp_panic_handler=esp_panic_handler"]
            subprocess.run([str(tools/"xtensa-esp32s3-elf-ld"), "-T", str(linker)] + flags +
                           ["-o", str(output)] + [str(p) for p in objects], check=True)
            return output

        positive = link("wrapped", script)
        receipt = validate_link(positive, hook, tools)
        for name, text, wrapped in (("unwrapped", script, False),
                                    ("wrong_storage", script.replace("0x50000000", "0x3fce0000"), True)):
            negative = link(name, text, wrapped)
            try: validate_link(negative, hook, tools)
            except ValueError: pass
            else: raise AssertionError("Link guard accepted " + name)
        # An unintended flash/heap/log helper must be rejected before linking.
        bad = build/"extra_call.cpp"
        text = (root/"gimbal/src/rover_panic_hook.cpp").read_text()
        text = 'extern "C" void unreviewed_helper();\n' + text.replace(
            '  __real_esp_panic_handler(info);', '  unreviewed_helper();\n  __real_esp_panic_handler(info);')
        bad.write_text(text)
        subprocess.run(compile_cmd + ["-c", str(bad), "-o", str(build/"extra_call.o")], check=True)
        try: validate_object(build/"extra_call.o", tools/"xtensa-esp32s3-elf-nm")
        except ValueError: pass
        else: raise AssertionError("Object guard accepted an unreviewed helper")
        receipt.update({"qualification": "non_runnable_sdk_boundary_fixture_only",
                        "reference_elf_sha256": args.reference_sha256,
                        "negative_controls_rejected": ["unwrapped", "wrong_storage", "extra_helper"]})
        print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
