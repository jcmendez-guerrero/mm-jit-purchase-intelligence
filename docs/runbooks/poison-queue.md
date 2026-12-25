# Guía de resolución: Mensajes en cola de veneno (Poison Queue Runbook)

## Síntomas y alertas

- Alerta `mmi-queue-poison` recibida.
- La cola `<nombre-cola>-poison` contiene uno o más mensajes.
- Marcador `POISON_MESSAGE` en los logs de consola.

## Diagnóstico

1. Inspeccionar los mensajes en la cola de veneno sin eliminarlos:

   ```bash
   az storage message peek --queue-name <queue>-poison --num-messages 5
   ```

2. Analizar la causa raíz:
   - **Checksum inválido**: El payload en Blob Storage no coincide con el sha256 del sobre del evento (posible corrupción o escritura concurrente).
   - **Esquema inválido**: El mensaje no cumple el esquema JSON de la versión del evento.
   - **Mensaje caducado**: La marca temporal `occurred_at` excede la ventana de frescura máxima: 6 días para los eventos de datos (`siweb.sync.completed`, `siweb.sync.status`, `inventory.snapshot.created`, `inventory.demand.updated`, `forecast.completed`), 1 hora para las escrituras de coste y 24 horas para el resto. Los mensajes ya no caducan solos en la cola: decide esta comprobación.
   - **Payload no disponible**: El blob del sobre ya no existe (los payloads se borran a los 30 días). Un fallo de red o de permisos al leerlo no envía el mensaje a la cola de veneno: se registra `PAYLOAD_READ_RETRY` y se reintenta. Un evento de datos se reintenta en cada pasada hasta cumplir 6 días, sin límite de entregas; después llega aquí como mensaje caducado. Un comando (por ejemplo, una escritura de coste) llega aquí tras 5 entregas fallidas.
   - **Exceso de reintentos**: El worker falló 5 veces al procesar el mensaje ya leído, por un error transitorio o un bug de código. Los fallos al leer el payload de un evento de datos no cuentan.

## Procedimiento de mitigación

1. Si se trata de un bug en el servicio consumidor: Desplegar el parche correspondiente.
2. Una vez corregido el problema, mover el mensaje de vuelta a la cola principal:
   - Extraer el contenido del mensaje de la cola de veneno.
   - Reinsertarlo en la cola principal mediante `az storage message put`.
   - Eliminar el mensaje de la cola de veneno.
3. Si el mensaje es corrupto o no recuperable: Documentar el incidente en el registro de incidencias y eliminar el mensaje tras guardar una copia para análisis forense.

## Evento de datos caducado: volver a recoger (feature 022)

No reinsertar un evento de datos caducado: la comprobación de antigüedad lo rechazaría otra vez. En su lugar, volver a recoger:

1. Almacenes, productos, variantes, existencias y proveedores: no hace falta nada. Cada noche o cada ciclo se leen de nuevo y se anuncian otra vez.
2. Movimientos: los movimientos se anuncian una sola vez. Si se perdió un evento de movimientos, retrasar la posición hasta antes del primer movimiento perdido para que la noche siguiente se lean otra vez (los que ya estén guardados no se duplican):

   ```sql
   -- <id> y <fecha_utc> del último movimiento que sí se aplicó (inventory.stock_movements)
   UPDATE integration.sync_checkpoints
      SET last_movement_id = <id>, last_created_at = '<fecha_utc>', backfill_cursor = NULL
    WHERE kind = 'movements';
   ```

3. Eliminar el mensaje de la cola de veneno.

## Visibilidad en la consola (feature 010)

- Administración → «Trabajos y colas» lista los elementos fallidos o en la cola de errores. Los mensajes de la cola de veneno aparecen como «Mensaje en cola» a partir de la última cifra de operaciones recibida de la plataforma (fichero `ops-inputs/*.json`); si la cifra es antigua se marca «cifra antigua».
- Desde la consola solo se reintentan trabajos de importación, previsiones y envíos de roles (pide un segundo factor reciente). Los mensajes de la cola de veneno se siguen reinsertando con el procedimiento anterior.
- Al abrirse una alerta se escribe una línea `ADMIN_ALERT_OPENED condition=... subject=...` (solo códigos) que dispara la regla `admin-alert-opened` del correo de alertas.
