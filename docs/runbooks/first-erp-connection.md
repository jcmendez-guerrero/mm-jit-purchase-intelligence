# Guía: primera conexión con el ERP real (feature 022)

Pasos para que el conector empiece a recoger datos de Siweb360. Los hace la persona responsable de la plataforma, en este orden. Ningún paso escribe en el ERP: el conector solo lee (lista cerrada de GET).

Los nombres entre `<...>` son de cada despliegue; no se guardan en este repositorio.

## 1. Token

1. Guardar el token de la API en Azure Key Vault, en el secreto que indica `MMI_SIWEB_SECRET_NAME` (ver `token-rotation.md`). Nunca en un fichero ni en una variable del repositorio.
2. El token es compartido con otra aplicación y tiene un límite de 1.000 peticiones por hora. El conector usa como máximo 500 por hora (450 cuando el escritor de costes está activo), contadas en una ventana deslizante de 60 minutos.

## 1.1. El despliegue comprueba los accesos

Después de cada migración, el despliegue comprueba que cada servicio llega con su propia identidad a lo que necesita. No envía nada al ERP. El resultado está en el log del job de migración:

- `PREFLIGHT_OK`: el servicio llega a todo.
- `PREFLIGHT_FAILED dependency=<dependencia> type=<motivo>`: el despliegue termina en error y nombra los jobs que han fallado. Dependencias: `queue` (cola), `blob` (almacén de ficheros), `erp_secret` (token del ERP en Key Vault), `inventory-service` y `forecast-service` (llamadas entre servicios).
  - `ClientAuthenticationError` o `CredentialUnavailableError`: el servicio no consigue identificarse, o el servicio llamado no está registrado (`azure-bootstrap.md`, apartado 6).
  - `HttpResponseError`: se identifica, pero le falta el permiso.
  - `missing_role` o `HTTPStatusError`: el servicio llamado no acepta la llamada; revisar el rol y los dos secretos del apartado 6.

El gateway no hace esta comprobación: no usa la cola ni llama con esa identidad.

## 2. Comprobación de las respuestas (`job check`)

Contra un ERP que no es el simulador local, cada tipo de dato (almacenes, productos, variantes, movimientos, existencias, proveedores) solo se recoge si tiene una comprobación superada o aceptada para la versión actual de la tabla de formas. Sin ella, la noche registra `SYNC_BLOCKED kind=<tipo>` y `SYNC_FAILED kind=<tipo> reason=check_required`, y no se envía ninguna petición de ese tipo.

1. Lanzar la comprobación (a cualquier hora; usa como máximo 44 peticiones y no espera si no hay cupo):

   ```bash
   scripts/start-connector-job.sh <grupo> <job-del-conector> check
   ```

2. Leer el resultado en el log:
   - `CHECK_OK kind=<tipo>`: el tipo responde como se espera.
   - `CHECK_DIFFERS kind=<tipo> field=<campo> problem=<missing|type|null>`: el ERP ha cambiado ese campo. No se recoge ese tipo. Revisar con el proveedor del ERP y actualizar la tabla de formas (`services/siweb-connector/src/contract/shapes.py`) en una rama nueva.
   - `CHECK_NOT_VERIFIABLE kind=<tipo>`: no había ningún ejemplo (por ejemplo, ninguna de las 20 variantes leídas tenía existencias). Ver más abajo.
   - `CHECK_NOT_RUN reason=budget`: no quedaban 44 peticiones libres en la última hora. No se ha enviado nada y los resultados anteriores siguen igual. Repetir más tarde.
   - `CHECK_NOT_RUN reason=token_rejected`: el token no es válido (paso 1).
   - `CHECK_INCOMPLETE reason=<time|budget|erp_error>`: la comprobación se cortó (respuestas lentas, a los 4 min 30 s; cupo gastado por la otra aplicación; o un error del ERP, sin respuesta o con una respuesta que no es JSON, que no se reintenta para no pasar de 44 peticiones). Los tipos no alcanzados conservan su resultado anterior. Repetir.
   - `CHECK_TOTALS variants=<n> products=<m>`: totales para el paso 4.
3. Códigos de salida: 0 todo correcto o aceptado; 1 algún tipo difiere o el acceso fue rechazado; 3 algún tipo no se pudo verificar o la comprobación quedó incompleta; 4 no se ejecutó por cupo.

### Cuando un tipo no se puede verificar

Primero repetir la comprobación otro día: basta con que el ERP tenga un ejemplo (una variante con existencias, un producto con proveedor). Si el tipo sigue sin ejemplos porque el negocio no los tiene, aceptarlo:

```bash
scripts/start-connector-job.sh <grupo> <job-del-conector> accept <tipo>
```

Aceptar es seguro: cada recogida sigue juzgando las filas por bloques de 20 y para el tipo si un campo cambia en todas. Solo se acepta un tipo `not_verifiable`; un tipo que difiere no se puede aceptar (código 1).

## 3. Cambio en el ERP después de la puesta en marcha

Si un campo falta o cambia de tipo en todas las filas de un bloque de 20 o más, el tipo termina `failed` con `reason=contract_drift`, no se anuncia nada de él y los demás tipos siguen. Filas sueltas con problemas van a la lista de revisión de calidad de datos. Volver a lanzar `job check` para ver qué campo ha cambiado.

## 4. Capacidad

Cada noche hay como máximo 5 horas × 500 = 2.500 peticiones (17.500 a la semana). Un ciclo completo necesita aproximadamente:

- una petición por variante (detalle de existencias) y una por producto (lista de proveedores),
- más las páginas de las listas de variantes y productos (una vez por ciclo),
- más, cada noche, las páginas de almacenes, productos, variantes y movimientos nuevos.

Con los totales de `CHECK_TOTALS`, comprobar que `variantes + productos + páginas de listas + 7 × páginas de cada noche` queda por debajo de 17.500. Si no, el ciclo durará más de una semana: avisarlo antes de la primera carga.

## 5. Primera carga

1. No hace falta hacer nada más: el job nocturno (cada hora de 23:00 a 04:00 UTC) empieza por almacenes, productos y variantes, sigue con movimientos y después existencias y proveedores. Cada hora retoma donde se quedó la anterior.
2. Un tipo que ya terminó esa noche no se vuelve a pedir (`SYNC_SKIPPED`).
3. Para no esperar a la noche, lanzar una recogida de día. Respeta el cupo por hora y la comprobación del paso 2; si ya hay una ejecución en marcha, no lanza otra (código 3):

   ```bash
   scripts/start-connector-job.sh <grupo> <job-del-conector> sync
   ```

4. El avance se ve en Administración → «Recogida de datos de Siweb».

## 6. Si el job desplegado se ejecutó antes de esta versión

No hay que hacer nada: la migración `0004` del conector borra una sola vez la posición de movimientos que pudo guardar una versión anterior, y la primera recogida los lee desde el principio. Los movimientos ya guardados no se duplican: se reconocen por su identificador.
