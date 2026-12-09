# Zona propia del subdominio: el dominio padre (GoDaddy) la delega con los registros NS de la
# salida servidores_dns. Caddy obtiene el certificado de Let's Encrypt cuando la delegación resuelve.
resource "aws_route53_zone" "aplicacion" {
  count = var.dominio == "" ? 0 : 1
  name  = var.dominio
}

resource "aws_route53_record" "aplicacion" {
  count   = var.dominio == "" ? 0 : 1
  zone_id = aws_route53_zone.aplicacion[0].zone_id
  name    = var.dominio
  type    = "A"
  ttl     = 300
  records = [aws_eip.web.public_ip]
}

# Solo Let's Encrypt puede emitir certificados para el subdominio.
resource "aws_route53_record" "caa" {
  count   = var.dominio == "" ? 0 : 1
  zone_id = aws_route53_zone.aplicacion[0].zone_id
  name    = var.dominio
  type    = "CAA"
  ttl     = 3600
  records = ["0 issue \"letsencrypt.org\""]
}
