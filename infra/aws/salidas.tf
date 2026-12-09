output "url" {
  value = "https://${local.dominio}"
}

output "instancia_id" {
  value = aws_instance.web.id
}

output "bucket_despliegue" {
  value = aws_s3_bucket.despliegue.id
}

output "servidores_dns" {
  description = "Regístralos como NS del nombre del subdominio en el DNS del dominio padre."
  value       = var.dominio == "" ? [] : aws_route53_zone.aplicacion[0].name_servers
}

output "ip_publica" {
  value = aws_eip.web.public_ip
}
