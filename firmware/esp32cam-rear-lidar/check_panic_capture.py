#!/usr/bin/env python3
"""Guard the optional panic hook against exact SDK bytes and the actual ELF.

No SDK bytes are changed. A successful source compile alone is insufficient:
the finished image must route the SDK call to the IRAM wrapper and from there
to the original handler, with all wrapper literals/storage in internal memory.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess

SDK_FILES = {
    "qio_opi/include/sdkconfig.h": "09b7ecccbd4960d49aa9aacc57662c7982221c3f49bc500c663bf117afe78fdd",
    "qio_opi/libesp_system.a": "e618e0fc82ba95afd3d556cd9d76e8e4c2e3159f257947a7810ff7076afd92bb",
    "include/esp_system/include/esp_private/panic_internal.h": "bb7ca825c1814d71cdf123e8e6d749d21cb7200f0d7979d5b119997af533e821",
    "include/xtensa/include/xtensa/xtensa_context.h": "a833937d99b2c5147e2836203643590ad2c717b2b406be31388a5a9a3c5c4aca",
    "include/xtensa/include/esp_private/panic_reason.h": "1914f206aada675166888b931e74d94b49b2d1d0e2e4d5240c84c3b86b71029d",
    "include/soc/esp32s3/include/soc/soc.h": "5c350c05f1474164c1898275fce1fa1835aeb1e3a70fcaed9c8ccfa3703f1ad7",
}
STORAGE = {
    "_ZN17rover_diagnostics10panicArmedE": (0x3FC88000, 0x3FD00000, 4),
    "_ZN17rover_diagnostics9panicBusyE": (0x3FC88000, 0x3FD00000, 4),
    "_ZN17rover_diagnostics12panicBindingE": (0x3FC88000, 0x3FD00000, 4),
    "_ZN17rover_diagnostics13panicRetainedE": (0x50000000, 0x50002000, 124),
}
IRAM = (0x40370000, 0x403E0000)


def validate_sdk(framework, board=None):
    if board is not None and (board.get("build.mcu") != "esp32s3" or
                              board.get("build.arduino.memory_type") != "qio_opi"):
        raise ValueError("Panic capture requires the reviewed ESP32-S3/qio_opi ABI")
    sdk = Path(framework) / "tools/sdk/esp32s3"
    for name, digest in SDK_FILES.items():
        if hashlib.sha256((sdk / name).read_bytes()).hexdigest() != digest:
            raise ValueError("Unreviewed panic SDK bytes: " + name)
    return sdk


class Elf32:
    """Small read-only ELF32 reader; no third-party dependency in build gates."""
    def __init__(self, path):
        self.data = Path(path).read_bytes()
        h = struct.unpack_from("<16sHHIIIIIHHHHHH", self.data)
        if h[0][:7] != b"\x7fELF\x01\x01\x01" or h[2] != 94 or h[11] != 40:
            raise ValueError("Expected little-endian Xtensa ELF32")
        self.kind = h[1]
        self.sections = [struct.unpack_from("<IIIIIIIIII", self.data, h[6] + i * h[11])
                         for i in range(h[12])]
        self.symbols = {}
        for section in self.sections:
            if section[1] != 2:
                continue
            strings = self.sections[section[6]]
            for pos in range(section[4], section[4] + section[5], section[9]):
                name, value, size, info, other, index = struct.unpack_from("<IIIBBH", self.data, pos)
                start = strings[4] + name
                name = self.data[start:self.data.index(b"\0", start)].decode()
                if name and (info & 15) != 4:
                    self.symbols.setdefault(name, []).append((value, size, index, info))

    def symbol(self, name):
        matches = [s for s in self.symbols.get(name, []) if s[2] != 0]
        if len(matches) != 1:
            raise ValueError("Expected one defined symbol: " + name)
        return matches[0]

    def word(self, address):
        for section in self.sections:
            if section[1] == 1 and section[3] <= address <= section[3] + section[5] - 4:
                return struct.unpack_from("<I", self.data, section[4] + address - section[3])[0]
        raise ValueError("Literal is not stored in ELF: " + hex(address))


def validate_object(path, nm):
    undefined = {line.split()[-1] for line in subprocess.check_output(
        [str(nm), "-u", str(path)], text=True).splitlines() if line.strip()}
    if undefined != set(STORAGE) | {"__real_esp_panic_handler"}:
        raise ValueError("Panic hook acquired an unreviewed dependency: " + repr(sorted(undefined)))
    obj = Elf32(path)
    wrapper = obj.symbol("__wrap_esp_panic_handler")
    if obj.kind != 1 or not wrapper[1] or not (obj.sections[wrapper[2]][2] & 4):
        raise ValueError("Expected an executable wrapper object")
    return wrapper[1]


def function_calls(elf, path, objdump, name, require_internal_literals=False):
    start, size, _, _ = elf.symbol(name)
    # This Xtensa objdump truncates --disassemble=name when literals precede
    # the function in a merged output section. Use the exact symbol span.
    output = subprocess.check_output([str(objdump), "-d", "--start-address=" + hex(start),
                                      "--stop-address=" + hex(start + size), str(path)], text=True)
    instructions = []
    for line in output.splitlines():
        match = re.match(r"\s*([0-9a-f]+):\s+[0-9a-f]+\s+(\S+)\s*(.*)", line)
        if match:
            instructions.append((int(match[1], 16), match[2], match[3]))
    calls, literals = [], []
    for i, (_, op, args) in enumerate(instructions):
        if op == "l32r":
            match = re.match(r"a\d+,\s*([0-9a-f]+)", args)
            if not match:
                raise ValueError("Unrecognized literal instruction")
            address = int(match[1], 16)
            if require_internal_literals and not IRAM[0] <= address <= IRAM[1] - 4:
                raise ValueError("Panic wrapper literal escaped IRAM")
            literals.append(address)
        if op.startswith("callx"):
            if not i or instructions[i-1][1] != "l32r":
                raise ValueError("Unreviewed indirect call sequence in " + name)
            match = re.match(r"(a\d+),\s*([0-9a-f]+)", instructions[i-1][2])
            if not match or match[1] != args.strip():
                raise ValueError("Indirect call register changed in " + name)
            calls.append(elf.word(int(match[2], 16)))
        elif re.fullmatch(r"call(?:0|4|8|12)", op):
            calls.append(int(args.split()[0], 16))
    return calls, literals


def validate_link(path, object_path, toolchain):
    toolchain = Path(toolchain)
    size = validate_object(object_path, toolchain / "xtensa-esp32s3-elf-nm")
    elf = Elf32(path)
    if elf.kind != 2:
        raise ValueError("Post-link proof requires an executable ELF")
    wrapper = elf.symbol("__wrap_esp_panic_handler")
    original = elf.symbol("esp_panic_handler")
    if not IRAM[0] <= wrapper[0] <= IRAM[1] - wrapper[1] or not wrapper[1]:
        raise ValueError("Panic wrapper escaped IRAM")
    if original[0] == wrapper[0] or not original[1]:
        raise ValueError("Original SDK panic handler missing")
    storage = {}
    for name, (low, high, expected_size) in STORAGE.items():
        value, actual_size, _, _ = elf.symbol(name)
        if actual_size != expected_size or not low <= value <= high - actual_size:
            raise ValueError("Panic storage escaped its reviewed memory: " + name)
        storage[name] = hex(value)
    objdump = toolchain / "xtensa-esp32s3-elf-objdump"
    calls, literals = function_calls(elf, path, objdump, "__wrap_esp_panic_handler", True)
    if calls != [original[0]]:
        raise ValueError("Wrapper must call only the original handler, exactly once")
    callers, _ = function_calls(elf, path, objdump, "panic_handler")
    if callers.count(wrapper[0]) != 1 or original[0] in callers:
        raise ValueError("SDK panic boundary did not resolve through the wrapper")
    return {"schema": 1, "elf_sha256": hashlib.sha256(elf.data).hexdigest(),
            "wrapper": hex(wrapper[0]), "wrapper_object_bytes": size,
            "original": hex(original[0]), "storage": storage,
            "internal_literal_count": len(literals),
            "sdk_call_wrapped": True, "only_call_is_original_handler": True,
            "sdk_sha256": SDK_FILES}


if "Import" in globals():
    Import("env")
    platform = env.PioPlatform()
    validate_sdk(platform.get_package_dir("framework-arduinoespressif32"), env.BoardConfig())
    env.AppendUnique(LINKFLAGS=["-Wl,--wrap=esp_panic_handler"])

    def verify_finished_image(source, target, env):
        elf = Path(str(target[0]))
        receipt = validate_link(elf, Path(env.subst("$BUILD_DIR")) / "src/rover_panic_hook.cpp.o",
                                Path(platform.get_package_dir("toolchain-xtensa-esp32s3")) / "bin")
        elf.with_name("panic-capture-link.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print("Panic SDK boundary, IRAM code/literals and RTC/DRAM storage guards passed")

    env.AddPostAction("$BUILD_DIR/${PROGNAME}.elf", verify_finished_image)
elif __name__ == "__main__":
    core = Path(os.environ.get("PLATFORMIO_CORE_DIR", str(Path.home() / ".platformio")))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--framework", type=Path, default=core / "packages/framework-arduinoespressif32")
    parser.add_argument("--toolchain", type=Path, default=core / "packages/toolchain-xtensa-esp32s3/bin")
    parser.add_argument("--elf", type=Path)
    parser.add_argument("--object", type=Path)
    args = parser.parse_args()
    validate_sdk(args.framework)
    if bool(args.elf) != bool(args.object):
        parser.error("Supply both --elf and --object")
    print(json.dumps(validate_link(args.elf, args.object, args.toolchain) if args.elf else
                     {"schema": 1, "sdk_verified": True, "sha256": SDK_FILES}, indent=2))
