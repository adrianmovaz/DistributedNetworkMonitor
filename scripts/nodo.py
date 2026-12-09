#!/usr/bin/env python3
"""Arranca un nodo usando wheels locales, sin instalar paquetes."""

import importlib
import platform
import re
import shutil
import sys
import zipfile
from pathlib import Path

REQUIRED = {"pysnmp": "pysnmp", "psutil": "psutil", "pyasn1": "pyasn1", "python-dotenv": "dotenv"}


def normalize_name(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def normalize_arch(machine):
    return {"amd64": "x86_64", "arm64": "aarch64"}.get(machine.lower(), machine.lower())


def compatible_wheel(filename, *, system=None, machine=None, version=None):
    system = sys.platform if system is None else system
    machine = normalize_arch(platform.machine() if machine is None else machine)
    version = sys.version_info[:2] if version is None else version
    parts = Path(filename).name.removesuffix(".whl").split("-")
    if not str(filename).endswith(".whl") or len(parts) not in (5, 6):
        return False
    python_tag, abi_tag, platform_tag = parts[-3:]
    current = f"{version[0]}{version[1]}"
    python_ok = any(
        tag in (f"py{version[0]}", f"py{current}", f"cp{current}")
        or (
            "abi3" in abi_tag.split(".")
            and re.fullmatch(r"cp\d{2,}", tag)
            and (int(tag[2]), int(tag[3:])) <= tuple(version)
        )
        for tag in python_tag.split(".")
    )
    abi_ok = any(
        tag == "none"
        or tag == f"cp{current}"
        or (
            tag == "abi3"
            and any(
                re.fullmatch(r"cp\d{2,}", py) and (int(py[2]), int(py[3:])) <= tuple(version)
                for py in python_tag.split(".")
            )
        )
        for tag in abi_tag.split(".")
    )
    if not python_ok or not abi_ok:
        return False
    for tag in platform_tag.split("."):
        if tag == "any":
            return True
        if system.startswith("linux"):
            family_ok = tag.startswith("manylinux")
        elif system == "win32":
            family_ok = tag.startswith("win")
        elif system == "darwin":
            family_ok = tag.startswith("macosx")
        else:
            family_ok = False
        arch_ok = any(
            tag.endswith("_" + arch)
            for arch in (
                {"x86_64", "amd64"}
                if machine == "x86_64"
                else {"aarch64", "arm64"}
                if machine == "aarch64"
                else {machine}
            )
        )
        if family_ok and (
            arch_ok
            or (
                system == "darwin"
                and tag.endswith("_universal2")
                and machine in {"x86_64", "aarch64"}
            )
        ):
            return True
    return False


def select_wheels(directory, **target):
    selected = {}
    for wheel in sorted(Path(directory).glob("*.whl")):
        if compatible_wheel(wheel.name, **target):
            name = normalize_name(wheel.name.split("-")[0])
            selected[name] = wheel
    return selected


def missing_dependencies():
    missing = []
    for name, module in REQUIRED.items():
        try:
            importlib.import_module(module)
        except (ImportError, OSError):
            missing.append(name)
    return missing


def prepare(root):
    version = f"{sys.version_info.major}{sys.version_info.minor}"
    destination = (
        root / ".nodo" / f"{sys.platform}-{normalize_arch(platform.machine())}-py{version}"
    )
    if (destination / ".complete").is_file():
        return destination
    wheels = root / "wheels"
    if not wheels.is_dir():
        missing = missing_dependencies()
        if missing:
            raise RuntimeError("Faltan dependencias: " + ", ".join(missing))
        return None
    selected = select_wheels(wheels)
    missing = REQUIRED.keys() - selected.keys()
    if missing:
        raise RuntimeError("Faltan wheels compatibles: " + ", ".join(sorted(missing)))
    temporary = destination.with_name(destination.name + ".tmp")
    if temporary.exists():
        shutil.rmtree(temporary)
    temporary.mkdir(parents=True)
    try:
        for wheel in selected.values():
            with zipfile.ZipFile(wheel) as archive:
                archive.extractall(temporary)
            for data in temporary.glob("*.data"):
                for category in ("purelib", "platlib"):
                    library = data / category
                    if library.is_dir():
                        shutil.copytree(library, temporary, dirs_exist_ok=True)
        (temporary / ".complete").touch()
        if destination.exists():
            shutil.rmtree(destination)
        temporary.rename(destination)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return destination


def main():
    if sys.version_info < (3, 10):
        print("Error: se requiere Python 3.10 o posterior.", file=sys.stderr)
        return 1
    root = Path(__file__).resolve().parent.parent
    try:
        extracted = prepare(root)
        if extracted:
            sys.path.insert(0, str(extracted))
        sys.path.insert(0, str(root / "src"))
        missing = missing_dependencies()
        if missing:
            raise RuntimeError("No se pudieron cargar: " + ", ".join(missing))
    except (RuntimeError, OSError, zipfile.BadZipFile) as exc:
        print(
            f"Error: {exc}. Equipo: {sys.platform}/{platform.machine()}, "
            f"Python {sys.version_info.major}.{sys.version_info.minor}. "
            "Ejecuta scripts/preparar_usb.sh en un equipo con Internet "
            "y copia la carpeta completa.",
            file=sys.stderr,
        )
        return 1
    from network_monitor.agent import main as agent_main

    return agent_main(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
