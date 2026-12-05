aws_region        = "us-east-1"
project_name      = "reporadar"
environment       = "production"

instance_type     = "t3.medium"
key_name          = "your-existing-ec2-keypair"

# Replace with your current public IP followed by /32.
# Example format: "203.0.113.10/32"
ssh_allowed_cidr  = "YOUR_PUBLIC_IP/32"

root_volume_size  = 30
