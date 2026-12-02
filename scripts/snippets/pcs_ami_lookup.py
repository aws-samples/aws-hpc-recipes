# Shared source for the PcsAMILookupFn Lambda in the PCS recipe templates.
# Edit this file, then run: python -m scripts.sync_snippets
import boto3
import json
import logging
import urllib3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Sample AMIs hold several Slurm versions, so their names carry no Slurm
# version. You pick the version when you create the cluster, not when you
# pick the AMI. The AMIs use Amazon Linux 2023, and their names look like:
#     aws-pcs-sample_ami-al2023-x86_64-2026-09-10T03-06-47.199Z

def get_latest_ami(architecture):
    ec2_client = boto3.client('ec2')
    prefix = f'aws-pcs-sample_ami-al2023-{architecture}-'
    filters = [
        {'Name': 'name', 'Values': [f'{prefix}*']},
        {'Name': 'owner-alias', 'Values': ['amazon']},
        {'Name': 'state', 'Values': ['available']}
    ]
    # The prefix also matches two other name schemes: the earlier single-version
    # AMIs (...-<arch>-slurm-<version>-...) and the -slurm-internal- builds.
    # Both put '-slurm-' in the name, so discard them.
    images = [i for i in ec2_client.describe_images(Filters=filters)['Images']
              if '-slurm-' not in i['Name']]
    if not images:
        return None, prefix
    newest = sorted(images, key=lambda x: x['CreationDate'], reverse=True)[0]
    return newest['ImageId'], prefix

def send_response(event, context, response_status, response_data, physical_resource_id=None):
    response_body = {
        'Status': response_status,
        'Reason': f'See CloudWatch Log Stream: {context.log_stream_name}',
        'PhysicalResourceId': physical_resource_id or context.log_stream_name,
        'StackId': event['StackId'],
        'RequestId': event['RequestId'],
        'LogicalResourceId': event['LogicalResourceId'],
        'NoEcho': False,
        'Data': response_data
    }

    logger.info(f'Response body: {json.dumps(response_body)}')

    http = urllib3.PoolManager()
    try:
        response = http.request(
            'PUT',
            event['ResponseURL'],
            headers={'Content-Type': 'application/json'},
            body=json.dumps(response_body).encode('utf-8')
        )
        logger.info(f'Status code: {response.status}')
    except Exception as e:
        logger.error(f'Failed to send response: {str(e)}')
        raise

def handler(event, context):
    logger.info(f'Received event: {json.dumps(event)}')
    
    try:
        properties = event['ResourceProperties']
        architecture = properties.get('Architecture')

        # Validate required properties
        if not architecture:
            raise ValueError('Architecture is required in ResourceProperties')

        # Skip actual work on delete
        if event['RequestType'] == 'Delete':
            send_response(event, context, 'SUCCESS', {})
            return

        ami_id, ami_name_prefix = get_latest_ami(architecture)
        if not ami_id:
            raise ValueError(f'No AMI found matching prefix: {ami_name_prefix}')
        logger.info(f'Found AMI {ami_id} with prefix: {ami_name_prefix}')

        response_data = {
            'AmiId': ami_id,
            'AmiPrefix': ami_name_prefix
        }
        
        send_response(event, context, 'SUCCESS', response_data, ami_id)

    except Exception as e:
        logger.error(f'Exception: {str(e)}')
        send_response(event, context, 'FAILED', {'Error': str(e)})
        raise
