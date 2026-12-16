-- El modo prueba del espacio, para una demostración: mientras existe su fila, se apagan
-- verificaciones que se volverán a encender. Las transferencias a un proveedor no comprueban a
-- nombre de quién está la cuenta; la billetera, la tarjeta y la cuenta del gerente se guardan sin
-- comprobar que sean suyas; y los documentos y vouchers inventados no se rechazan por alteración
-- (se siguen revisando el monto y la fecha). Lo activa y lo apaga el gerente.

CREATE TABLE modo_prueba (
    gerente_id uuid NOT NULL,
    activado_por uuid NOT NULL,
    activado_en timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_modo_prueba PRIMARY KEY (gerente_id),
    CONSTRAINT fk_modo_prueba_gerente_id_usuario
        FOREIGN KEY (gerente_id) REFERENCES usuario (id) ON DELETE CASCADE,
    CONSTRAINT fk_modo_prueba_activado_por_usuario
        FOREIGN KEY (activado_por) REFERENCES usuario (id) ON DELETE CASCADE
);
