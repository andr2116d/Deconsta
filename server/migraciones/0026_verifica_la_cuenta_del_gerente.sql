-- La cuenta bancaria del gerente se verifica como su tarjeta: el servicio de pagos entra a su banca
-- por internet, la busca entre sus cuentas por el número (y el CCI) y comprueba que el titular sea
-- el gerente. Se anota cuándo; las cuentas registradas antes quedan sin verificar.

ALTER TABLE cuenta_pago ADD COLUMN verificada_en timestamptz;
