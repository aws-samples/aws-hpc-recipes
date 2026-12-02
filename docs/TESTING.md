# Testing & Validation

## Automated Validation (CI)

The GitLab CI pipeline runs these checks on every merge request:

### 1. Recipe Structure Validation (`scripts/validate_structure.py`)
Verifies every recipe directory contains the required files:
- `README.md`, `metadata.yml`, `Makefile`, `assets/`, `docs/`, `tests/`

### 2. Metadata Validation (`scripts/validate_metadata.py`)
Checks that every `metadata.yml`:
- Contains all required fields (`name`, `version`, `description`, `tags`, `type`)
- Uses a valid namespace (defined in `config/metadata/values.yml`)
- Has a parseable semantic version
- Has a non-empty description and tags list

### 3. Partition Safety (`scripts/validate_partitions.py`)
Scans CloudFormation templates for hardcoded partition strings:
- `arn:aws:` without `${AWS::Partition}`
- Lines marked with `# partition-exception:` are excluded

### 4. Embedded snippets (`scripts/sync_snippets.py --check`)
Some templates embed the same code, such as the `PcsAMILookupFn` Lambda. The only copy you
edit is under `scripts/snippets/`. The check fails if an embedded copy differs. To update the
copies after you edit a snippet, run `python -m scripts.sync_snippets`.

### 5. Slurm versions (`scripts/validate_slurm_versions.py`)
Reads `config/slurm-versions.yml` (the Slurm versions AWS PCS supports, with end-of-support
dates) and checks `SlurmVersion` parameters and the `byo_login` sackd units:
- **Blocking** for the recipes in `strict_recipes`: an end-of-support version in
  `AllowedValues` or `Default`, a missing newest version, or a missing or stale sackd unit.
- **Advisory** for other recipes, whose authors maintain them.

A supported version counts as end of support once its date passes, so the check can start to
fail without a code change. Update `config/slurm-versions.yml` and the recipes when that happens.

### 6. ShellCheck (`scripts/validate_shellcheck.py`)
Runs [ShellCheck](https://github.com/koalaman/shellcheck) on recipe shell scripts with a two-tier policy:
- **Strict (blocking):** scripts under `recipes/pcs-scripts/` must pass cleanly.
- **Advisory (non-blocking):** scripts elsewhere are reported at `warning` severity but do not fail the build.

Vendored/generated scripts (e.g. under `.terraform/`) are skipped.

### 7. CloudFormation Linting (`cfn-lint`)
Runs `cfn-lint` on all `.yaml` and `.json` files under `assets/` directories.

## Running Validation Locally

```bash
# Run all validators
make validate

# Run individually
python -m scripts.validate_structure
python -m scripts.validate_metadata
python -m scripts.validate_partitions
python -m scripts.sync_snippets --check
python -m scripts.validate_slurm_versions
python -m scripts.validate_shellcheck   # set SHELLCHECK_OPTIONAL=1 to skip if shellcheck is not installed
```

## Manual Testing Checklist

Before submitting a recipe:
- [ ] Stack creates successfully in a clean account
- [ ] Stack deletes cleanly (no orphaned resources)
- [ ] Cross-region compatibility verified (if claimed)
- [ ] Quick-launch links work correctly
- [ ] Referenced AMIs exist in target regions

For recipes that deploy a PCS cluster or an Image Builder stack, the `test-recipe-stack`
agent skill runs this loop: stage the branch, create a tagged stack, check the change over
SSM, and delete the stack.

## Checking User Guide excerpts

The AWS PCS User Guide quotes some templates, for example `getting_started/assets/cluster.yaml`
in `get-started-cfn-template-parts.xml`. After you change a quoted template, check the excerpts:

```bash
python -m scripts.check_doc_excerpts --xml <path to the page XML> --template recipes/pcs/getting_started/assets/cluster.yaml
```

It prints each excerpt chunk that is no longer in the template, with the nearest template line.
