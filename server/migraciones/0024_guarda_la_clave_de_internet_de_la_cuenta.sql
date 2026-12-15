-- La clave de internet de la cuenta bancaria del gerente: con ella sus asistentes pagan por
-- transferencia desde Deconsta, en la PC donde está conectado su celular. Va cifrada en su propia
-- columna y con su propio contexto: ninguna consulta que muestre la cuenta la lee, y nunca se
-- muestra. Solo se guarda para los bancos que Deconsta sabe manejar (hoy, el BCP).

ALTER TABLE cuenta_pago ADD COLUMN clave_cifrada bytea;
