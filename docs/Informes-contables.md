# Informes contables
====================

## Finalidad
------------

Los informes de Contab permiten revisar los ingresos y gastos de los inmuebles y preparar las declaraciones fiscales sin reconstruir manualmente la contabilidad del ejercicio.

Los apuntes se registran una sola vez, con su clasificación contable. Los informes utilizan esos datos y las distribuciones e imputaciones ya guardadas.


## Funcionamiento general

Desde Informes se elige el informe, el ejercicio y las opciones correspondientes.

Los informes pueden consultarse en pantalla e imprimirse. Algunos permiten también exportar los datos a Excel.

Los importes calculados por Contab se exportan como números. Excel puede utilizar fórmulas
para los totales, pero no se exportan las fórmulas que reproducen repartos o criterios contables.


## Apuntes incluidos
--------------------

El tratamiento del apunte determina qué parte constituye realmente ingreso o gasto del propietario.

El criterio funcional es:

- **CONTABILIZAR:** el ingreso o gasto forma parte de la contabilidad del propietario.
- **REPERCUTIR:** se excluye la parte del gasto atribuible a los inquilinos, independientemente de que su reembolso esté pendiente, solicitado o cobrado. Únicamente se incluyen las partes asumidas por el propietario o no atribuibles a ningún contrato.
- **FACTURAR:** el gasto forma parte íntegramente de la contabilidad del propietario. Cuando posteriormente se facture al inquilino, la factura producirá además su correspondiente ingreso contable.

Por tanto, `FACTURAR` no elimina ni aplaza contablemente el gasto original.

Los informes respetan las distribuciones e imputaciones persistidas. Las partes pendientes de repercutir se determinan mediante el reparto entre los contratos correspondientes al período del gasto.


### Tratamiento de importes negativos

Los apuntes negativos conservan su naturaleza y clasificación contable.

En los informes, sus importes se presentan con signo negativo y se restan
de la columna y categoría a las que pertenece el apunte original.

Por ejemplo:

- Un gasto de gas de `100,00 €` se incluye como gasto positivo.
- Una devolución de gas de `30,00 €`, registrada como gasto negativo,
  se incluye como `-30,00 €` en la misma categoría.
- El gasto neto resultante es `70,00 €`.

Una devolución de un gasto no se traslada a la columna de ingresos,
ni una devolución de un ingreso se traslada a la columna de gastos.

Esta regla se aplica tanto a las líneas de detalle como a los totales
y resúmenes contables.

En los apuntes `REPERCUTIR`, el signo también se tiene en cuenta al
determinar qué parte corresponde al propietario, utilizando las
imputaciones a contratos que estén persistidas.



## Informe: Ingresos y gastos del año

El informe **Ingresos y gastos del año** muestra los apuntes fiscalmente computables de un inmueble durante el ejercicio seleccionado.

Los movimientos aparecen ordenados por fecha y agrupados en cuatro trimestres.

Las columnas son:

- Fecha y concepto.
- Ingresos.
- Una columna por cada categoría de gastos definida en `contab.ini`.
- IVA y retención de los ingresos.

Las columnas de gastos se generan según el orden y la denominación de las categorías contables, incluidas las inactivas que puedan tener apuntes históricos. Las subcategorías se agrupan en su categoría principal.

Los importes corresponden a las bases contables. El IVA y las retenciones de los ingresos se muestran por separado.

Cada trimestre termina con los totales por categoría y un resumen de **Ingresos, Gastos, IVA y Retención**. Al final del informe aparecen los mismos totales para el conjunto del año.

No se muestra una columna de total de gastos en cada apunte; ese importe aparece únicamente en los resúmenes.

### Selección de inmuebles

Si se selecciona un inmueble concreto, Contab muestra su informe y permite imprimirlo o exportarlo a Excel.

Si se selecciona **Todos los inmuebles**, no se presenta un informe conjunto en pantalla. La opción **Exportar Excel** genera un único libro con una hoja independiente por inmueble.

Se incluyen todos los inmuebles, tanto activos como inactivos, incluidos los de tipo `T` y sus locales hijos. Los resultados de las hojas no se suman entre sí.

### Tratamiento de los apuntes

- **CONTABILIZAR:** se incluye el ingreso o gasto registrado.
- **FACTURAR:** se incluye el gasto original. La factura posterior, cuando genera su correspondiente apunte de ingreso, se refleja por separado.
- **REPERCUTIR:** se incluye únicamente la parte del gasto que corresponde al propietario. Si todo el gasto es atribuible a los inquilinos y no ha sido asumido por el propietario, el apunte no aparece en el informe.

Los importes negativos se muestran con signo negativo y se restan de la categoría correspondiente.

### Inmuebles subdivididos

En el informe de un inmueble `T` aparecen completos sus apuntes propios, tanto ingresos como gastos.

En el informe de cada local hijo aparecen sus apuntes propios y las partes de los ingresos y gastos del inmueble `T` que tenga asignadas mediante distribuciones persistidas.

Para los gastos repercutibles se consideran tanto las imputaciones persistidas como las pendientes de repercutir, de modo que únicamente aparezca la parte correspondiente al propietario.

Se conservan los repartos espaciales y las imputaciones ya guardadas. Solo se calculan las imputaciones todavía pendientes.


## Informe: Detalle de ingresos y gastos

Accesible desde **Informes → Detalle de ingresos y gastos**.

Presenta los ingresos y gastos anuales de un inmueble,
agrupados por categorías y subcategorías del plan contable,
con sus correspondientes subtotales y totales.

Los importes corresponden a las bases contables, sin IVA
ni retenciones. El informe termina con el resultado económico
del ejercicio, obtenido como diferencia entre ingresos y gastos.

Se trata de un informe económico, no de un cálculo del
rendimiento fiscal.

Opcionalmente, permite mostrar los importes también en
francos suizos (CHF), introduciendo manualmente el tipo
de cambio EUR/CHF.

El informe puede imprimirse y exportarse a Excel.
Si se seleccionan todos los inmuebles, únicamente está
disponible la exportación, que genera una hoja por inmueble,
incluidos los inactivos.

El tipo de cambio puede modificarse posteriormente en Excel,
actualizándose los importes en CHF.

Los totales en CHF se obtienen convirtiendo los correspondientes
totales en euros, por lo que pueden existir pequeñas diferencias
de redondeo respecto a la suma de los importes individuales.


## Informe: IVA. Resumen anual
------------------------------

El informe **IVA. Resumen anual** reúne en una única hoja los totales trimestrales de
todos los inmuebles incluidos en el ejercicio.

Dentro de cada trimestre separa:

- locales comerciales y otros contratos que generan factura;
- pisos y demás inmuebles cuyos contratos no generan factura.

La separación se determina por el contrato y su indicador de generación de factura, no únicamente por el tipo del inmueble.

Para cada inmueble se muestran los totales necesarios para revisar ingresos, gastos, IVA, retenciones y una estimación del rendimiento neto.

El resumen incluye también los totales generales del trimestre y del año.

### Estimación del rendimiento neto
----------------------------------

La estimación pretende aproximar el importe que conserva el propietario después
de gastos e impuestos.

Para los locales comerciales utiliza las retenciones reales
registradas.

Para pisos y otros inmuebles permite indicar un porcentaje
estimado de IRPF o IRNR, inicialmente del 24 %.

Por defecto, el porcentaje se aplica a los ingresos menos
los gastos. El usuario puede elegir aplicarlo a los ingresos
brutos, sin descontar gastos.

Cuando la base de estimación es negativa, Hacienda se
estima en cero.

Se trata de una estimación orientativa, no de un cálculo
fiscal definitivo.

El neto se calcula restando a los ingresos brutos los gastos y la retención real
o Hacienda estimada. El IVA se muestra por separado y no se descuenta del neto.


## Informe: IRNR. Modelo 210

Accesible desde **Informes → IRNR. Modelo 210**.

Proporciona los datos necesarios para preparar las declaraciones
anuales del IRNR, tanto por rendimientos del alquiler como por
rentas inmobiliarias imputadas.

Permite seleccionar el ejercicio, el tipo de gravamen y el
porcentaje de imputación. No contempla actualmente la deducción
de gastos.

Incluye también información sobre otras rentas inmobiliarias,
como las atribuidas por comunidades de propietarios.

Para obtener resultados correctos deben estar actualizados
los datos de propiedad y los valores catastrales de los inmuebles.

El informe puede imprimirse. Los datos del ejercicio en curso
son provisionales.


## Informe: IRPF. Informe anual

Accesible desde **Informes → IRPF. Informe anual**.

Informe destinado a facilitar la cumplimentación de Renta WEB
y la justificación de los ingresos y gastos declarados.

Actualmente se encuentra en desarrollo y todavía no debe
utilizarse para confeccionar declaraciones fiscales.

Se genera un informe por inmueble independiente o por inmueble
subdividido, incluyendo en este último caso todos sus locales hijos.

El informe comprende:

- Datos identificativos, de titularidad y fiscales del inmueble.
- Cálculo y justificación de la amortización del inmueble.
- Resumen fiscal por contrato.
- Límite de deducción de gastos de reparación y conservación.
- Desglose de gastos por proveedores para el Anexo D.
- Períodos desalquilados y renta inmobiliaria imputada.
- Justificación de los repartos de gastos.
- Detalle cronológico de ingresos y gastos por contrato.
- Ingresos pendientes de asignación, cuando existan.
- Rentas atribuidas por comunidades de propietarios.
- Gastos amortizables.
- Gastos pendientes de revisión fiscal.
- Totales fiscales de control.

### Período del informe

El informe comprende el ejercicio completo, desde el 1 de enero
hasta el 31 de diciembre, respetando las fechas de adquisición,
transmisión y vigencia de los contratos.

Se consideran los apuntes contabilizados en el ejercicio seleccionado.

Los informes de ejercicios todavía no finalizados son provisionales.

### Gastos y repartos

Los gastos de carácter anual, como seguros, IBI y tasas anuales,
deben registrarse indicando como período el ejercicio completo.

Los gastos sin período informado se consideran puntuales y se
asignan según la fecha del apunte.

Contab respeta los repartos espaciales y las imputaciones a contratos
ya contabilizados, calculando únicamente los repartos necesarios.

La sección de repartos muestra en una única tabla los importes
originales, sus destinos, los días correspondientes, los porcentajes
de participación cuando proceda y los importes asignados.

Las partes correspondientes a períodos desalquilados se muestran
en la justificación del reparto, pero no se incorporan a los gastos
de los contratos.

En el informe de IRPF se excluyen los gastos registrados con
tratamiento REPERCUTIR, según el criterio funcional adoptado
para este informe.

El detalle conserva los importes completos registrados en
la contabilidad. El resumen presenta los importes correspondientes
a la titularidad del usuario.

### Clasificación fiscal de los gastos

La clasificación fiscal es independiente del plan contable y se
define en la sección `[clasificacion_fiscal_irpf]` de `contab.ini`.

Cada categoría fiscal se configura indicando:

- Identificador estable.
- Nombre utilizado en el informe.
- Tratamiento fiscal.
- Categorías y subcategorías contables asociadas.

Se admiten cuatro tratamientos:

- `DEDUCIR`: incorporar el gasto al cálculo del rendimiento.
- `AMORTIZAR`: mostrar el gasto en el apartado de gastos
  amortizables, sin deducirlo directamente del rendimiento.
- `IGNORAR`: excluir expresamente el gasto del informe.
- `REVISAR`: mostrar el gasto en el apartado de gastos
  pendientes de revisión fiscal.

Una categoría fiscal puede agrupar varias categorías o
subcategorías contables.

La correspondencia específica de una subcategoría prevalece
sobre la correspondencia general de su categoría.

Todas las categorías contables de gastos deben disponer de
una clasificación fiscal predeterminada, incluidas las
clasificaciones inactivas utilizadas en apuntes históricos.

Las categorías fiscales pueden carecer de correspondencias
contables predeterminadas.

El resumen y el detalle del informe utilizan las denominaciones
de las categorías fiscales en lugar de las categorías contables.

El resumen presenta las categorías fiscales en el orden de
declaración en `contab.ini`.

Contab carga y valida la configuración fiscal cada vez que
se solicita un informe de IRPF. Si detecta un error, informa
al usuario y no genera el informe.

Una vez corregida la configuración, puede solicitarse nuevamente
el informe sin reiniciar Contab.

La configuración fiscal no afecta a los demás informes contables.

Los gastos contabilizados con tratamiento `REPERCUTIR` se
excluyen antes de aplicar la clasificación fiscal.

### Límite de deducción de gastos de reparación y conservación

Cuando existen gastos clasificados en la categoría fiscal
`REPARACIONES`, el informe presenta un apartado específico
con el cálculo de su límite de deducción.

El límite se determina a partir de los ingresos íntegros
anuales del conjunto del inmueble, independientemente del
número de contratos y, en los inmuebles subdivididos,
del número de locales.

Todos los importes de este apartado corresponden a la
titularidad del usuario.

Se muestran:

- Ingresos íntegros.
- Gastos de reparación y conservación del ejercicio.
- Límite de deducción.
- Gastos deducibles en el ejercicio.
- Gastos pendientes de deducción.
- Ejercicios en los que podrá deducirse el exceso,
  cuando exista.

El resumen fiscal, el desglose de proveedores y el detalle
de apuntes conservan los importes originales de los gastos,
sin aplicarles el límite de deducción.

En el cálculo del rendimiento neto se tiene en cuenta
únicamente el importe fiscalmente deducible.

Cuando se supera el límite y existen varios contratos,
se cuantifica el importe global pendiente de deducción.
Los rendimientos netos por contrato deberán determinarse
en Renta WEB.

La obtención del informe no modifica los apuntes contables
ni registra los gastos pendientes de deducción.


### Desglose de gastos por proveedores (Anexo D)

El informe incluye el desglose de proveedores necesario
para facilitar la cumplimentación del Anexo D del IRPF.

Los gastos se agrupan por contrato, categoría fiscal y NIF
del proveedor.

Se presentan los importes correspondientes a la titularidad
del usuario, respetando los repartos espaciales y temporales
de los gastos.

Los proveedores se ordenan por importe acumulado descendente.

El informe presenta individualmente hasta:

- Cinco proveedores de reparación y conservación.
- Dos proveedores de formalización de contratos.
- Dos proveedores de defensa jurídica.
- Dos proveedores de servicios personales de terceros.

Los gastos restantes se agrupan en el concepto Resto gastos.

Se muestra también el detalle individual de los apuntes que
componen ese importe, distinguiendo entre proveedores
identificados que exceden el límite y gastos sin NIF.

Cada apunte individualizado dispone de un enlace Editar,
que permite acceder al formulario de edición en una nueva
pestaña.

Una vez modificado el apunte, al actualizar el informe se
recalculan automáticamente los importes y la agrupación
de proveedores.

Los totales del desglose coinciden con los importes
correspondientes del resumen fiscal.

Los apartados vacíos se omiten.


### Gastos amortizables y pendientes de revisión fiscal

El informe presenta separadamente los gastos clasificados
como `AMORTIZAR` y `REVISAR`.

Estos gastos no se incluyen en el cálculo de los gastos
deducibles de los contratos.

Cada apartado muestra la fecha, categoría fiscal, concepto
e importe completo del apunte, así como el total del apartado.

En los inmuebles subdivididos se identifica también la unidad
a la que pertenece cada apunte.

Los apartados solo se muestran cuando contienen gastos.

Los gastos pendientes de revisión fiscal disponen de un
enlace **Editar**, que abre el formulario de edición del
apunte contable en una nueva pestaña, manteniendo abierto
el informe de IRPF.

Para actualizar el contenido del informe después de modificar
un apunte, basta con recargar la página del informe.

Los enlaces de edición no se incluyen en la versión impresa.

### Amortización

El informe calcula la amortización correspondiente al ejercicio,
distinguiendo entre inmuebles en plena propiedad y derechos de
usufructo vitalicio.

Para inmuebles en plena propiedad se determina la base amortizable
comparando el coste de adquisición correspondiente a la construcción
con su valor catastral.

Para los derechos de usufructo vitalicio se utiliza el coste de
adquisición del propio derecho, incluidos los gastos de adquisición.

Actualmente se aplica un porcentaje de amortización del 3 %.

La amortización se calcula proporcionalmente a los días arrendados
y, en los inmuebles subdivididos, a la participación de cada local.

No se amortizan los períodos desalquilados.

Se tienen en cuenta el límite acumulado de amortización y, en los
usufructos, el límite correspondiente a los ingresos íntegros
del arrendamiento.

La amortización acumulada de ejercicios anteriores se obtiene
exclusivamente de los importes registrados en Contab. Estos datos
pueden no representar el histórico completo.

El informe muestra:

- Los datos utilizados para determinar la base amortizable.
- El porcentaje de amortización aplicado.
- La amortización anual y la correspondiente a los días arrendados.
- Los límites aplicables.
- La amortización total del inmueble o derecho.
- La amortización ajustada al porcentaje de titularidad.

El resumen fiscal presenta la amortización correspondiente a
cada contrato, ajustada a la titularidad del usuario.

Cuando faltan datos necesarios para calcular la amortización,
esta y los rendimientos netos que dependen de ella quedan
pendientes de cálculo.

La consulta del informe no modifica los datos fiscales almacenados.
El usuario registrará posteriormente la amortización efectivamente
aplicada, utilizando el importe total y no el ajustado a su
porcentaje de titularidad.

No se contemplan todavía las mejoras del inmueble ni la
amortización de los bienes muebles cedidos con el arrendamiento.

### Reducción por arrendamiento de vivienda

El informe propone el porcentaje ordinario de reducción
correspondiente a cada contrato de arrendamiento de vivienda.

Para determinar el porcentaje se tienen en cuenta el ejercicio
fiscal consultado y la fecha de inicio del contrato, considerada
como fecha de celebración.

Los criterios implementados son:

- Ejercicios hasta 2023: 60 %.
- Ejercicios desde 2024, para contratos anteriores al
  26 de mayo de 2023: 60 %.
- Ejercicios desde 2024, para contratos celebrados a partir
  del 26 de mayo de 2023: 50 %.

No se aplican reducciones a locales comerciales ni a plazas
de garaje alquiladas independientemente.

Contab no determina automáticamente los porcentajes derivados
de circunstancias fiscales especiales.

Para los nuevos contratos sujetos al régimen iniciado en
diciembre de 2026 se mantiene el 50 % como porcentaje propuesto,
que el usuario deberá revisar.

La reducción se aplica exclusivamente sobre el rendimiento
neto positivo correspondiente a cada contrato, una vez
descontados los gastos y la amortización.

El resumen muestra el porcentaje propuesto, el importe de
la reducción y el rendimiento neto reducido.

El porcentaje mostrado debe ser revisado por el usuario
antes de confeccionar la declaración.


### Criterios de exportación a Excel

La futura exportación permitirá al usuario revisar y ajustar
los datos del informe, recalculando automáticamente los
resultados que dependan de ellos.

Se conservarán como fórmulas de Excel, siempre que resulte
razonablemente sencillo:

- Los subtotales y totales.
- La aplicación de porcentajes.
- Las operaciones aritméticas.
- Los rendimientos netos y reducidos.
- Los totales generales de control.

Los cálculos fiscales complejos y los repartos contables
se exportarán como resultados calculados por Contab.

Los porcentajes se exportarán como valores numéricos
editables, con formato de porcentaje.

En particular, la modificación del porcentaje de reducción
por arrendamiento deberá actualizar automáticamente el importe
de la reducción, el rendimiento neto reducido del contrato
y los correspondientes totales del informe.

No se duplicará en Excel la complejidad de los servicios
de cálculo de Contab.

Las modificaciones realizadas en Excel no alterarán los
datos almacenados en Contab.
