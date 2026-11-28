#!/usr/bin/env python3
"""Generate data/sample_outputs/*.txt for ClawHunt #3171 (S2-INFRA-016).

Runs the terraform-validate equivalent on each env and on a prod copy
with deletion_protection=false, and writes the verbatim outputs.
Re-running must reproduce the committed files byte for byte.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.validate import validate_env  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "sample_outputs"


def write(name: str, lines: list[str]) -> None:
    (OUT / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {name}")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for env in ("dev", "test", "prod"):
        ok, lines = validate_env(ROOT / "envs" / env)
        write(f"validate-{env}.txt", lines + [f"exit_code={0 if ok else 1}"])
    # AC 3 negative sample: prod with deletion_protection=false must fail.
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(ROOT / "modules", Path(tmp) / "modules")
        prod_copy = Path(tmp) / "envs" / "prod"
        shutil.copytree(ROOT / "envs" / "prod", prod_copy)
        tfvars = prod_copy / "terraform.tfvars.example"
        text = tfvars.read_text(encoding="utf-8")
        text = text.replace("deletion_protection   = true",
                            "deletion_protection   = false")
        tfvars.write_text(text, encoding="utf-8")
        ok, lines = validate_env(prod_copy)
        # Normalise the throwaway temp path so the sample is byte-stable.
        lines = [ln.replace(str(prod_copy), "envs/prod") for ln in lines]
        write("validate-prod-deletion-protection-false.txt",
              lines + [f"exit_code={0 if ok else 1}"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
