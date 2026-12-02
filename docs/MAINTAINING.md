# Maintaining HPC Recipes

How the repository is released, tested and kept current. Read it before you merge or release
anything. Facts about AWS PCS behavior that recipes depend on are in [PCS-NOTES.md](PCS-NOTES.md).

## Where the code lives and how it is released

- The primary repository is an internal GitLab project. `.gitlab-ci.yml` defines its pipeline.
- The public repository, `aws-samples/aws-hpc-recipes` on GitHub, is a mirror of `main` only.
  The `mirror-to-github` CI job force-pushes `main` to GitHub after every change to `main`.
- GitHub's `develop` branch is not mirrored and is intentionally stale. Don't reconcile or
  force-push it.
- Work flows **feature branch, then `develop`, then `main`**. Merging `develop` into `main` is the
  release.
- **Merge requests target `develop`.** GitLab defaults a new merge request to `main`, so change
  the target, or open the merge request from a link that sets it:
  `.../-/merge_requests/new?merge_request[source_branch]=<branch>&merge_request[target_branch]=develop`.
  If `main` gets ahead of `develop`, open a merge request from `main` to `develop`.
- When a pull request is merged on GitHub `main`, bring it back: fetch the GitHub remote,
  fast-forward your local `main`, push `main` to GitLab, then merge `main` into `develop`.

## Staging and the asset buckets

The `deploy-job` CI job copies every `recipes/*/assets/` directory to S3 on each push:

| Branch | Bucket and prefix |
|---|---|
| `main` | `s3://aws-hpc-recipes/main/recipes/` (public launch links and docs point here) |
| any other branch | `s3://aws-hpc-recipes-dev/<branch>/recipes/` |

To test a branch, launch the template from the dev bucket and set the stack parameters
`HpcRecipesS3Bucket=aws-hpc-recipes-dev` and `HpcRecipesBranch=<branch>`, so nested stacks and
node lifecycle action scripts also come from the branch. Branch names must not contain `/`.

**Don't run `make deploy` to stage a branch.** CI already does it, from what git tracks.
`make deploy` syncs every file under any `assets/` directory in your working tree, including
untracked and git-ignored files (for example a local `terraform.tfvars` or an unreleased
recipe), with `--acl public-read` and `--delete`. With no variables set, its target is
`s3://aws-hpc-recipes/main/`, the public prefix. It also ignores `HPCDK_PROFILE`, because the
target passes no `--profile`.

The copy uses `aws s3 sync --delete`, so a file removed from `assets/` disappears from the
bucket. Before you remove or rename an asset, search for links to it, including in the AWS PCS
User Guide.

## Ownership

Many recipes were contributed by people outside the maintainers. Before you change a recipe,
check who owns it:

```bash
python -m scripts.recipe_owners pcs/byo_login
```

`metadata.yml` authors are not always complete, so the command also prints commit counts. Don't
include changes to someone else's recipe in your branch. Send the author the change instead.
`config/slurm-versions.yml` lists the recipes that the maintainers own (`strict_recipes`).

## Review bar

Before you merge a recipe change:

1. `make validate` passes. It checks structure, metadata, partition safety, embedded snippets,
   Slurm versions, ShellCheck and cfn-lint. See [TESTING.md](TESTING.md).
2. For new or substantially changed infrastructure code, run two IaC scanners as well:
   - `checkov -d <recipe>/assets --framework cloudformation --compact --quiet`
   - `cfn_nag_scan --input-path <recipe>/assets`. Run it with Ruby 3.3. It fails on Ruby 4.0,
     because its `kwalify` dependency calls `StringScanner#peep`, which newer Ruby removed.

   Most findings on these teaching recipes are general hardening advice. Note the useful ones
   in the recipe's README instead of treating them as defects.
3. A live test for any change to behavior. Static checks pass on templates that don't work.
   The agent skills in [agents/skills/](agents/skills/) describe the loops:
   `test-recipe-stack` for whole stacks, `test-nla-script` for node lifecycle action scripts.

## Recurring work

| When | What |
|---|---|
| AWS PCS adds a Slurm version | Add it to `config/slurm-versions.yml`. Then `make validate` lists every recipe to update: `SlurmVersion` parameters, `hpc_ready_ami`, a `byo_login` sackd unit. |
| A Slurm version reaches AWS PCS end of support (end of May and end of November) | The Slurm version check starts failing on that date. Remove the version from recipes and from `supported` in `config/slurm-versions.yml`. |
| A change to `recipes/pcs/getting_started/assets/cluster.yaml` | The AWS PCS User Guide quotes it in `get-started-cfn-template-parts.xml`. Run `python -m scripts.check_doc_excerpts` (see [TESTING.md](TESTING.md)) and tell the User Guide writers what changed. |
| A new AWS PCS API field | The AWS CLI may print `null` for fields its bundled model doesn't know, even though the API returns them. Update the CLI before you conclude a setting didn't apply (`--debug` shows the raw response). |
| `requirements.txt` cfn-lint pin | Keep it current. Recent versions know the `AWS::PCS::*` schema, so a finding on a PCS template is real. |

## Writing recipe docs

- Recipes are examples to learn from and adapt. Don't describe them as production-ready, and
  don't add "not for production" warnings either.
- Follow [STYLE.md](STYLE.md).
