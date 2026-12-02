# Security Practices

## Credentials
- Never commit AWS credentials or secrets to the repository
- Use AWS Secrets Manager or Systems Manager Parameter Store for sensitive data
- Run `gitleaks` locally before pushing. CI doesn't run it.

## IAM
- Follow the principle of least privilege for all IAM roles and policies
- Avoid `*` resource ARNs where possible — scope to specific resources
- Prefer AWS managed policies over inline policies when appropriate
- Use conditions to restrict access (e.g., `aws:SourceAccount`, `aws:SourceArn`)

## Networking
- Validate that security groups have appropriate ingress/egress restrictions
- Avoid `0.0.0.0/0` ingress rules unless explicitly required and documented
- Use VPC endpoints where possible to avoid public internet traffic

## Cleanup and ownership checks
- When code decides whether a resource is "ours" before it deletes or changes it (a reaper,
  a cleanup Lambda, a test teardown), base the check on a property that an IAM condition can
  also enforce, such as a resource tag (`aws:ResourceTag/...`) or a name prefix in the
  resource ARN. Then the IAM policy can grant the delete only on resources that pass the same
  check, and a bug in the code can't delete someone else's resources.

## Scanning Tools
These run locally. CI runs ShellCheck (through `make validate`) and none of the others.
- `gitleaks` — secret detection
- `cfn_nag` — CloudFormation security analysis
- `bandit` — Python security linting
- `shellcheck` — shell script analysis
- `hadolint` — Dockerfile linting
