-- Avisos en el dispositivo (Web Push): cada navegador que la cuenta autoriza guarda aquí su
-- suscripción. El servidor la usa para avisar sin que la aplicación esté abierta, por ejemplo
-- cuando una cuota vence ese día. Una suscripción pertenece a una sola cuenta: si otra cuenta
-- ingresa en el mismo navegador y activa los avisos, la suscripción pasa a ella.

CREATE TABLE suscripcion_push (
    id uuid NOT NULL,
    usuario_id uuid NOT NULL,
    -- La dirección del servicio de avisos del navegador (FCM, Mozilla, Apple…).
    endpoint text NOT NULL,
    -- Las claves con las que se cifra cada aviso para ese navegador.
    p256dh text NOT NULL,
    auth text NOT NULL,
    creada_en timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_suscripcion_push PRIMARY KEY (id),
    CONSTRAINT fk_suscripcion_push_usuario_id_usuario
        FOREIGN KEY (usuario_id) REFERENCES usuario (id) ON DELETE CASCADE,
    CONSTRAINT uq_suscripcion_push_endpoint UNIQUE (endpoint),
    CONSTRAINT ck_suscripcion_push_endpoint
        CHECK (endpoint ~ '^https://' AND char_length(endpoint) <= 1000),
    CONSTRAINT ck_suscripcion_push_p256dh CHECK (char_length(p256dh) BETWEEN 40 AND 200),
    CONSTRAINT ck_suscripcion_push_auth CHECK (char_length(auth) BETWEEN 10 AND 100)
);

CREATE INDEX ix_suscripcion_push_usuario_id ON suscripcion_push (usuario_id);
