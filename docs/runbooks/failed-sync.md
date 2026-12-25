# Guía de resolución: Fallo de sincronización Siweb (Failed Sync Runbook)

## Síntomas y alertas

- Alerta `mmi-sync-failed` o `mmi-sync-stale` recibida por correo/Teams.
- Registros en Log Analytics contienen `SYNC_FAILED` o no contienen `SYNC_OK` en las últimas 36 horas.

## Diagnóstico

1. Consultar el log del último job de sincronización:

   ```kusto
   ContainerAppConsoleLogs_CL
   | where ContainerJobName_s has "connector"
   | order by TimeGenerated desc
   | take 100
   ```

2. Identificar el motivo del fallo:
   - `reason=token_rejected` (HTTP 401): El token de Siweb ha caducado o ha sido revocado. Seguir la guía de rotación de tokens (`token-rotation.md`).
   - `reason=quota_denied`: Se superó el presupuesto por hora (500 peticiones en cualquier ventana de 60 minutos, 450 con el escritor de costes activo). El conector espera hasta 15 minutos a que se libere cupo; si no, se detiene de forma segura y reanuda en la siguiente hora de la ventana nocturna.
   - `reason=allowlist_refused`: Se intentó acceder a una URL o método no incluido en la lista cerrada. Revisar posibles cambios de endpoint en el ERP.
   - `HTTP 500 / Timeout`: Indisponibilidad temporal del ERP Siweb360.
   - `reason=error type=<clase>`: Fallo inesperado en un tipo; los demás tipos siguen. Solo se registra el nombre de la clase, nunca el texto de la excepción.
   - `reason=check_required` (con `SYNC_BLOCKED kind=<tipo>`): El tipo no tiene una comprobación superada o aceptada para la versión actual de la tabla de formas. Seguir `first-erp-connection.md`, paso 2.
   - `reason=contract_drift`: Un campo falta o cambió de tipo en todas las filas de un bloque, o la respuesta llegó sin su lista (`data`); no se guarda ni se anuncia nada de ese tipo. Lanzar `python -m job check` para ver el campo y actualizar la tabla de formas.
   - `SYNC_PARTIAL kind=movements reason=few_rows`: Menos de 20 movimientos nuevos y ninguno utilizable. La posición no avanza; la noche siguiente se vuelven a leer junto con los nuevos. No requiere acción salvo que se repita varias noches.
   - `QUOTA_DENIED kind=<tipo> requests=<n>`: Se agotó el cupo de esa hora. Con `requests` mayor que 0 es una pausa prevista y el tipo sigue en la siguiente hora; la alerta solo salta con `requests=0` (el cupo lo gastó otra aplicación del mismo token).

## Procedimiento de mitigación

1. Si el token expiró: Actualizar el secreto en Azure Key Vault y reiniciar el job.
2. Si el fallo fue por caída del ERP: Esperar al restablecimiento y disparar una ejecución manual del job fuera de horario de pico:

   ```bash
   az containerapp job execution start --name mmi-connector-job --resource-group mmi-prod-rg
   ```

3. Verificar en la base de datos que no se promovieron datos parciales:

   ```sql
   SELECT * FROM integration.sync_runs ORDER BY started_at DESC LIMIT 5;
   ```

4. Si en Calidad y datos aparece un movimiento con «Registro con formato incorrecto»: corregirlo en el ERP y retrasar la posición de movimientos (`poison-queue.md`, «volver a recoger»). La incidencia se cierra cuando el movimiento se lee bien. Si no se puede corregir, cerrarla a mano:

   ```sql
   UPDATE inventory.sync_issues SET resolved_at = now() WHERE entity = 'movement' AND external_id = '<id>';
   ```

5. Confirmar que el job finaliza con código 0 y emite `SYNC_OK`.
