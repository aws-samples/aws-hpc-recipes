---
name: test-nla-script
description: End-to-end live test of a PCS Node Lifecycle Action (NLA) script from this repo. Use when asked to test, verify, or debug an NLA script in recipes/pcs-scripts/ (e.g. node_lifecycle_demo) on a real cluster — it publishes the script to the dev S3 bucket, points a throwaway node group's NLA at the dev URL, waits for a fresh instance, verifies the effect over SSM, and iterates.
---

# Testing a PCS Node Lifecycle Action script end-to-end

This skill encodes the manual QA loop for exercising a Node Lifecycle Action (NLA)
script on a live AWS PCS cluster. It is a **publish → provision → verify → iterate**
loop with explicit, pollable checkpoints at every step.

Use it when the goal is "prove this NLA script actually does its job on a real node,"
not just that it passes `shellcheck`/`make test`.

## Safety guardrails (read first — these are hard rules)

- This operates on **live AWS resources on a shared cluster**. Prefer a least-privilege
  profile over an admin one. Confirm before any write that is hard to reverse.
- **Never modify the shared `login` or `compute-1` node groups.** All testing happens on
  a dedicated throwaway group you create and delete.
- **Get explicit user confirmation before**: (a) any IAM change (adding/removing a policy
  on the instance role), (b) creating or deleting a node group, (c) terminating an instance.
  State the resource and the impact each time.
- Force `onError: CONTINUE` for *every* action during testing — even scripts whose
  production setting is `TERMINATE` (e.g. `prepare-hpc-node`). A `TERMINATE` failure kills
  the instance before you can read the root-only logs. Restore the documented `onError`
  only in the committed example JSON, never in the test node group.
- The `aws-hpc-recipes-dev/<branch>/` prefix is disposable; do not treat it as durable.

## Inputs to gather before starting

| Input | Example / default | Notes |
|---|---|---|
| Script filename | `apply-node-name-tag-v1.0.0.sh` | Under `recipes/pcs-scripts/<recipe>/assets/` |
| Recipe path | `recipes/pcs-scripts/node_lifecycle_demo` | |
| Dev branch | `test_nla_scripts` | **No `/` characters.** Cut from `develop`, never test on `develop`/`main` directly. |
| Cluster id | `pcs_abc123def4` | An existing test cluster you may change |
| Region | `us-west-2` | Cluster's region (NOT the bucket region). |
| Profile | your test-account profile | Least-privilege preferred. |
| Test node group name | `nla-test` | Throwaway. |
| Instance type | `c7gd.xlarge` | Must match AMI arch (arm64 DLAMI → Graviton). Pick a type that actually exercises the script (e.g. instance-store NVMe type for `setup-local-scratch`). |
| Per-script assertions | see "Verification recipes" below | What proves the script worked. |

## Bucket / URL facts (fixed)

- Non-`main` branch push → GitLab CI syncs `recipes/**/assets/**` to
  `s3://aws-hpc-recipes-dev/<branch>/recipes/...`, region **`us-east-1`**.
- Dev HTTPS URL (host is always `s3.us-east-1`, regardless of cluster region):
  ```
  https://aws-hpc-recipes-dev.s3.us-east-1.amazonaws.com/<branch>/recipes/pcs-scripts/<recipe>/assets/<script>
  ```
- The CI remote is the internal GitLab project (`origin`). Pushing to GitHub does NOT publish.

## Step 1 — Publish to the dev bucket

1. Ensure the working tree is clean or intentionally staged. If unrelated edits are
   in flight, commit/stash them so the test publish is isolated.
2. Cut the test branch off `develop` (once): `git checkout develop && git checkout -b <branch>`.
3. If you edited the script, regenerate checksums and validate:
   ```bash
   cd recipes/pcs-scripts/<recipe> && make checksums && make test
   ```
   (`make test` runs shellcheck + the checksum-currency gate. A stale `.sha256` fails it.)
4. Commit, then push to the CI remote:
   ```bash
   git push -u origin <branch>
   ```
5. Poll the dev URL until CI has published the current bytes. Compare the remote sha256
   to the local one so you never test a stale object:
   ```bash
   URL="https://aws-hpc-recipes-dev.s3.us-east-1.amazonaws.com/<branch>/recipes/pcs-scripts/<recipe>/assets/<script>"
   for i in $(seq 1 30); do
     remote=$(curl -fsSL "$URL" 2>/dev/null | shasum -a 256 | awk '{print $1}')
     local=$(shasum -a 256 recipes/pcs-scripts/<recipe>/assets/<script> | awk '{print $1}')
     [ "$remote" = "$local" ] && { echo "published+current"; break; }
     echo "waiting for CI ($i)…"; sleep 20
   done
   ```

## Step 2 — Provision a throwaway node group pointed at the dev URL

1. Clone the shared login group's networking/AMI/LT/instance-profile so the test group
   is valid. Discover them once:
   ```bash
   aws pcs get-compute-node-group --cluster-identifier <cluster> \
     --compute-node-group-identifier <login-cng-id> --region <region> --profile <profile>
   ```
2. Build the NLA JSON to a temp file. **Every action `onError: CONTINUE`.** Point each
   `scriptLocation` at the dev URL. Example (single script):
   ```json
   {
     "scriptCachingPolicy": "CACHE_ONCE",
     "stages": { "nodeBootstrapped": [
       { "name": "test", "scriptSource": { "scriptLocation": "<dev-url>" },
         "arguments": [], "onError": "CONTINUE", "executionPolicy": "EVERY_BOOT" }
     ]}
   }
   ```
3. Create the group (confirm with user first):
   ```bash
   aws pcs create-compute-node-group --cluster-identifier <cluster> \
     --compute-node-group-name nla-test --region <region> --profile <profile> \
     --subnet-ids <subnet> --custom-launch-template id=<lt-id>,version=<v> \
     --iam-instance-profile-arn <profile-arn> --ami-id <ami> \
     --instance-configs instanceType=<type> \
     --scaling-configuration minInstanceCount=1,maxInstanceCount=1 \
     --node-lifecycle-actions file:///tmp/nla-test.json
   ```
4. Record the group `modifiedAt`, then poll to `ACTIVE`:
   ```bash
   aws pcs get-compute-node-group --cluster-identifier <cluster> \
     --compute-node-group-identifier <nla-test-id> --region <region> --profile <profile> \
     --query 'computeNodeGroup.{s:status,m:modifiedAt}'
   ```
5. Find the **new** instance — one whose `LaunchTime` is after `modifiedAt` and is `running`.
   This is the critical checkpoint: NLA config only affects newly launched instances.
   ```bash
   aws ec2 describe-instances --region <region> --profile <profile> \
     --filters "Name=tag:aws:pcs:compute-node-group-id,Values=<nla-test-id>" \
               "Name=instance-state-name,Values=running" \
     --query 'Reservations[].Instances[].{Id:InstanceId,Launch:LaunchTime}' --output json
   ```

## Step 3 — Verify over SSM

The default DLAMI user is `ubuntu`. NLA logs are **root-only** at
`/var/log/amazon/pcs/lifecycle/actions/nodeBootstrapped/<script>.log` (+ `executor.log`).

Run assertions with `AWS-RunShellScript` and poll for the result:
```bash
CMD=$(aws ssm send-command --region <region> --profile <profile> \
  --instance-ids <instance-id> --document-name "AWS-RunShellScript" \
  --parameters commands='["<shell here>"]' \
  --query 'Command.CommandId' --output text)
sleep 5
aws ssm get-command-invocation --region <region> --profile <profile> \
  --command-id "$CMD" --instance-id <instance-id> \
  --query '{status:Status,out:StandardOutputContent,err:StandardErrorContent}' --output json
```
Always dump the action log too, to confirm the script hit its success path (not a
best-effort warning/skip path that also exits 0):
```bash
sudo cat /var/log/amazon/pcs/lifecycle/actions/nodeBootstrapped/<script>.log
```

**Key distinction:** several scripts (`apply-node-name-tag`, `setup-local-scratch`)
degrade to `exit 0` when a prerequisite (awscli, nvme-cli) or resource (NVMe device,
IAM permission) is missing. "Exit 0" ≠ "did its job." Assert the *effect*, and read the
log to confirm it did not take the skip path.

## Step 4 — Iterate on failure

1. Edit the script locally.
2. `make checksums && make test` in the recipe dir.
3. Commit and `git push origin <branch>`; re-run Step 1's URL-currency poll.
4. Force a fresh instance so the new NLA config/script is applied. Either:
   - update the group's `--node-lifecycle-actions` (bumps `modifiedAt`, triggers DRAIN), or
   - terminate the current test instance (confirm first) and let the group relaunch.
5. Re-run Step 3.

## Step 5 — Cleanup (always)

1. Delete the test node group (confirm with user):
   ```bash
   aws pcs delete-compute-node-group --cluster-identifier <cluster> \
     --compute-node-group-identifier <nla-test-id> --region <region> --profile <profile>
   ```
2. Remove any temporary IAM policy you added (see Verification recipes).
3. Leave or delete the dev branch/bucket prefix — it is disposable.

## Verification recipes (node_lifecycle_demo scripts)

### apply-node-name-tag-v1.0.0.sh
- **Prereq:** `awscli` in AMI + `ec2:CreateTags` on the instance role. The stock
  `AWSPCS-*-role` lacks CreateTags — add a temp inline policy BEFORE the instance launches
  (confirm with user), remove it in cleanup:
  ```bash
  aws iam put-role-policy --role-name <role> --policy-name TempCreateTagsForNlaTest \
    --policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":"ec2:CreateTags","Resource":"*"}]}' --profile <profile>
  # cleanup:
  aws iam delete-role-policy --role-name <role> --policy-name TempCreateTagsForNlaTest --profile <profile>
  ```
- **Assert:** the instance's `Name` tag equals its `PCS_NODE_ID`:
  ```bash
  aws ec2 describe-instances --instance-ids <id> --region <region> --profile <profile> \
    --query 'Reservations[].Instances[].Tags[?Key==`Name`].Value' --output text
  ```
  And the action log shows "Tag applied successfully." (not the "create-tags failed" path).

### prepare-hpc-node-v1.0.0.sh
- Args in the example: `--nofile 131072 --memlock unlimited --disable-thp` (somaxconn default 65535).
- **Assert** (over SSM):
  ```bash
  cat /etc/security/limits.d/99-hpc.conf          # nofile/nproc/memlock lines present
  sysctl net.core.somaxconn                        # = 65535
  cat /sys/kernel/mm/transparent_hugepage/enabled  # shows [never] if --disable-thp
  ```
  `ulimit -n` reflects nofile only in a fresh login shell (pam_limits), so check the
  drop-in file content as the primary signal.

### setup-local-scratch-v1.0.0.sh
- **Requires an instance-store NVMe type** (e.g. `c7gd.xlarge`, not `c7g.xlarge`) and
  `nvme-cli` in the AMI. On a non-NVMe type it correctly no-ops (exit 0) with nothing to assert.
- **Assert** (over SSM):
  ```bash
  lsblk; blkid                          # instance-store device formatted (ext4)
  mount | grep /scratch                 # mounted with expected fstype
  stat -c '%a' /scratch                 # mode 1777
  ```
  Confirm the log shows "Found instance-store device" (not "No instance-store NVMe device found").

### set-cluster-motd-v1.0.0.sh (reference — already verified)
- **Assert:** `sudo su - ubuntu` shows the MOTD banner; `/etc/motd` and
  `/etc/profile.d/zz-pcs-motd.sh` exist with the cluster facts.
