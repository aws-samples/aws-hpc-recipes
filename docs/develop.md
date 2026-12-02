# Developing Recipes

## Makefile

Most project build processes are defined and controlled in the top-level Makefile. There are three main targets you should be aware of for day-to-day use.
* `build`: Iterate through the recipes and run their default `make build` target.
* `test`: Iterate through the recipes and run their default `make test` target.
* `deploy`: This is the main target you as a recipe developer will care about. It drives the workflow for synchronizing the contents of the repository out to an S3 bucket. By default, it's configured to deploy to the project's S3 bucket, but that can be overridden with environment variables. You will need to do so as a contributor as you will not have access to the projet's deployment assets. 

## Deploy recipes to your own S3 bucket

First, create an S3 bucket. This should be dedicated to your work with the HPC recipes library as it will contain world-readable files. 

You can configure the destination and path for your HPC recipes library deployment as follows:
* Set `HPCDK_TAG` to the branch name you are deploying from
* Set `HPCDK_S3_BUCKET` to the name of your personal bucket
* Set `AWS_PROFILE` to choose AWS CLI credentials. The Makefile defines `HPCDK_PROFILE`, but the `deploy` target doesn't pass it to the AWS CLI.

Here's an example:

`HPCDK_TAG=develop HPCDK_S3_BUCKET=MYDEVBUCKET AWS_PROFILE=yakshaver make deploy`

Always set `HPCDK_S3_BUCKET` and `HPCDK_TAG`. Without them, `make deploy` syncs to `s3://aws-hpc-recipes/main/`, the public prefix, with `--delete`. It uploads every file under an `assets/` directory in your working tree, including untracked and git-ignored files, so check `git status --ignored recipes` first.

This will use AWS credentials from the local profile nicknamed "yakshaver" to deploy assets found under the `recipes` directory to:
* AWS S3 HTTP URL - https://MYDEVBUCKET.s3.us-east-2.amazonaws.com/develop/
* AWS S3 protocol - s3://MYDEVBUCKET/develop/

