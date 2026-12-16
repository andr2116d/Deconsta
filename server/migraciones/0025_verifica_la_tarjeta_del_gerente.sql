-- La tarjeta del gerente se guarda solo si está a su nombre: el servicio de pagos entra a su banca
-- por internet con su clave y la busca entre sus tarjetas. Se guarda la clave (cifrada, en su
-- propia columna y con su propio contexto, como la de la cuenta) y lo que se supo al verificarla:
-- la cuenta asociada a la tarjeta (sus 4 últimos dígitos y su nombre, cifrados), de la que salen
-- las transferencias. Las tarjetas registradas antes quedan sin verificar.

ALTER TABLE tarjeta_pago
    ADD COLUMN clave_cifrada bytea,
    ADD COLUMN verificacion_cifrada bytea,
    ADD COLUMN verificada_en timestamptz;
