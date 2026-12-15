variable "region" {
  type    = string
  default = "us-east-1"
}

variable "entorno" {
  type    = string
  default = "produccion"
}

variable "tipo_instancia" {
  description = "CPU dedicada (sin créditos que se agoten) para el OCR; 8 GB de memoria como mínimo."
  type        = string
  default     = "c7i.2xlarge"
}

variable "ocr_concurrencia" {
  description = "Documentos de deudas que se analizan a la vez: un proceso de PaddleOCR por cada uno."
  type        = number
  default     = 2
}

variable "pagos_concurrencia" {
  description = "Vouchers de pago que se analizan a la vez, en su propio worker."
  type        = number
  default     = 2
}

variable "codigo" {
  description = "Ruta local del tar.gz del repositorio (git archive) que se despliega."
  type        = string
}

variable "anthropic_api_key" {
  description = "Clave de la Claude Console. Vacía: la revisión con IA queda incompleta."
  type        = string
  default     = ""
  sensitive   = true
}

variable "dominio" {
  description = "Subdominio de la aplicación. Su zona se crea en Route 53 y se delega con registros NS en el DNS del dominio padre. Vacío: <ip>.sslip.io."
  type        = string
  default     = "deconsta.andr2116d.online"
}

variable "servicio_pagos_url" {
  description = "Servicio de pagos de la Mac donde está el celular, por Tailscale (http://<ip de la Mac>:8765). Vacío: Pagar con Yape queda apagado."
  type        = string
  default     = ""
}

variable "servicio_pagos_token" {
  description = "Token del servicio de pagos: el mismo SERVICIO_PAGOS_TOKEN del .env de la Mac."
  type        = string
  default     = ""
  sensitive   = true

  validation {
    condition     = var.servicio_pagos_token == "" || length(var.servicio_pagos_token) >= 24
    error_message = "El token del servicio de pagos debe tener al menos 24 caracteres."
  }
}
