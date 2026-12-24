# Informes contables

## Finalidad

Los informes de Contab permiten revisar la contabilidad
de los inmuebles y preparar las declaraciones fiscales.

Desde **Informes** se selecciona el informe, el ejercicio
y las opciones correspondientes.

Los informes pueden consultarse en pantalla e imprimirse.
Algunos permiten también exportar los datos a Excel.

## Tratamiento de los apuntes

Los informes respetan las distribuciones e imputaciones
ya contabilizadas.

Según el tratamiento del apunte:

- **CONTABILIZAR:** se incluye el ingreso o gasto registrado.
- **REPERCUTIR:** se incluye únicamente la parte del gasto
  correspondiente al propietario.
- **FACTURAR:** se incluye el gasto original y, separadamente,
  el ingreso generado al facturarlo al inquilino.

Los apuntes negativos conservan su naturaleza y clasificación,
minorando los importes de su categoría.

## Ingresos y gastos del año

Presenta cronológicamente los ingresos y gastos del ejercicio,
agrupados por trimestres y categorías contables.

Los importes corresponden a las bases contables. El IVA y
las retenciones de los ingresos se muestran por separado.

En los inmuebles subdivididos, el informe del inmueble padre
presenta sus apuntes completos. El de cada local incluye
sus apuntes propios y las partes que le hayan sido asignadas
de los apuntes del padre.

Al seleccionar **Todos los inmuebles**, se obtiene un archivo
Excel con una hoja por inmueble, incluidos los inactivos.

## Detalle de ingresos y gastos

Presenta los ingresos y gastos anuales agrupados por categorías
y subcategorías contables, facilitando el análisis del
resultado económico del inmueble.

Opcionalmente, permite mostrar los importes también en
francos suizos (CHF), indicando el tipo de cambio.

Si se exporta a Excel, el tipo de cambio puede modificarse
posteriormente.

Al seleccionar **Todos los inmuebles**, se genera una hoja
por inmueble, incluidos los inactivos.

## IVA. Resumen anual

Presenta los resultados trimestrales y anuales de los
inmuebles, distinguiendo entre contratos que generan
factura y los que no.

Incluye una estimación del importe neto obtenido después
de gastos e impuestos.

Para los contratos sin retención, el usuario puede indicar
un porcentaje estimado de tributación y elegir si se aplica
sobre los ingresos brutos o descontando los gastos.

Esta estimación es orientativa.

## IRNR. Modelo 210

Facilita la preparación de las declaraciones anuales de IRNR
por arrendamientos y rentas inmobiliarias imputadas.

Permite elegir el tipo de gravamen y el porcentaje de
imputación. No contempla la deducción de gastos.

Para obtener resultados correctos deben estar actualizados
los datos fiscales y de titularidad de los inmuebles.

## IRPF. Informe anual

Facilita la cumplimentación de Renta WEB y la justificación
de los ingresos y gastos declarados.

Actualmente el informe está en desarrollo y todavía no debe
utilizarse para confeccionar declaraciones fiscales.

Se obtiene un informe por inmueble independiente o
subdividido, incluyendo todos sus locales hijos.

El resumen presenta los importes correspondientes a la
titularidad del usuario. El detalle conserva los importes
completos contabilizados.

El informe comprende el ejercicio completo. Los resultados
de ejercicios no finalizados son provisionales.

### Gastos y clasificación fiscal

Los gastos anuales, como el seguro, el IBI y las tasas,
deben registrarse indicando como período el ejercicio completo.

Los gastos sin período informado se consideran puntuales.

El informe justifica los repartos entre contratos y excluye
los gastos de períodos desalquilados y los registrados
con tratamiento REPERCUTIR.

La clasificación fiscal se configura independientemente del
plan contable en la sección `[clasificacion_fiscal_irpf]`
de `contab.ini`.

Los gastos pueden clasificarse como deducibles, amortizables,
pendientes de revisión o no computables.

Contab valida esta configuración al solicitar el informe.
La clasificación fiscal no afecta a los demás informes.

Los gastos amortizables y pendientes de revisión se muestran
separadamente, sin deducirlos del rendimiento.

### Límite de gastos deducibles

El informe calcula el límite de deducción de los gastos
de reparación y conservación para el conjunto del inmueble
e identifica el exceso pendiente de deducir.

Los gastos pendientes no se registran automáticamente.

Si se supera el límite y existen varios contratos,
los rendimientos netos por contrato deben determinarse
en Renta WEB.

### Desglose de proveedores

Facilita la cumplimentación del Anexo D, agrupando los
gastos por contrato, categoría fiscal y NIF del proveedor.

Los proveedores de mayor importe se presentan individualmente
y los restantes se agrupan conforme a los límites del Anexo D.

El detalle permite identificar los gastos sin NIF y editar
sus apuntes. Después de modificarlos, basta con actualizar
el informe.

### Amortización

Calcula la amortización del inmueble o del usufructo vitalicio,
aplicando el 3 % y teniendo en cuenta los períodos arrendados,
la titularidad y los límites correspondientes.

El límite acumulado se calcula utilizando exclusivamente
las amortizaciones de ejercicios anteriores registradas
en Contab, cuyo histórico puede estar incompleto.

Una vez comprobada la amortización efectivamente aplicada
en la declaración, puede utilizarse la acción **Registrar**
situada junto a la amortización total.

Se registra el importe completo del inmueble o derecho,
sin aplicar el porcentaje de titularidad.

Si la amortización efectivamente aplicada es diferente
de la calculada, debe introducirse manualmente en
**Datos fiscales**.

### Reducción por arrendamiento de vivienda

Contab propone el porcentaje ordinario de reducción
correspondiente a cada contrato de arrendamiento de vivienda.

El usuario puede modificar los porcentajes y pulsar
**Recalcular** para actualizar el informe. Pulsando
**Consultar** se recuperan los porcentajes ordinarios.

Los cambios no se almacenan en Contab.

El usuario debe comprobar que los porcentajes aplicados
son fiscalmente correctos.
