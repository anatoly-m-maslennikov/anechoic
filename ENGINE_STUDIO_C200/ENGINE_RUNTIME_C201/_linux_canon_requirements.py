"""Select the locked Python wheels for the Linux Canon compiler."""

import argparse
import sys
import tomllib
from pathlib import Path


def _wheel(package):
    wheels = [
        wheel
        for wheel in package["wheels"]
        if wheel["url"].endswith("-py3-none-any.whl")
        or (
            "-cp314-cp314-manylinux" in wheel["url"]
            and wheel["url"].endswith("_aarch64.whl")
        )
    ]
    if len(wheels) != 1:
        raise ValueError(
            f"Expected exactly one locked Linux ARM64 wheel for {package['name']}"
        )
    return wheels[0]


def requirements(lock):
    with lock.open("rb") as source:
        packages = tomllib.load(source)["package"]
    pending = ["pydantic"]
    selected = {}
    while pending:
        name = pending.pop()
        if name in selected:
            continue
        matches = [package for package in packages if package["name"] == name]
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one locked package for {name}")
        package = matches[0]
        selected[name] = _wheel(package)
        for dependency in package.get("dependencies", []):
            if set(dependency) != {"name"}:
                raise ValueError(
                    f"Unexpected conditional dependency for {name}"
                )
            pending.append(dependency["name"])
    return tuple(
        f"{name} @ {wheel['url']} --hash={wheel['hash']}"
        for name, wheel in sorted(selected.items())
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lock", type=Path)
    args = parser.parse_args()
    try:
        print(*requirements(args.lock), sep="\n")
    except (OSError, ValueError, TypeError, KeyError) as error:
        sys.exit(f"Linux Canon requirements: {error}")


if __name__ == "__main__":
    main()
