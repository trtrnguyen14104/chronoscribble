"""Print work-package status from the canonical coverage catalog."""
import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    catalog = root / "packages/contracts/work-packages.json"
    packages = json.loads(catalog.read_text(encoding="utf-8"))["workPackages"]
    print("| Work package | Phase | Coverage | Evidence |")
    print("|---|---|---|---|")
    for package in packages:
        links = ", ".join(f"[{Path(path).name}]({path})" for path in package.get("evidence", ()))
        print(f"| {package['id']} | {package['phase']} | {package['coverage']} | {links or '—'} |")


if __name__ == "__main__":
    main()
