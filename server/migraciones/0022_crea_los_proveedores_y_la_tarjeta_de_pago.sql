-- Proveedores del espacio y la tarjeta con la que el gerente les pagará.
--
-- Todo dato del proveedor y de la tarjeta va cifrado con AES-256-GCM, con el contexto de su fila
-- como dato asociado: un valor copiado a otra fila u otro campo no se descifra. El RUC se busca y
-- se hace único por su huella HMAC, sin descifrarlo. El código de seguridad de la tarjeta va en su
-- propia columna, con su propio contexto: ninguna consulta que muestre la tarjeta lo lee.

CREATE TABLE proveedor (
    id uuid NOT NULL,
    gerente_id uuid NOT NULL,
    -- Razón social, nombre comercial, contacto, teléfono, correo y dirección, en un JSON cifrado.
    datos_cifrados bytea NOT NULL,
    ruc_cifrado bytea NOT NULL,
    ruc_huella bytea NOT NULL,
    -- {tipo, numero} de su billetera digital.
    billetera_cifrada bytea,
    -- {banco, tipo, moneda, numero, cci} de su cuenta bancaria.
    cuenta_cifrada bytea,
    creado_por uuid NOT NULL,
    creado_en timestamptz NOT NULL DEFAULT now(),
    actualizado_en timestamptz NOT NULL DEFAULT now(),
    archivado_en timestamptz,
    CONSTRAINT pk_proveedor PRIMARY KEY (id),
    CONSTRAINT fk_proveedor_gerente_id_usuario
        FOREIGN KEY (gerente_id) REFERENCES usuario (id) ON DELETE CASCADE,
    CONSTRAINT fk_proveedor_creado_por_usuario FOREIGN KEY (creado_por) REFERENCES usuario (id),
    CONSTRAINT uq_proveedor_gerente_ruc UNIQUE (gerente_id, ruc_huella)
);

CREATE INDEX ix_proveedor_gerente_id ON proveedor (gerente_id) WHERE archivado_en IS NULL;

CREATE TRIGGER tg_proveedor_actualizado_en BEFORE UPDATE ON proveedor
    FOR EACH ROW EXECUTE FUNCTION fijar_actualizado_en();

CREATE TABLE tarjeta_pago (
    gerente_id uuid NOT NULL,
    -- {numero, titular, vence_mes, vence_anio}.
    datos_cifrados bytea NOT NULL,
    cvv_cifrado bytea NOT NULL,
    registrada_en timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_tarjeta_pago PRIMARY KEY (gerente_id),
    CONSTRAINT fk_tarjeta_pago_gerente_id_usuario
        FOREIGN KEY (gerente_id) REFERENCES usuario (id) ON DELETE CASCADE
);
