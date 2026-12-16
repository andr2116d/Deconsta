-- Registro simple de deudas: una deuda se puede registrar sin documento (sin foto) y, si es de un
-- proveedor, se anota cuál; con él se paga desde el celular aunque no haya un documento con el RUC
-- del emisor. Los lugares de pago pasan a ser opcionales. Las deudas existentes no cambian.

ALTER TABLE deuda
    ALTER COLUMN documento_id DROP NOT NULL,
    ADD COLUMN proveedor_id uuid,
    ADD CONSTRAINT fk_deuda_proveedor_id_proveedor
        FOREIGN KEY (proveedor_id) REFERENCES proveedor (id) ON DELETE SET NULL,
    DROP CONSTRAINT ck_deuda_lugares_pago,
    ADD CONSTRAINT ck_deuda_lugares_pago CHECK (
        cardinality(lugares_pago) <= 6
        AND lugares_pago <@ ARRAY[
            'ventanilla', 'agente', 'banca_digital', 'transferencia', 'billetera',
            'debito_automatico'
        ]::text[]
    );

CREATE INDEX ix_deuda_proveedor_id ON deuda (proveedor_id) WHERE proveedor_id IS NOT NULL;
