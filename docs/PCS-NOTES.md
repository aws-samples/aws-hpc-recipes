# AWS PCS facts the recipes depend on

Behavior of AWS PCS, its AMIs and its tools that the recipes rely on, learned by building and
testing them. Most of it isn't in the AWS PCS User Guide, or wasn't when it was found. Each
item gives the date it was last checked. Check again before you rely on an old one.

## Images

**Sample AMIs** (checked 2026-12-02)
- One Amazon Linux 2023 AMI per architecture holds every supported Slurm version. You choose
  the version when you create the cluster. Names: `aws-pcs-sample_ami-al2023-<arch>-<timestamp>`.
- Older single-version AMIs are named `...-<arch>-slurm-<version>-<timestamp>`. They share
  the same prefix, so a lookup must discard names that contain `-slurm-`. The `-slurm-internal-`
  builds also contain it. The shared lookup code is `scripts/snippets/pcs_ami_lookup.py`.
- The single-version AMIs, including the Amazon Linux 2 ones (`aws-pcs-sample_ami-amzn2-*`),
  are no longer updated. The newest Amazon Linux 2 build is from 2026-07-02, and those AMIs
  deprecate on 2027-11-30. Don't select them.
- The sample AMI includes the prerequisites of the AWS-maintained node lifecycle action
  scripts: `lustre-client`, `amazon-efs-utils`, `nfs-utils`, `authselect`, `oddjob-mkhomedir`
  and `amazon-cloudwatch-agent` (checked 2026-08-03).
- The SSM and SSH user is `ec2-user`. Slurm commands need a login shell
  (`sudo -u ec2-user -i ...`). They aren't on the PATH of a non-interactive root shell.

**PCS-ready DLAMI** (checked 2026-12-02)
- Ubuntu 24.04, x86_64 and arm64. SSM parameters:
  `/aws/service/pcs/ami/dlami-base-ubuntu2404/{x86_64,arm64}/latest/ami-id`.
- Built on the Deep Learning Base OSS NVIDIA Driver GPU AMI. It adds the PCS agent, every
  supported Slurm version (PCS activates the one that matches the cluster at boot), and EFS
  utilities. It has no application software (no Pyxis or Enroot).
- The source DLAMI provides the NVIDIA driver, CUDA, DCGM, EFA, the Lustre client and the
  NVIDIA Container Toolkit. It mounts instance-store NVMe at `/opt/dlami/nvme` and doesn't
  ship `nvme-cli`.
- The SSM user is `ubuntu`. Slurm is under `/opt/aws/pcs/scheduler/slurm-<version>/`.
- Release notifications: SNS topic
  `arn:aws:sns:us-west-2:265886551188:pcs-ready-dlami-release-notifications`.
- Judge prerequisites on the PCS-ready DLAMI itself, not on the DLAMI it's built from. The
  source image lacks EFS utilities, and the PCS-ready image has them.

**Custom AMIs**
- SPANK plugins must be compiled for each Slurm version, against
  `/opt/aws/pcs/scheduler/slurm-<version>/include`, with configuration in
  `/etc/aws/pcs/scheduler/slurm-<version>/plugstack.conf.d/`. Slurm logs a harmless
  `"Include" failed in file /etc/slurm/plugstack.conf` error. `dlami_for_pcs_imagebuilder`
  does this for Pyxis.
- Image Builder recipes that should follow a "latest" SSM parameter must set the parent image
  as `ssm:<parameter>`, not `{{resolve:ssm:...}}`. See [CLOUDFORMATION.md](CLOUDFORMATION.md).

## Compute node groups

- **Instance profile names:** PCS rejects an instance profile unless both the IAM role and
  the instance profile names start with `AWSPCS-`. The error ("the role ARN is invalid")
  doesn't mention naming (checked 2026-09-25).
- **Instance settings** (checked 2026-12-02): with `LaunchTemplateMode: MANAGED` the node
  group needs no custom launch template. `AmiId` and `SecurityGroupIds` are required,
  `SshKeyName` is optional, and compute nodes require IMDSv2. Use `CUSTOM` mode for what
  instance settings don't cover: EFA network interfaces, placement groups, capacity
  reservations, block device mappings and instance metadata options (see `try_amd`).
- **Tags on PCS instances:** `aws:pcs:cluster-id`, `aws:pcs:compute-node-group-id` and
  `AWSPCSManaged=true`. Several clusters often share a VPC, so filter by
  `aws:pcs:cluster-id`, not by VPC.
- **Instance health checks** (checked 2026-12-02): need Slurm 26.05 or later, PCS agent
  1.6.0-1 or later, DCGM 4 and `nvidia-persistenced`. They don't work on Amazon Linux 2.
  Deep health checks need an NVIDIA GPU on every instance type in the group. The CloudFormation
  schema didn't include `InstanceHealthChecks` yet.

## Node lifecycle actions

- **In CloudFormation**, `AWS::PCS::ComputeNodeGroup` takes `NodeLifecycleActions` inline
  (PascalCase, unlike the CLI's camelCase JSON):

  ```yaml
  NodeLifecycleActions:
    ScriptCachingPolicy: CACHE_ONCE        # or REFRESH_ON_REBOOT
    Stages:
      NodeBootstrapped:                    # after PCS node setup, before slurmd starts
        - Name: mount-fsx-lustre           # ^[A-Za-z0-9][A-Za-z0-9 _-]*$, up to 64 characters
          ScriptSource:
            ScriptLocation: !Sub 's3://...'
          Arguments: ['--fsx-dns-name', !GetAtt FSx.DNSName]
          OnError: CONTINUE                # TERMINATE (default), STOP_SEQUENCE or CONTINUE
          ExecutionPolicy: EVERY_BOOT      # FIRST_BOOT_ONLY (default) or EVERY_BOOT
  ```

  Up to 20 actions per stage. They run in list order.
- **Script locations:** prefer `s3://`. Cross-Region `s3://` works with a current node agent
  (an early agent failed with `S3 get_object failed: service error`). The node needs only
  `s3:GetObject`, and the template needs no partition exception. Use
  `s3://${HpcRecipesS3Bucket}/${HpcRecipesBranch}/recipes/...` for scripts in this repo.
- **Script versions:** the AWS-maintained scripts in
  `s3://aws-pcs-repo-${AWS::Region}/aws-pcs-node-lifecycle-scripts/` are published as
  `<name>-v1.0.0.sh` and `<name>-v1-latest.sh`. Recipes use `-v1-latest` with no parameter,
  which takes fixes but not a breaking v2. Scripts from this repo (`recipes/pcs-scripts/`) are
  pinned to an exact version, because this repo controls their releases.
- **Environment variables** for scripts: `PCS_CLUSTER_ID`, `PCS_CLUSTER_NAME`,
  `PCS_COMPUTE_NODE_GROUP_ID`, `PCS_COMPUTE_NODE_GROUP_NAME`, `PCS_NODE_ID` and
  `PCS_IS_FIRST_BOOT` (1 on first boot, 0 on reboot). `PCS_NODE_ID` is the Slurm node name
  (for example `login-1`), which is the name peers resolve. There is no hostname variable.
- **No pre-termination stage.** Nodes can't clean up after themselves at shutdown. Cleanup must
  run outside the node.
- **Logs** are root-only, at
  `/var/log/amazon/pcs/lifecycle/actions/<stage>/<action name>.log` plus `executor.log`.
  File names keep the spaces from the action name, so quote paths. `configure-cloudwatch-logs`
  sends them to `/aws/pcs/<clusterId>/lifecycle`, one stream per instance and script.
- **"Exit 0" doesn't mean it worked.** Some scripts skip their work and exit 0 when a
  prerequisite is missing. `configure-efs-homes` exited 1 instead (observed 2026-08-03). Check
  the effect on the node.
- **Test settings:** use `OnError: CONTINUE` while testing, even for scripts that use
  `TERMINATE` in the recipe. Otherwise a failing node terminates before you can read its logs.

## Scheduler

- **Slurm versions** and their end-of-support dates are in `config/slurm-versions.yml`.
- **Slurm accounting** is supported in GovCloud (since about 2026-06-02). Older templates
  turned it off there. Remove that condition where you find it.
- **Network topology-aware scheduling:** the queue custom setting `Topology=network-tree`
  (Slurm 26.05 or later). PCS rejects it on earlier versions. It works only for instance types
  that EC2 instance topology supports (hpc6a, hpc7a, hpc7g, hpc8a, p4d, p5 and others). Other
  types get one switch per Availability Zone. See `try_amd` and `try_graviton`.
- **Split cost allocation data** (job-level costs in the Cost and Usage Report) has no
  CloudFormation or API setting. Clusters on Slurm 25.11 or later produce the data after the
  management account (or a standalone account) opts in.
- **Scheduler logs:** to read slurmctld and slurmrestd logs, set up vended log delivery with
  log type `PCS_SCHEDULER_LOGS`: create a log group, then `put-delivery-source` (the
  resource ARN is the cluster ARN), `put-delivery-destination` and `create-delivery`. Read
  these logs first when the scheduler returns an error you can't explain.
- **Slurm REST API and JWT identity** (observed 2026-08): Slurm 25.11 discards an incomplete
  identity claim.
  An empty `gecos` in the JWT `id` claim makes job submission fail with
  `1007 Protocol authentication error`, while `/ping` still works. See `rest_api_cognito`.
- **PCS manages the JWT settings:** `AuthAltParameters` accepts only `userclaimfield` (the
  error message when you set another key, observed 2026-08).

## Instance types

- **Graviton HPC** (checked 2026-12-02): `hpc7g` (Graviton3E) is the newest HPC-class
  Graviton instance, and there is no `hpc8g`. `hpc7g` is offered in us-east-1, eu-west-1 and
  ap-northeast-1. Graviton4 `c8g`, `m8g` and `r8g` support EFA only at 24xlarge, 48xlarge and
  the metal sizes.

## Testing lessons

- Test anything that configures per-node state with two nodes, not one. A boot-order race
  passed on one node and failed on the second node in the same group.
- When a stack has a cheap part and an expensive part, test the cheap part on its own first.
- Test IAM policies by assuming a role that carries only the policy, and making the real calls.
- Don't change a shared cluster's node role. Copy it to a new `AWSPCS-` role for the test.
- In SSM `send-command` scripts, keep parentheses out of `echo` strings (the shell fails with
  a syntax error), and pass multi-line scripts through a `file://` parameters JSON.
