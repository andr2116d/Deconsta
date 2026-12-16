-- La mora diaria que cobra la empresa, como en un banco: un porcentaje del importe de la cuota por
-- cada día de atraso, desde el día siguiente al vencimiento y sin interés sobre interés. Se pone al
-- registrar la deuda (viene del proveedor, si lo tiene, y se puede cambiar) y con ella se sabe
-- cuánto pagar cada día y cuánto se debía el día del voucher.
--
-- Si el voucher pagó la cuota pero no toda su mora, la diferencia queda pendiente en el pago y se
-- completa después con otro voucher. Solo se agregan columnas: los datos existentes no cambian.

ALTER TABLE deuda
    ADD COLUMN mora_diaria numeric(5, 2),
    ADD CONSTRAINT ck_deuda_mora_diaria
        CHECK (mora_diaria IS NULL OR (mora_diaria > 0 AND mora_diaria <= 10));

ALTER TABLE pago
    ADD COLUMN mora_pendiente numeric(12, 2) NOT NULL DEFAULT 0,
    ADD CONSTRAINT ck_pago_mora_pendiente
        CHECK (mora_pendiente >= 0 AND mora_pendiente <= 9999999.99);

CREATE INDEX ix_pago_mora_pendiente ON pago (gerente_id)
    WHERE mora_pendiente > 0 AND estado IN ('por_verificar', 'confirmado');
