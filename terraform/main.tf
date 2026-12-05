# Use the default VPC in the selected region.
data "aws_vpc" "default" {
  default = true
}

# Find available subnets in the default VPC.
data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

# Create the security group.
module "security_group" {
  source = "./modules/security-group"

  project_name     = var.project_name
  vpc_id           = data.aws_vpc.default.id
  ssh_allowed_cidr = var.ssh_allowed_cidr
}

# Create the EC2 instance.
module "ec2" {
  source = "./modules/ec2"

  project_name     = var.project_name
  environment      = var.environment
  instance_type    = var.instance_type
  key_name         = var.key_name
  subnet_id        = data.aws_subnets.default.ids[0]
  security_group_id = module.security_group.security_group_id
  root_volume_size = var.root_volume_size
}

# Allocate and associate the Elastic IP.
module "elastic_ip" {
  source = "./modules/elastic-ip"

  project_name = var.project_name
  instance_id  = module.ec2.instance_id
}
