"""Check recipes against the Slurm versions that AWS PCS supports.

Reads config/slurm-versions.yml and reports:
- a SlurmVersion parameter whose AllowedValues or Default include an
  end-of-support version
- a SlurmVersion parameter that doesn't offer the newest supported version
- byo_login sackd unit files for end-of-support versions, or missing for a
  supported version

Recipes listed in strict_recipes fail the check. Other recipes get advisory
warnings.
"""
import datetime
import sys
from pathlib import Path

import yaml

from . import utils

ROOT = utils.RECIPES.parent
CONFIG = ROOT / "config" / "slurm-versions.yml"


class _Loader(yaml.SafeLoader):
    """SafeLoader that keeps numbers as strings (26.05 must not become 26.05 float
    and 25.10 must not become 25.1) and ignores CloudFormation tags."""


_Loader.yaml_implicit_resolvers = {
    k: [(tag, rx) for tag, rx in v if tag not in ("tag:yaml.org,2002:float", "tag:yaml.org,2002:int")]
    for k, v in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)


def load_versions(today=None):
    today = today or datetime.date.today()
    cfg = yaml.safe_load(CONFIG.read_text())
    supported, eol = [], set(str(v) for v in cfg.get("end_of_support", {}))
    for ver, info in cfg.get("supported", {}).items():
        end = info.get("end_of_support") if info else None
        if end and end < today:
            eol.add(str(ver))
        else:
            supported.append(str(ver))
    supported.sort(key=lambda v: [int(p) for p in v.split(".")])
    return supported, eol, set(cfg.get("strict_recipes", []))


def recipe_of(path):
    rel = path.relative_to(utils.RECIPES).parts
    return f"{rel[0]}/{rel[1]}"


def check_templates(supported, eol):
    findings = []  # (recipe, message)
    newest = supported[-1]
    for path in sorted(utils.RECIPES.rglob("assets/**/*.y*ml")):
        try:
            doc = yaml.load(path.read_text(), Loader=_Loader)
        except Exception:
            continue
        if not isinstance(doc, dict):
            continue
        param = (doc.get("Parameters") or {}).get("SlurmVersion")
        if not isinstance(param, dict):
            continue
        rel = path.relative_to(ROOT)
        allowed = [str(v) for v in (param.get("AllowedValues") or [])]
        default = param.get("Default")
        old = [v for v in allowed if v in eol]
        if old:
            findings.append((recipe_of(path), f"{rel}: SlurmVersion allows end-of-support version(s) {', '.join(old)}"))
        if default is not None and str(default) in eol:
            findings.append((recipe_of(path), f"{rel}: SlurmVersion default {default} is past end of support"))
        if allowed and newest not in allowed:
            findings.append((recipe_of(path), f"{rel}: SlurmVersion doesn't offer {newest}, the newest supported version"))
    return findings


def check_byo_login(supported, eol):
    findings = []
    assets = utils.RECIPES / "pcs" / "byo_login" / "assets"
    if not assets.is_dir():
        return findings
    for ver in supported:
        if not (assets / f"slurm-{ver}-sackd.service").exists():
            findings.append(("pcs/byo_login", f"recipes/pcs/byo_login/assets: no slurm-{ver}-sackd.service for supported Slurm {ver}"))
    for unit in sorted(assets.glob("slurm-*-sackd.service")):
        ver = unit.name[len("slurm-"):-len("-sackd.service")]
        if ver in eol:
            findings.append(("pcs/byo_login", f"{unit.relative_to(ROOT)}: Slurm {ver} is past end of support"))
    return findings


def main():
    supported, eol, strict = load_versions()
    findings = check_templates(supported, eol) + check_byo_login(supported, eol)
    errors = [m for r, m in findings if r in strict]
    warnings = [m for r, m in findings if r not in strict]
    for m in errors:
        print(f"ERROR {m}")
    for m in warnings:
        print(f"advisory {m}")
    if errors:
        print(f"Slurm version check failed: {len(errors)} error(s). Supported: {', '.join(supported)}.")
        sys.exit(1)
    print(f"Slurm version check passed (supported: {', '.join(supported)}; {len(warnings)} advisory warning(s)).")


if __name__ == "__main__":
    main()
