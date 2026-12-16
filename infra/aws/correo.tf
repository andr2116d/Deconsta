# Correo saliente con Amazon SES: el reporte mensual por correo. El dominio se verifica con
# DKIM (tres CNAME), el rebote sale por un subdominio propio con su SPF y DMARC pide alinear.
# La aplicación envía por SMTP con un usuario de IAM que solo puede enviar desde este dominio.
#
# Una cuenta nueva de SES empieza en «sandbox»: solo envía a direcciones verificadas hasta que
# AWS apruebe el acceso de producción.

locals {
  correo_rebote = "correo.${var.dominio}"
}

resource "aws_sesv2_email_identity" "dominio" {
  count          = var.dominio == "" ? 0 : 1
  email_identity = var.dominio
}

resource "aws_route53_record" "dkim" {
  count   = var.dominio == "" ? 0 : 3
  zone_id = aws_route53_zone.aplicacion[0].zone_id
  name    = "${aws_sesv2_email_identity.dominio[0].dkim_signing_attributes[0].tokens[count.index]}._domainkey.${var.dominio}"
  type    = "CNAME"
  ttl     = 1800
  records = ["${aws_sesv2_email_identity.dominio[0].dkim_signing_attributes[0].tokens[count.index]}.dkim.amazonses.com"]
}

resource "aws_sesv2_email_identity_mail_from_attributes" "dominio" {
  count                  = var.dominio == "" ? 0 : 1
  email_identity         = aws_sesv2_email_identity.dominio[0].email_identity
  mail_from_domain       = local.correo_rebote
  behavior_on_mx_failure = "USE_DEFAULT_VALUE"
}

resource "aws_route53_record" "rebote_mx" {
  count   = var.dominio == "" ? 0 : 1
  zone_id = aws_route53_zone.aplicacion[0].zone_id
  name    = local.correo_rebote
  type    = "MX"
  ttl     = 1800
  records = ["10 feedback-smtp.${var.region}.amazonses.com"]
}

resource "aws_route53_record" "rebote_spf" {
  count   = var.dominio == "" ? 0 : 1
  zone_id = aws_route53_zone.aplicacion[0].zone_id
  name    = local.correo_rebote
  type    = "TXT"
  ttl     = 1800
  records = ["v=spf1 include:amazonses.com ~all"]
}

resource "aws_route53_record" "dmarc" {
  count   = var.dominio == "" ? 0 : 1
  zone_id = aws_route53_zone.aplicacion[0].zone_id
  name    = "_dmarc.${var.dominio}"
  type    = "TXT"
  ttl     = 1800
  records = ["v=DMARC1; p=quarantine; adkim=r; aspf=r"]
}

resource "aws_iam_user" "correo" {
  count = var.dominio == "" ? 0 : 1
  name  = "deconsta-correo"
}

resource "aws_iam_user_policy" "correo" {
  count = var.dominio == "" ? 0 : 1
  name  = "enviar-correo"
  user  = aws_iam_user.correo[0].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["ses:SendRawEmail", "ses:SendEmail"]
      Resource = "*"
      Condition = {
        StringLike = { "ses:FromAddress" = "*@${var.dominio}" }
      }
    }]
  })
}

resource "aws_iam_access_key" "correo" {
  count = var.dominio == "" ? 0 : 1
  user  = aws_iam_user.correo[0].name
}
