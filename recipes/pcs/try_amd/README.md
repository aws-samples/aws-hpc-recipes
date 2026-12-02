# Try AWS PCS with AMD-powered EC2 instances

## Info

This recipe launches a Slurm cluster on AWS Parallel Computing Service using Amazon EC2 hpc8a instances. These instances run on 5th Generation AMD EPYC processors, with simultaneous multithreading turned off so each vCPU maps to a physical core.

The high-performance queue uses `hpc8a.96xlarge` nodes. Each one has 192 cores, 768 GiB of memory, and up to 300 Gbps of Elastic Fabric Adapter (EFA) networking for the tightly coupled MPI traffic that HPC jobs generate. AWS reports up to 40% higher performance and 42% more memory bandwidth than the previous hpc7a generation, which helps with workloads such as computational fluid dynamics, crash and structural simulation, and weather modeling. The login node and the general-purpose queue use `c8a.xlarge` instances from the same AMD family.

The [References](#references) at the end link to the full specifications and the benchmark data behind these numbers.

## Pre-requisites

1. An active AWS account with an adminstrative user. To sign up for one if you do not have one, please see [Sign up for AWS and create an administrative user](https://docs.aws.amazon.com/pcs/latest/userguide/setting-up.html) in the AWS PCS user guide.
2. Sufficient Amazon EC2 service quota to launch the cluster. To check your quotas:
    * Navigate to the [AWS Service Quotas console](https://console.aws.amazon.com/servicequotas/home/services/ec2/quotas). 
    * Change to the **us-east-2** Region. 
    * Search for **Running On-Demand Standard (A, C, D, H, I, M, R, T, Z) instances**
    * Make sure your **Applied account-level quota value** is at least 16
    * Search for **Running On-Demand HPC instances**
    * Make sure your **Applied quota value** is at least 384 to run two HPC instances or 768 to run four HPC instances.
    * If either quota is too low, choose the **Request increase at account-level** option and wait for your request to be processed. Then, return to this exercise. 

## Create an AWS PCS cluster powered by AMD processors

Launch the cluster using AWS CloudFormation in `us-east-2` (Ohio, United States)

* [![Launch stack](../../../docs/media/launch-stack.svg)](https://console.aws.amazon.com/cloudformation/home?region=us-east-2#/stacks/create/review?stackName=try-amd-cfn&templateURL=https://aws-hpc-recipes.s3.us-east-1.amazonaws.com/main/recipes/pcs/try_amd/assets/cluster.cfn.yaml)
* Follow the instructions in the AWS CloudFormation console:
    * Under **Parameters**
        * (Optional) Customize the stack name
        * For **SlurmVersion**, choose one of the supported Slurm versions
        * For **ClientIpCidr**, either leave it as its default value or replace with a more restrictive CIDR range
        * Leave the parameters under **HPC Recipes configuration** as their default values.
    * Under **Capabilities and transforms**
        * Check all three boxes
    * Choose **Create stack**
* Monitor the status of your stack (e.g. **try-amd-cfn**). When its status is `CREATE_COMPLETE`, you can interact with the PCS cluster. 

## Interact with the PCS cluster

You can work with your new cluster using the AWS PCS console, or you can connect to its login node to run jobs and manage data. Your new CloudFormation stack can help you with this. In the [AWS CloudFormation console](https://console.amazonaws.com/cloudformation/home), choose the stack you have created. Then, navigate to the **Outputs** tab. 

There will be three URLs:
* **SshKeyPairSsmParameter** This link takes you to where you can download an SSH key that has been generated to enable SSH access to the cluster. See below `Extra: Connecting via SSH` to learn how to use this information.
* **PcsConsoleUrl** This is a link to the cluster you created, in the PCS console. Go here to explore the cluster, node group, and queue configurations. 
* **Ec2ConsoleUrl** This link takes you to a filtered view of the EC2 console that shows the instance(s) managed by the `login` node group. 

### Connect to the cluster

You can connect to your PCS cluster login node right in the browser. 
1. Navigate to the **Ec2ConsoleUrl** URL.
2. Select an instance and choose **Connect**.
3. On the **Connect to instance** choose **Session Manager**.
4. Click on the **Connect** button. You will be taken to a terminal session. 
5. Become the `ec2-user` user by typing `sudo su - ec2-user`

### Cluster design

There are two Slurm partitions on the system `small` and `large`. The `small` partition sends jobs to nodes managed by the `c8a-xlarge` node group. These will be [`c8a.xlarge`](https://aws.amazon.com/ec2/instance-types/c8a/) compute instances without Elastic Fabric Adapter (EFA) networking. The `large` partition sends work to the `hpc8a-96xlarge` node group, which features [`hpc8a.96xlarge`](https://aws.amazon.com/ec2/instance-types/hpc8a/) instances that have EFA built in. 

The node groups show the two ways to configure how AWS PCS launches instances:

* The `login` and `c8a-xlarge` node groups set the AMI, security groups, and (for `login`) the SSH key pair directly on the compute node group, as [instance settings](https://docs.aws.amazon.com/pcs/latest/userguide/working-with_cng_instance-settings.html). They don't use EC2 launch templates.
* The `hpc8a-96xlarge` node group uses a custom EC2 launch template. EFA network interfaces and placement groups are only available in a launch template. Its security groups are set on each network interface in the template.

The `large` queue uses [network topology-aware scheduling](https://docs.aws.amazon.com/pcs/latest/userguide/network-topology.html). When a compute node launches, AWS PCS reads where the instance sits in the Amazon EC2 network and passes it to Slurm. Slurm then places the nodes of each multi-node job under the lowest-level network switch that can hold them, so MPI traffic crosses fewer network hops. `hpc8a.96xlarge` supports Amazon EC2 instance topology, so each node gets its full switch path. The stack turns this on with the `Topology` custom Slurm setting (`network-tree`) on the queue, and only when **SlurmVersion** is 26.05, because the setting needs Slurm 26.05 or later.

To see the switch tree and where a node sits in it, run these commands on the login node after the queue's nodes have started:

```shell
scontrol show topology network-tree
scontrol show node <node-name>
```

To keep a job within a set number of leaf switches, add `--switches` to `sbatch`, `salloc`, or `srun`. For example, `sbatch --switches=1@30:00 job.sh` asks Slurm to wait up to 30 minutes for nodes under one switch. Slurm places jobs on a best-effort basis, so a job can still span more switches than it needs.

The `small` queue doesn't use it, because `c8a.xlarge` doesn't support Amazon EC2 instance topology.

Find the queues by running `sinfo` and inspect the nodes with `scontrol show nodes`. 

The `/home` and `/fsx` directories are network file systems. The `home` directory is provided by [Amazon Elastic Filesystem](https://aws.amazon.com/efs/), while the `fsx` directory is powered by [Amazon FSx for Lustre](https://aws.amazon.com/fsx/lustre/). You can install software on the `/home` or `/fsx` directory. We recommend you run jobs out of the `/fsx` directory. Any user can write to it.

Verify that these filesystems are present with `df -h`. It will return a screen that resembles this.

```shell
[ec2-user@ip-10-0-8-20 ~]$ df -h
Filesystem                                          Size  Used Avail Use% Mounted on
devtmpfs                                            3.8G     0  3.8G   0% /dev
tmpfs                                               3.8G     0  3.8G   0% /dev/shm
tmpfs                                               3.8G  612K  3.8G   1% /run
tmpfs                                               3.8G     0  3.8G   0% /sys/fs/cgroup
/dev/nvme0n1p1                                       24G   20G  4.2G  83% /
fs-0d0a17eaafcc0d0e6.efs.us-east-2.amazonaws.com:/  8.0E     0  8.0E   0% /home
10.0.10.150@tcp:/xjmflbev                           1.2T  4.5G  1.2T   1% /fsx
tmpfs                                               774M     0  774M   0% /run/user/0
```

### Run some jobs

Once you have connected to the login instance, follow along with the **Getting Started with AWS PCS** tutorial starting at [_Explore the cluster environment in AWS PCS_](https://docs.aws.amazon.com/pcs/latest/userguide/getting-started_explore.html). 

### See what each job costs

This cluster runs Slurm 26.05 by default, so AWS PCS can report the cost of each job in AWS billing, as [split cost allocation data](https://docs.aws.amazon.com/pcs/latest/userguide/monitoring-cost-allocation.html). To turn on reporting and find the data, see [See what each job costs](../getting_started/README.md#see-what-each-job-costs) in the getting started recipe.

## Cleaning Up

When you are done using your PCS cluster, you can delete it and all its associated resources by navigating to the AWS CloudFormation console and deleting the stack you created.

However, if you have created additional resources in your cluster, beyond the `login`, `c8a-xlarge`, and `hpc8a-96xlarge` node groups, or the `large` and `small` queues, **you must delete those resources** in the PCS console before deleting the CloudFormation stack. Otherwise, deleting the stack will fail and you will need to manually delete several resources on your own. 

If you do need to delete extra resources , go to detail page for your PCS cluster. 
* Delete any queues besides `small` and `large`
* Delete any node groups besides `login`, `c8a-xlarge`, and `hpc8a-96xlarge`

**Note** We do not recommend you create or delete any resources in this demonstration cluster. Get started building your own, totally customizable HPC clusters with [this tutorial](https://docs.aws.amazon.com/pcs/latest/userguide/getting-started.html) in the AWS PCS user guide. 

## Extra: Connecting via SSH

By default, we have configured the cluster to support logins via Session Manager, in the browser. If you want to connect using regular SSH, here's how. 

### Retrieve the SSH key

We generated an SSH key as part of deploying the cluster. It is stored in [AWS Systems Manager Parameter Store](https://docs.aws.amazon.com/systems-manager/latest/userguide/systems-manager-parameter-store.html). You can download the key and use it to connect to the public IP address of your PCS cluster login node. 

* Go to the **SshKeyPairSsmParameter** URL
* Copy the name of the SSH key - it will look like this `/ec2/keypair/key-HEXADECIMAL-DATA`
* Use the AWS CLI to download the key

`aws ssm get-parameter --name "/ec2/keypair/key-HEXADECIMAL-DATA" --query "Parameter.Value" --output text --region us-east-2 --with-decryption | tee > key-HEXADECIMAL-DATA.pem`

* Set permissions on the key to owner-readable `chmod 400 key-HEXADECIMAL-DATA.pem`

### Log in to the cluster

* Log in to the login node public IP, which you can retrieve via **Ec2ConsoleUrl**.

`ssh -i key-HEXADECIMAL-DATA.pem ec2-user@LOGIN-NODE-PUBLIC-IP`

## References

More on the EC2 hpc8a instances and the AMD EPYC processors behind them.

* [Amazon EC2 hpc8a instances](https://aws.amazon.com/ec2/instance-types/hpc8a/) - specifications and supported Regions.
* [Amazon EC2 hpc8a instances, powered by 5th Gen AMD EPYC processors, are now available](https://aws.amazon.com/blogs/aws/amazon-ec2-hpc8a-instances-powered-by-5th-gen-amd-epyc-processors-are-now-available/) - the launch announcement.
* [A technical deep dive into Amazon EC2 hpc8a performance for engineering and scientific workloads](https://aws.amazon.com/blogs/hpc/a-technical-deep-dive-into-amazon-ec2-hpc8a-performance-for-engineering-and-scientific-workloads/) - benchmarks for CFD, FEA, and crash simulation.
* [The new standard for cloud compute](https://www.amd.com/en/blogs/2026/the-new-standard-for-cloud-compute-amd.html) - AMD's take on the EPYC processors.

## Resources

Here's some additional reading where you can learn more about HPC at AWS.

* [High Performance Computing at AWS](https://aws.amazon.com/hpc/)
* [AWS HPC Blog](https://aws.amazon.com/blogs/hpc/)
* [Day1HPC](https://day1hpc.com/)
* [HPC TechShorts](https://www.youtube.com/c/hpctechshorts)
* [HPC Recipes for AWS](https://github.com/aws-samples/aws-hpc-recipes)
* [AWS PCS user guide](https://docs.aws.amazon.com/pcs/)
