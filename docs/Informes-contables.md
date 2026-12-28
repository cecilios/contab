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

Los gastos amortizables y pendientes de revisión se muestran
separadamente, sin deducirlos del rendimiento.

Se calcula el límite de deducción de los gastos de reparación
y conservación y se identifica el exceso pendiente de deducir.
No se realiza el seguimiento de estos excesos entre ejercicios.

Si se supera el límite y existen varios contratos, los
rendimientos por contrato deben determinarse en Renta WEB.

El informe incluye el desglose de gastos por proveedores
para facilitar la cumplimentación del Anexo D y permite
acceder a la edición de los apuntes cuando sea necesario.

### Amortización y reducción por arrendamiento

Contab calcula la amortización del inmueble o del usufructo
vitalicio utilizando los datos fiscales registrados.

No incluye la amortización de mejoras ni de bienes muebles.

El cálculo del límite acumulado utiliza exclusivamente las
amortizaciones de ejercicios anteriores registradas en Contab.

La acción **Registrar** permite guardar la amortización total
calculada. Si la realmente aplicada es diferente, debe
introducirse manualmente en **Datos fiscales**.

Contab propone los porcentajes ordinarios de reducción por
arrendamiento de vivienda. El usuario debe comprobarlos
y puede modificarlos mediante la opción **Recalcular**,
sin alterar los datos almacenados.

Los resultados pendientes de cálculo se muestran mediante
un guion en pantalla y como celdas vacías en Excel.

### Exportación a Excel

El informe puede exportarse a XLSX en una única hoja,
con una estructura similar a la del informe en pantalla.

La hoja permite realizar ajustes exclusivamente fiscales,
sin modificar los datos almacenados en Contab. Los totales,
porcentajes y resultados derivados se recalculan mediante
fórmulas.

Los importes deben modificarse en el detalle correspondiente
o, para las categorías incluidas en el Anexo D, en el
desglose por proveedores.

Las modificaciones de titularidad, participación de locales,
contratos, datos fiscales de origen y repartos deben
realizarse en Contab y generar nuevamente el informe.

Excel no reproduce las reglas de cálculo fiscal ni de
distribución contable de Contab.
