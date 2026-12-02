# CloudFormation Rules

## Partition Safety (Enforced by CI)

All templates must work across AWS partitions: standard (`aws`), GovCloud (`aws-us-gov`), and China (`aws-cn`).

### ARNs — Never hardcode `arn:aws:`

```yaml
# WRONG — breaks in GovCloud and China
- arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore

# CORRECT — works everywhere
- !Sub arn:${AWS::Partition}:iam::aws:policy/AmazonSSMManagedInstanceCore
```

### Console URLs — Never hardcode `amazonaws.com`

```yaml
# WRONG
https://console.aws.amazon.com/cloudformation/home

# CORRECT
!Sub "https://console.${AWS::URLSuffix}/cloudformation/home"
```

The `scripts/validate_partitions.py` linter enforces these rules. It scans all YAML/JSON files under `assets/` for hardcoded partition strings.

### Known Exceptions

Some ARNs are genuinely partition-specific (e.g., SNS topics owned by AWS in a fixed region). Mark these with a comment:

```yaml
# partition-exception: AWS-owned SNS topic, only exists in us-west-2
TopicArn: arn:aws:sns:us-west-2:767397762724:dlami-updates
```

## Dynamic references resolve at deploy time

CloudFormation resolves `{{resolve:ssm:...}}` and `{{resolve:secretsmanager:...}}` once, when
the stack is created or updated. The value then stays fixed until the next stack update.
Anything that must pick up a newer value later needs the service's own run-time lookup:

```yaml
# WRONG: the pipeline rebuilds from the AMI that was current at stack creation
ParentImage: '{{resolve:ssm:/aws/service/pcs/ami/dlami-base-ubuntu2404/x86_64/latest/ami-id}}'

# CORRECT: Image Builder reads the parameter at the start of each build
ParentImage: 'ssm:/aws/service/pcs/ami/dlami-base-ubuntu2404/x86_64/latest/ami-id'
```

## Exclusions by partition, Region, or version

Conditions that turn a feature off in a partition, Region, or Slurm version go out of date
as AWS PCS adds support. For example, getting_started turned off Slurm accounting in GovCloud
for over a year after AWS PCS supported it there. When you edit a template that has such a
condition, check that the exclusion still holds before you keep, move, or reword it. Name
the reason and the date in a comment when you add one.

## Shared code

Code that several templates embed (such as the `PcsAMILookupFn` Lambda) has one source under
`scripts/snippets/`. Edit that file and run `python -m scripts.sync_snippets`. Don't edit an
embedded copy. `make validate` fails if a copy differs.

## Parameter Best Practices

- Use `AllowedValues` for enumerated choices
- Use `AllowedPattern` with `ConstraintDescription` for string validation
- Provide sensible `Default` values where possible
- Write clear `Description` for every parameter

## Output Best Practices

- Always output resource IDs, ARNs, and relevant console URLs
- Use `Export` for values consumed by other stacks
- Name exports with the stack name prefix to avoid collisions

## Common Patterns

- **Quick-launch links**: Use S3-hosted template URLs with region-specific console links
- **Conditions**: Use for optional resources or region-specific logic
- **DependsOn**: Use when implicit dependencies aren't sufficient
- **Nested stacks**: Reference other HPC recipe assets via their S3 URLs
