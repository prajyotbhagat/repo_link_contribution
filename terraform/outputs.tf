output "ec2_instance_id" {
  description = "ID of the EC2 instance"
  value       = module.ec2.instance_id
}

output "ec2_public_ip" {
  description = "Static public IP address"
  value       = module.elastic_ip.public_ip
}

output "ec2_private_ip" {
  description = "Private IP address of the EC2 instance"
  value       = module.ec2.private_ip
}

output "ssh_command" {
  description = "SSH command to connect to EC2"
  value       = "ssh -i <your-key.pem> ubuntu@${module.elastic_ip.public_ip}"
}

output "backend_http_url" {
  description = "Backend HTTP address (use HTTPS for production)"
  value       = "http://${module.elastic_ip.public_ip}"
}
