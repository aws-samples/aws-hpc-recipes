# DLAMI for PCS (ImageBuilder)

Keep a custom AMI current with [EC2 Image Builder](https://docs.aws.amazon.com/imagebuilder/). This recipe adds [Pyxis](https://github.com/NVIDIA/pyxis) and [Enroot](https://github.com/NVIDIA/enroot) to the [AWS PCS-ready DLAMI](https://docs.aws.amazon.com/pcs/latest/userguide/working-with_ami_pcs-ready-dlami.html), and rebuilds the image when the PCS service team publishes a new release.

## Overview

The PCS service team publishes the PCS-ready DLAMI, an Ubuntu 24.04 image based on the [Deep Learning Base AMI](https://docs.aws.amazon.com/dlami/latest/devguide/overview-base.html). It includes the NVIDIA driver, CUDA, EFA, the PCS agent, every Slurm version that PCS supports, and EFS utilities. It doesn't include application software. You add that in your own AMI, built on top of the PCS-ready DLAMI.

This recipe is an example of that pattern. It adds Pyxis and Enroot, so Slurm jobs can run containers with `srun --container-image`. The same pipeline, schedule, SSM publishing, rebuild trigger, and lifecycle policy work for any software you want to add. Replace or add Image Builder components to change what goes into the image.

**What you get:**

- Two AMI pipelines, Ubuntu 24.04 on x86_64 and on arm64
- Each AMI has everything in the PCS-ready DLAMI, plus:
  - Enroot 4.2.1, configured for a multi-user cluster
  - Pyxis 0.24.0, compiled separately for each Slurm version in the image
  - The NVIDIA persistence daemon turned on at boot, if the parent image has it
  - The CloudWatch agent and SSM agent, installed if the parent image doesn't have them
- Manual builds, scheduled builds (weekly or monthly), or automatic rebuilds when a new PCS-ready DLAMI is published
- Optional publishing of AMI IDs to SSM Parameter Store
- Optional lifecycle policy to deprecate old AMIs. Deprecated AMIs still work with existing PCS clusters.

**AMIs produced:**

| AMI Name | OS | Architecture |
|----------|-----|--------------|
| `dlami-for-pcs-pyxis-ubuntu2404-x86_64` | Ubuntu 24.04 | x86_64 |
| `dlami-for-pcs-pyxis-ubuntu2404-arm64` | Ubuntu 24.04 | arm64 |

## Architecture

```mermaid
flowchart TB
    subgraph MainStack[Main Stack - Your PCS Region]
        subgraph Components[ImageBuilder Components]
            C1[Enroot]
            C2[Pyxis, one build per Slurm version]
            C3[NVIDIA persistence daemon]
            C4[CloudWatch + SSM Agents]
        end

        subgraph Recipes[Image Recipes]
            R1[Ubuntu 24.04 x86_64]
            R2[Ubuntu 24.04 arm64]
        end

        subgraph Pipelines[Image Pipelines]
            P1[Pipeline 1: x86_64]
            P2[Pipeline 2: arm64]
        end

        Components --> Recipes
        R1 --> P1
        R2 --> P2

        AMIs[(Built AMIs)]
        P1 --> AMIs
        P2 --> AMIs

        subgraph Optional[Optional Features]
            SSM_Lambda[Lambda: SSM Update]
            SSM_Params[(SSM Parameters)]
            Lifecycle[Lifecycle Policy]
        end

        AMIs --> SSM_Lambda
        SSM_Lambda --> SSM_Params
        Lifecycle -->|deprecates old| AMIs
    end

    subgraph TriggerStack[Trigger Stack - us-west-2]
        SNS[PCS-ready DLAMI release SNS topic]
        SQS[SQS Queue]
        TriggerLambda[Lambda: Trigger]
        SNS --> SQS
        SQS --> TriggerLambda
    end

    subgraph Inputs[Build Triggers]
        User((Manual))
        Schedule[Scheduled: Weekly/Monthly]
        PCS_SSM[PCS-ready DLAMI SSM parameters]
    end

    PCS_SSM -->|read at each build| Pipelines
    User --> Pipelines
    Schedule --> Pipelines
    TriggerLambda -->|cross-region| Pipelines

    subgraph PCS[PCS Cluster]
        CNG[Compute Node Groups]
    end

    AMIs --> CNG
    SSM_Params -.-> CNG
```

## Quick Start

### 1. Deploy the stack (about 5 minutes)

Deploy in the **same Region where you run PCS**. The pipelines build AMIs in the stack's Region.

```shell
aws cloudformation create-stack \
    --region us-east-2 \
    --capabilities CAPABILITY_IAM \
    --stack-name dlami-for-pcs \
    --template-url https://aws-hpc-recipes.s3.us-east-1.amazonaws.com/main/recipes/pcs/dlami_for_pcs_imagebuilder/assets/dlami-for-pcs.yaml
```

Or use the [CloudFormation console](https://console.aws.amazon.com/cloudformation) with this template URL:
```
https://aws-hpc-recipes.s3.us-east-1.amazonaws.com/main/recipes/pcs/dlami_for_pcs_imagebuilder/assets/dlami-for-pcs.yaml
```

### 2. Build an AMI

Builds are manual by default. To start a build:

```shell
# Get the pipeline ARN (example: x86_64)
PIPELINE_ARN=$(aws cloudformation describe-stacks \
    --region us-east-2 \
    --stack-name dlami-for-pcs \
    --query "Stacks[0].Outputs[?OutputKey=='PipelineUbuntu2404X8664Arn'].OutputValue" \
    --output text)

# Start the build
aws imagebuilder start-image-pipeline-execution --region us-east-2 --image-pipeline-arn $PIPELINE_ARN
```

Or use the [Image Builder console](https://console.aws.amazon.com/imagebuilder/home#/pipelines): select a pipeline, then choose **Actions**, **Run pipeline**.

### 3. Get the AMI ID

```shell
aws ec2 describe-images \
    --region us-east-2 \
    --owners self \
    --filters "Name=name,Values=dlami-for-pcs-pyxis-*" \
    --query 'Images[*].{Name:Name,ImageId:ImageId,Created:CreationDate}' \
    --output table
```

### 4. Use the AMI in a cluster

Set the AMI ID on a PCS compute node group. Use the PCS console, the `--ami-id` option of `aws pcs create-compute-node-group` or `aws pcs update-compute-node-group`, or the `AmiId` property of `AWS::PCS::ComputeNodeGroup` in CloudFormation. The cluster can use any Slurm version that PCS supports, because Pyxis is built for each one.

### 5. Run a container

Connect to the login node and run:

```shell
srun -N 1 --container-image=ubuntu:24.04 cat /etc/os-release
```

Your home directory is mounted in the container by default, so the job can read and write your files:

```shell
srun -N 1 --container-image=ubuntu:24.04 ls ~
```

To run a container without your home directory, add `--no-container-mount-home`:

```shell
srun -N 1 --container-image=ubuntu:24.04 --no-container-mount-home ls ~
```

On a GPU instance, the Enroot NVIDIA hook makes the GPUs available in the container:

```shell
srun -N 1 --gpus=1 --container-image=nvidia/cuda:13.0.0-base-ubuntu24.04 nvidia-smi
```

For multi-node MPI jobs in containers, add `--mpi=pmix`. The PCS Slurm build includes PMIx, and the recipe turns on the Enroot hook that passes the PMIx settings into the container.

## Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `SemanticVersion` | `1.0.0` | Version for ImageBuilder recipes and components (format: X.Y.Z). Increase it when you change a component. |
| `BuildSchedule` | `Manual` | Build frequency: `Manual`, `Weekly` (Sundays 00:00 UTC), or `Monthly` (1st of the month) |
| `PublishToSsm` | `false` | Publish AMI IDs to [SSM Parameter Store](https://docs.aws.amazon.com/systems-manager/latest/userguide/systems-manager-parameter-store.html) |
| `SsmParameterPrefix` | `/dlami-for-pcs` | Prefix for SSM parameters (for example, `/dlami-for-pcs/ubuntu2404/x86_64/latest`) |
| `EnableLifecyclePolicy` | `false` | Deprecate old AMIs |
| `LifecycleDeprecateAfterWeeks` | `4` | Deprecate AMIs older than this many weeks (1-52) |

## Scheduled Builds

To rebuild on a schedule, deploy with a build schedule:

```shell
aws cloudformation create-stack \
    --region us-east-2 \
    --capabilities CAPABILITY_IAM \
    --stack-name dlami-for-pcs \
    --parameters \
        ParameterKey=BuildSchedule,ParameterValue=Weekly \
        ParameterKey=PublishToSsm,ParameterValue=true \
        ParameterKey=EnableLifecyclePolicy,ParameterValue=true \
    --template-url https://aws-hpc-recipes.s3.us-east-1.amazonaws.com/main/recipes/pcs/dlami_for_pcs_imagebuilder/assets/dlami-for-pcs.yaml
```

This configuration:
- Rebuilds both AMIs every Sunday at midnight UTC
- Publishes the AMI IDs to SSM parameters
- Deprecates AMIs older than 4 weeks. They remain usable, but are hidden from searches.

Each build starts from the newest PCS-ready DLAMI. The image recipes give the parent image as `ssm:<parameter>`, so Image Builder reads the PCS-ready DLAMI SSM parameter when each build starts.

## SSM Parameter Publishing

Set `PublishToSsm=true` to publish the AMI IDs to [SSM Parameter Store](https://docs.aws.amazon.com/systems-manager/latest/userguide/systems-manager-parameter-store.html) after each successful build. Your infrastructure code can then refer to the newest AMI by parameter name.

**SSM parameter paths:**
- `/dlami-for-pcs/ubuntu2404/x86_64/latest`
- `/dlami-for-pcs/ubuntu2404/arm64/latest`

Change the prefix with `SsmParameterPrefix`.

**Use in CloudFormation:**
```yaml
# Resolves to the newest built AMI when the stack is created or updated
AmiId: '{{resolve:ssm:/dlami-for-pcs/ubuntu2404/x86_64/latest}}'
```

**Get the value with the AWS CLI:**
```shell
aws ssm get-parameter --name /dlami-for-pcs/ubuntu2404/x86_64/latest --query 'Parameter.Value' --output text
```

## Auto-Rebuild on PCS-ready DLAMI Releases

The PCS service team announces each PCS-ready DLAMI release on a public SNS topic, `arn:aws:sns:us-west-2:265886551188:pcs-ready-dlami-release-notifications`. A release can bring a new driver, a new PCS agent, or a new Slurm version. You can deploy an optional trigger stack that starts your pipelines when a release is published.

**Architecture:**
```
PCS-ready DLAMI release SNS topic (us-west-2) → SQS queue → Lambda → your Image Builder pipelines
```

**Deploy the trigger stack** in `us-west-2`, where the SNS topic is:

```shell
# Set your main stack's Region and name
REGION=us-east-2
STACK_NAME=dlami-for-pcs

aws cloudformation create-stack \
    --region us-west-2 \
    --capabilities CAPABILITY_IAM \
    --stack-name dlami-update-trigger \
    --template-url https://aws-hpc-recipes.s3.us-east-1.amazonaws.com/main/recipes/pcs/dlami_for_pcs_imagebuilder/assets/dlami-update-trigger.yaml \
    --parameters \
        ParameterKey=TargetRegion,ParameterValue=${REGION} \
        ParameterKey=PipelineUbuntu2404X8664Arn,ParameterValue=$(aws cloudformation describe-stacks --region ${REGION} --stack-name ${STACK_NAME} --query "Stacks[0].Outputs[?OutputKey=='PipelineUbuntu2404X8664Arn'].OutputValue" --output text) \
        ParameterKey=PipelineUbuntu2404Arm64Arn,ParameterValue=$(aws cloudformation describe-stacks --region ${REGION} --stack-name ${STACK_NAME} --query "Stacks[0].Outputs[?OutputKey=='PipelineUbuntu2404Arm64Arn'].OutputValue" --output text)
```

The trigger stack starts both pipelines in your Region each time a message arrives.

**Cleanup:** Delete the trigger stack before you delete the main stack:
```shell
aws cloudformation delete-stack --region us-west-2 --stack-name dlami-update-trigger
```

## AMI Lifecycle Management

With weekly or event-driven builds, AMIs accumulate. Turn on lifecycle management to deprecate old ones:

```shell
--parameters ParameterKey=EnableLifecyclePolicy,ParameterValue=true
```

**How it works:**
- AMIs older than `LifecycleDeprecateAfterWeeks` are marked as **deprecated**.
- Deprecated AMIs **still work**. PCS compute node groups can still launch instances from them.
- Deprecated AMIs don't appear in EC2 console searches or `describe-images` results. Use `--include-deprecated` to see them.
- At least 1 AMI always stays visible, regardless of age.

**To also delete old AMIs** and their snapshots, add a DELETE rule in the [Image Builder lifecycle policies console](https://console.aws.amazon.com/imagebuilder/home#/lifecyclePolicies). The DELETE action supports age-based and count-based filters.

## Stack Outputs

| Output | Description |
|--------|-------------|
| `PipelineUbuntu2404X8664Arn` | x86_64 pipeline ARN |
| `PipelineUbuntu2404Arm64Arn` | arm64 pipeline ARN |
| `SsmParameterUbuntu2404X8664` | SSM parameter path for the x86_64 AMI (when enabled) |
| `SsmParameterUbuntu2404Arm64` | SSM parameter path for the arm64 AMI (when enabled) |
| `LifecyclePolicyArn` | Lifecycle policy ARN (when enabled) |

## Cost Estimate

| Item | Cost |
|------|------|
| Each build | EC2 (c6i.4xlarge or c7g.4xlarge class) and EBS for the length of the build |
| AMI storage | EBS snapshots of a 100 GB root volume for each AMI |
| SSM parameters | Standard parameters have no charge |
| Lambda (SSM updates, trigger) | One short invocation for each build or release |

**Tips:** Use `Manual` builds if you don't need frequent updates. Turn on the lifecycle policy to deprecate (or delete) old AMIs and reduce snapshot storage costs.

## Troubleshooting

| Problem | Solution |
|---------|----------|
| Build fails to resolve the parent image | The PCS-ready DLAMI may not be available in your Region. Check `aws ssm get-parameter --name /aws/service/pcs/ami/dlami-base-ubuntu2404/x86_64/latest/ami-id`. |
| Build fails during component installation | Check [CloudWatch Logs](https://console.aws.amazon.com/cloudwatch/home#logsV2:log-groups$3FlogGroupNameFilter$3D$252Faws$252Fimagebuilder) under `/aws/imagebuilder/`. The build instance needs internet access (NAT gateway or internet gateway) to download Enroot and Pyxis from GitHub. |
| Enroot checksum check fails | The downloaded `.deb` doesn't match the pinned SHA-256 value. Check the values in the Enroot component against the Enroot release. |
| SSM parameters not updating after build | Check that `PublishToSsm=true`. Check the Lambda logs at `/aws/lambda/<stack-name>-ssm-update`. |
| Stack deletion fails | Cancel any running pipeline executions first. You may need to delete the AMIs that the pipelines created. |
| Release trigger not firing | The trigger stack must be in `us-west-2`. Check the Lambda logs at `/aws/lambda/<trigger-stack-name>-trigger`. |
| `"Include" failed in file /etc/slurm/plugstack.conf` in Slurm logs | Expected on PCS. Slurm still loads the plugins from the active version's `plugstack.conf.d/` directory. |
| `srun: unrecognized option '--container-image'` | Pyxis didn't load for the cluster's Slurm version. Check that `/etc/aws/pcs/scheduler/slurm-<version>/plugstack.conf.d/pyxis.conf` exists on the node. |

## Additional Details

### How Pyxis is built for each Slurm version

A SPANK plugin such as Pyxis must be compiled against the Slurm release that loads it. The PCS-ready DLAMI has several Slurm versions under `/opt/aws/pcs/scheduler/`, and PCS activates the one that matches your cluster when the instance starts. The Pyxis component follows [Install SPANK plugins on AWS PCS](https://docs.aws.amazon.com/pcs/latest/userguide/spank_install.html) and [Configure SPANK plugins on AWS PCS](https://docs.aws.amazon.com/pcs/latest/userguide/spank_configure.html) in the *AWS PCS User Guide*:

- It compiles Pyxis once for each `/opt/aws/pcs/scheduler/slurm-<version>/include` directory.
- It installs each build to `/opt/pyxis/slurm-<version>/`.
- It writes `pyxis.conf` to `/etc/aws/pcs/scheduler/slurm-<version>/plugstack.conf.d/`.

The component reads the version list from the image, so a PCS-ready DLAMI release with a new Slurm version gets a matching Pyxis build without template changes.

### Enroot configuration

The recipe writes `/etc/enroot/enroot.conf` based on the example in the [Pyxis setup guide](https://github.com/NVIDIA/pyxis/wiki/Setup):

| Setting | Value | Why |
|---------|-------|-----|
| `ENROOT_RUNTIME_PATH` | `/run/enroot/user-$(id -u)` | Working files on tmpfs |
| `ENROOT_CACHE_PATH` | `/var/lib/enroot/cache/group-$(id -g)` | Image layer cache on the root volume, kept across jobs |
| `ENROOT_DATA_PATH` | `/tmp/enroot-data/user-$(id -u)` | Container root file systems |
| `ENROOT_MOUNT_HOME` | `y` | Home directories are mounted in containers. Add `--no-container-mount-home` to a job to leave them out. The Pyxis example uses `n`. |

On instance types with local NVMe storage, the DLAMI mounts it at `/opt/dlami/nvme`. To put the cache and container file systems there, change `ENROOT_CACHE_PATH` and `ENROOT_DATA_PATH` in the Enroot component, and the matching lines in `/etc/tmpfiles.d/enroot.conf`.

### Instance health checks

AWS PCS [instance health checks](https://docs.aws.amazon.com/pcs/latest/userguide/cng-instance-health-checks.html) for GPU nodes need Slurm 26.05 or later, PCS agent 1.6.0-1 or later, DCGM 4, and the NVIDIA persistence daemon. The PCS-ready DLAMI provides the Slurm version, the agent, and DCGM. This recipe turns on `nvidia-persistenced` at boot. Turn on health checks in the compute node group configuration.

### Update the pinned versions

- **Enroot:** In `EnrootInstallerComponent`, change `ENROOT_VERSION` and the four SHA-256 values. Get the values from the `.deb` files on the [Enroot releases page](https://github.com/NVIDIA/enroot/releases).
- **Pyxis:** In `PyxisInstallerComponent`, change `PYXIS_VERSION` and `PYXIS_COMMIT`. Get the commit with `git ls-remote https://github.com/NVIDIA/pyxis refs/tags/v<version>`.
- Increase `SemanticVersion` when you update the stack, so Image Builder creates new component and recipe versions.

### Source AMIs

| Architecture | SSM Parameter |
|--------------|---------------|
| x86_64 | `/aws/service/pcs/ami/dlami-base-ubuntu2404/x86_64/latest/ami-id` |
| arm64 | `/aws/service/pcs/ami/dlami-base-ubuntu2404/arm64/latest/ami-id` |

### Extending This Recipe

- **Add other software:** Add an `AWS::ImageBuilder::Component` and list it in both image recipes.
- **Multi-Region distribution:** Change the `DistributionConfig*` resources. See [Distribute AMIs to specific AWS Regions](https://docs.aws.amazon.com/imagebuilder/latest/userguide/distribute-ami-regions.html).
- **Cross-account sharing:** Add `LaunchPermissionConfiguration` to the distribution configurations. See [Share AMIs with specific AWS accounts](https://docs.aws.amazon.com/imagebuilder/latest/userguide/cross-account-dist.html).

## See Also

- [AWS PCS-ready DLAMI](https://docs.aws.amazon.com/pcs/latest/userguide/working-with_ami_pcs-ready-dlami.html)
- [AWS PCS documentation](https://docs.aws.amazon.com/pcs/)
- [Pyxis](https://github.com/NVIDIA/pyxis) and [Enroot](https://github.com/NVIDIA/enroot)
- [EC2 Image Builder User Guide](https://docs.aws.amazon.com/imagebuilder/)
- [Image Builder lifecycle management](https://docs.aws.amazon.com/imagebuilder/latest/userguide/manage-image-lifecycles.html)
