-- Sesiones que se recuerdan: quien marca «Mantener la sesión iniciada» no vuelve a ingresar
-- mientras use la aplicación al menos una vez cada SESION_RECORDADA_DIAS; cada uso renueva el
-- plazo. Las demás duran SESION_DURACION_MINUTOS desde el ingreso, como antes.
--
-- usada_en y navegador permiten listar en «Mi cuenta» dónde está abierta la sesión y cerrarla
-- desde otro dispositivo. navegador es solo una descripción («Chrome en macOS»), no el agente
-- de usuario completo.

ALTER TABLE sesion
    ADD COLUMN recordar boolean NOT NULL DEFAULT false,
    ADD COLUMN usada_en timestamptz,
    ADD COLUMN navegador text,
    ADD CONSTRAINT ck_sesion_navegador CHECK (char_length(navegador) BETWEEN 1 AND 60);

UPDATE sesion SET usada_en = creada_en;

ALTER TABLE sesion
    ALTER COLUMN usada_en SET NOT NULL,
    ALTER COLUMN usada_en SET DEFAULT now();

-- Cada suscripción de avisos queda ligada a la sesión que la registró: si esa sesión se cierra
-- (desde el mismo dispositivo, desde otro o porque venció), el dispositivo deja de recibir avisos.
-- Las que ya existían no tienen sesión y no reciben avisos hasta que su cuenta vuelva a abrir la
-- aplicación en ese navegador, que las liga a su sesión.
ALTER TABLE suscripcion_push
    ADD COLUMN sesion_id uuid,
    ADD CONSTRAINT fk_suscripcion_push_sesion_id_sesion
        FOREIGN KEY (sesion_id) REFERENCES sesion (id) ON DELETE CASCADE;

CREATE INDEX ix_suscripcion_push_sesion_id ON suscripcion_push (sesion_id);
