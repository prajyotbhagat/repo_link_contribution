resource "aws_eip" "backend" {
	domain = "vpc"

	tags = {
		Name = "reporadar-backend-eip"
		Application = "RepoRadar"
	}
}

resource "aws_eip_association" "backend" {
	allocation_id = aws_eip.backend.id
	instance_id = var.instance_id
}
