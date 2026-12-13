#!/usr/bin/env python3
"""Collect locally built packages without accepting wrong-ABI binaries."""
import argparse
import hashlib
import pathlib
import shutil
import subprocess


def fields(path):
    def get(field):
        return subprocess.check_output(["dpkg-deb", "-f", str(path), field], text=True).strip()
    return tuple(get(field) for field in ("Package", "Version", "Architecture"))


def collect(source, destination, arch):
    packages = sorted(source.rglob("*.deb"))
    if not packages:
        raise ValueError(f"No built packages for {arch}")
    for package in packages:
        metadata = fields(package)
        if metadata[2] not in (arch, "all"):
            raise ValueError(f"Wrong ABI: {package} {metadata}")
        target = destination / package.name
        if target.exists():
            if fields(target) != metadata:
                raise ValueError(f"Conflicting package: {target}")
            # Architecture-independent packages can be built by multiple builders.
            # Deterministically retain the first locally built copy.
            if metadata[2] == "all":
                continue
            if hashlib.sha256(target.read_bytes()).digest() != hashlib.sha256(package.read_bytes()).digest():
                raise ValueError(f"Conflicting same-ABI package: {target}")
        else:
            shutil.copyfile(package, target)
    print(f"Collected {len(packages)} package files for {arch}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=pathlib.Path)
    p.add_argument("destination", type=pathlib.Path)
    p.add_argument("arch", choices=("aarch64", "arm", "i686", "x86_64"))
    a = p.parse_args()
    collect(a.source, a.destination, a.arch)
