---
name: test-recipe-stack
description: Live-test a CloudFormation recipe from this repo on a real stack. Use when asked to test, verify, or prove a change to a recipe template (getting_started, try_amd, try_graviton, rest_api_cognito, or any recipe that deploys a PCS cluster or Image Builder stack) before it merges. It stages the branch in the dev S3 bucket, confirms the staged file is the new version, creates a tagged test stack, waits in the background, runs checks on the cluster over SSM, and always deletes the stack.
---

# Live-test a recipe stack

The loop is **push, confirm staging, create, wait, check, delete**. Every step has a
check you can run. Do not call a template change tested until a stack built from the
staged file reached `CREATE_COMPLETE` and the checks for the change passed.

## Rules

- Test only on a feature branch with no `/` in its name. Never test on `develop` or `main`.
- Do **not** run `make deploy`. Pushing the branch stages it in
  `s3://aws-hpc-recipes-dev/<branch>/` through CI. `make deploy` uploads untracked and ignored
  files under `assets/` publicly, and by default targets the public `main` prefix with `--delete`.
- Tag every test stack `purpose=<short-test-name>`. Delete only stacks that carry that tag
  and that you created in this session. Read the tag back before you delete.
- Keep SSH closed: `ClientIpCidr=127.0.0.1/32`. Use SSM for shell access.
- Use the test account and Region the user named. If none was named, ask.

## Inputs

| Input | Example | Notes |
|---|---|---|
| Branch | `getting-started-drop-2505` | Pushed to origin |
| Template path | `recipes/pcs/getting_started/assets/cluster.yaml` | |
| Region | `us-east-2` | |
| Stack name | `gs-drop2505-test` | Short, unique |
| Parameters | `KeyName=<existing key>`, `SlurmVersion=25.11` | Always add `HpcRecipesS3Bucket=aws-hpc-recipes-dev` and `HpcRecipesBranch=<branch>` so nested stacks and scripts also come from the branch |
| What to check | "AMI lookup returns the multi-version AMI" | One or more observable facts, decided before the run |

## 1. Push and confirm staging

Push the branch. Then wait until the staged object exists **and** contains the change.
An object from an earlier push can already be there, so checking that it exists is not enough.

```bash
B=<branch>; T=<template path>
until aws s3 cp "s3://aws-hpc-recipes-dev/$B/$T" - 2>/dev/null | grep -q '<string only the new version has>'; do sleep 10; done
```

Run this with `run_in_background: true` (or a Monitor until-loop), not with foreground sleeps.

## 2. Create the stack

```bash
aws cloudformation create-stack --region "$R" --stack-name "$S" \
  --template-url "https://aws-hpc-recipes-dev.s3.amazonaws.com/$B/$T" \
  --parameters ParameterKey=HpcRecipesS3Bucket,ParameterValue=aws-hpc-recipes-dev \
               ParameterKey=HpcRecipesBranch,ParameterValue="$B" <other parameters> \
  --capabilities CAPABILITY_IAM CAPABILITY_NAMED_IAM CAPABILITY_AUTO_EXPAND \
  --tags Key=purpose,Value=<short-test-name>
```

Pick an existing key pair with `aws ec2 describe-key-pairs --region "$R"`.

## 3. Wait in the background

```bash
aws cloudformation wait stack-create-complete --region "$R" --stack-name "$S"
s=$(aws cloudformation describe-stacks --region "$R" --stack-name "$S" --query 'Stacks[0].StackStatus' --output text); echo "final=$s"
[ "$s" != CREATE_COMPLETE ] && aws cloudformation describe-stack-events --region "$R" --stack-name "$S" \
  --query 'StackEvents[?contains(ResourceStatus,`FAILED`)].[LogicalResourceId,ResourceStatusReason]' --output text | head
```

Run it with `run_in_background: true`. A PCS cluster stack takes 15 to 25 minutes. While
you wait, check resources that finish early (for example a custom resource's physical ID)
with `describe-stack-resource`.

## 4. Check the change

Run cluster checks over SSM on the login node. Run Slurm commands as `ec2-user` in a login
shell. Root's PATH under SSM has no Slurm commands (`scontrol: command not found`).

```bash
cat > /tmp/cmd.json <<'JSON'
{"commands":["sudo -u ec2-user -i bash -lc 'sinfo; scontrol show partition'"]}
JSON
CID=$(aws ssm send-command --region "$R" --instance-ids "$I" --document-name AWS-RunShellScript \
  --parameters file:///tmp/cmd.json --query Command.CommandId --output text)
until s=$(aws ssm get-command-invocation --region "$R" --command-id "$CID" --instance-id "$I" --query Status --output text 2>/dev/null); \
  [ "$s" = Success ] || [ "$s" = Failed ] || [ "$s" = TimedOut ]; do sleep 5; done
aws ssm get-command-invocation --region "$R" --command-id "$CID" --instance-id "$I" --query '[StandardOutputContent,StandardErrorContent]' --output text
```

Find the login instance with the `aws:pcs:compute-node-group-id` tag of the login node
group. Jobs that start compute nodes take several minutes. Give `srun` a `timeout`, and
give `send-command` a matching `--timeout-seconds`.

Record what you saw (command and output) in the report. A check that printed nothing is
not a pass.

## 5. Delete the stack

Always, also after a failure, once you have read the failure events:

```bash
aws cloudformation describe-stacks --region "$R" --stack-name "$S" --query 'Stacks[0].Tags' --output text   # confirm purpose tag
aws cloudformation delete-stack --region "$R" --stack-name "$S"
aws cloudformation wait stack-delete-complete --region "$R" --stack-name "$S"   # background
```

## Report

- Stack name, Region, template URL, and parameters
- Final status, and for each check: the command, the output, pass or fail
- Confirmation that the stack was deleted
- Anything you couldn't test (other partitions, opt-in Regions not enabled in the account)

## Shell notes (zsh)

The Bash tool runs zsh here. Unquoted `$var` doesn't split into words, and an unmatched
glob is an error. Use `for x in $(echo "$list" | tr '\t' '\n')`, `${=var}`, or `bash -c '...'`
for multi-step logic, and `git grep` instead of `grep --include=*.yaml`.
