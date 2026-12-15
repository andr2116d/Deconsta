-- Los medios de pago del gerente, junto a su tarjeta: sus billeteras digitales y su cuenta bancaria.
--
-- Una billetera por tipo (Yape, Plin): su celular y su clave. Con la de Yape sus asistentes pagan
-- desde Deconsta en la PC donde está conectado su celular. Todo va cifrado con AES-256-GCM y
-- el contexto de su fila como dato asociado; la clave, en su propia columna y con su propio
-- contexto: ninguna consulta que muestre la billetera la lee, y nunca se muestra.

CREATE TABLE billetera_pago (
    gerente_id uuid NOT NULL,
    tipo text NOT NULL,
    numero_cifrado bytea NOT NULL,
    clave_cifrada bytea,
    registrada_en timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_billetera_pago PRIMARY KEY (gerente_id, tipo),
    CONSTRAINT fk_billetera_pago_gerente_id_usuario
        FOREIGN KEY (gerente_id) REFERENCES usuario (id) ON DELETE CASCADE,
    CONSTRAINT ck_billetera_pago_tipo CHECK (tipo IN ('yape', 'plin'))
);

-- {banco, tipo, moneda, numero, cci} de la cuenta bancaria del gerente.
CREATE TABLE cuenta_pago (
    gerente_id uuid NOT NULL,
    datos_cifrados bytea NOT NULL,
    registrada_en timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_cuenta_pago PRIMARY KEY (gerente_id),
    CONSTRAINT fk_cuenta_pago_gerente_id_usuario
        FOREIGN KEY (gerente_id) REFERENCES usuario (id) ON DELETE CASCADE
);
