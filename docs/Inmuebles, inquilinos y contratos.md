# Inmuebles, inquilinos y contratos
====================================

## Finalidad
------------

Inmuebles, inquilinos y contratos forman la base de Contab. Su función es conservar los datos estables necesarios para:

- conocer a qué propiedad corresponde cada ingreso o gasto;
- determinar quién ocupa cada unidad alquilable;
- calcular la renta vigente;
- preparar la facturación y los ingresos previstos;
- clasificar y agrupar correctamente la información contable.

El sistema está pensado para una cartera personal de menos de diez inmuebles. Debe ser robusto y claro, pero sin procesos complejos propios de una aplicación comercial de gestión inmobiliaria.

## Conceptos principales
------------------------

Se utiliza la siguiente terminología:

- **Inmueble:** propiedad física o jurídica a la que se imputan ingresos y gastos.
- **Local:** unidad susceptible de alquiler, con independencia de que sea un local comercial, un piso o una plaza de garaje.
- **Inquilino:** persona física o jurídica que figura como titular de un contrato.
- **Contrato:** relación entre una unidad alquilable y uno o varios inquilinos durante un período determinado.

En el caso habitual, un inmueble coincide con una única unidad alquilable. Cuando una propiedad está subdividida, se distingue entre el inmueble completo y cada una de sus partes alquilables.

## Inmuebles individuales
-------------------------

Un piso, un local comercial o una plaza de garaje que no estén subdivididos se registran directamente como inmuebles independientes.

Cada inmueble contiene los datos necesarios para identificarlo y utilizarlo en contratos, contabilidad e informes, entre ellos:

- referencia interna;
- tipo;
- código utilizado en facturación;
- descripción y dirección;
- participación;
- datos catastrales;
- ruta base para sus documentos;
- estado activo o inactivo.

La referencia debe ser breve, estable y fácilmente reconocible por el usuario, porque se utiliza en listados, documentos e informes.

## Inmuebles subdivididos
-------------------------

Algunas propiedades, normalmente locales comerciales, están divididas en varias unidades alquilables. La estructura conceptual es:

> Inmueble subdividido → Local A, Local B, Local C

Para representarla de forma sencilla:

- se crea un inmueble de tipo **T** para la propiedad completa;
- se crea un inmueble independiente para cada parte alquilable;
- cada parte selecciona como padre el inmueble subdividido;
- cada parte indica su porcentaje de participación.

El inmueble de tipo **T** representa la propiedad común y tiene una participación del 100 %. No puede tener contrato porque no es una unidad alquilable.

Los contratos y sus ingresos se asignan a los locales hijo. Los gastos comunes, como el IBI, el seguro o la comunidad, pueden asignarse al inmueble subdividido.

La jerarquía se muestra claramente en el listado para distinguir la propiedad completa de sus partes.

## Participación
----------------

La participación representa el porcentaje que corresponde a cada local dentro de un inmueble subdividido.

Los hijos de un inmueble de tipo `T` deben tener participaciones positivas cuya suma sea exactamente el 100 %.

Cuando se registra un apunte contable en el inmueble `T`, Contab utiliza esas participaciones para generar inmediatamente una distribución persistente entre los locales hijo.

La distribución conserva como instantánea:

- el local;
- la participación utilizada;
- base;
- IVA;
- retención;
- total.

Las participaciones pueden corregirse durante la configuración
inicial del inmueble subdividido.

Una vez registrados repartos de gastos comunes, no se permite
modificar las participaciones de sus locales ni incorporar
nuevos locales al inmueble subdividido.

La suma de las participaciones debe ser exactamente el 100 %
antes de registrar un gasto que requiera su distribución.

La participación realiza únicamente el reparto espacial. La posible atribución posterior del gasto a contratos se calcula separadamente según el período del apunte y la vigencia temporal de los contratos.

## Estado del inmueble
----------------------

Desde el listado de inmuebles se puede activar o desactivar
cada inmueble.

Los inmuebles inactivos se conservan a efectos históricos.

No se permite desactivar un inmueble que tenga contratos
vigentes o de inicio futuro.

Para desactivar un inmueble subdividido deben desactivarse
previamente todos sus inmuebles hijos.

Para activar un inmueble hijo debe estar activo el inmueble
subdividido al que pertenece.

Tampoco se permite incorporar nuevos locales a un inmueble
subdividido inactivo.

La activación y desactivación de un inmueble no modifica
automáticamente el estado de otros inmuebles ni de sus contratos.

Cuando una operación no está permitida, la pantalla de
confirmación muestra el motivo.

Los informes de un ejercicio pueden incluir inmuebles inactivos
cuando tengan apuntes contabilizables durante ese año.

## Edición de inmuebles
-----------------------

Desde el listado de inmuebles, la opción **Editar** permite
corregir los datos registrados.

Para conservar la coherencia del histórico se aplican las
siguientes restricciones:

- No puede modificarse la pertenencia a un inmueble subdividido.
- No puede convertirse un inmueble en subdividido, o viceversa,
  cuando existe histórico contractual o económico.
- No puede cambiarse el tipo de un inmueble subdividido
  que tiene hijos.
- No pueden modificarse las participaciones de los locales
  cuando existen repartos registrados del inmueble padre.

Se permite corregir el tipo entre piso, local y garaje.

La referencia, los datos descriptivos y los datos de propiedad
permanecen editables.

El código de facturación también puede modificarse. Cuando existen
facturas registradas, el formulario advierte de que el cambio
afectará a la numeración de las próximas facturas.

Las facturas anteriores conservan su numeración original.

El formulario refleja las restricciones aplicables a cada inmueble.

## Datos catastrales y fiscales
-----------------------------------

Desde el enlace Datos fiscales del listado de inmuebles se pueden consultar y mantener los valores fiscales de cada ejercicio.

La pantalla permite crear y editar los datos directamente en una
tabla, indicando los valores catastrales del suelo y de la
construcción, el año de la última revisión catastral y la
amortización aplicada.

El año de revisión catastral es opcional y puede dejarse en blanco
si se desconoce.

Al crear un nuevo ejercicio, se proponen los valores catastrales
y el año de revisión del último ejercicio registrado. La
amortización aplicada se inicializa a cero.

Esta información se mantiene para inmuebles independientes y para inmuebles subdivididos completos, no para sus locales hijos.

La amortización aplicada se registra por su importe total,
correspondiente al 100 % del inmueble o del derecho de usufructo,
independientemente del porcentaje de titularidad del usuario.

Los informes fiscales calculan posteriormente la parte
correspondiente a dicha titularidad.

El informe anual de IRPF muestra ambos importes para facilitar
tanto la declaración fiscal como el mantenimiento de estos datos.

La generación del informe no actualiza automáticamente la
amortización aplicada.

## Inquilinos
-------------

Un inquilino puede ser una persona física o una entidad. Su NIF es el principal dato para identificarlo y evitar duplicados.

Si al crear un contrato se introduce un NIF ya registrado, Contab reutiliza el inquilino existente. El nombre indicado debe coincidir con el guardado.

Cuando un mismo NIF aparece con un nombre diferente, Contab muestra el conflicto y no guarda el contrato. Esto evita que una errata cree identidades contradictorias.

El usuario debe decidir si:

- corrige el nombre introducido en el contrato; o
- modifica previamente los datos del inquilino cuando el nombre almacenado sea el incorrecto.

No se normalizan automáticamente diferencias relevantes de escritura porque podrían ocultar un error real.

## Titulares del contrato
-------------------------

Un contrato debe tener al menos un titular y puede tener varios.

Los titulares se mantienen ordenados. Todos se relacionan con registros de inquilinos, lo que permite reutilizar sus datos sin duplicarlos.

El contrato conserva la relación con sus titulares, mientras que los datos personales generales se mantienen en el registro del inquilino.

## Contratos
------------

Los nuevos contratos sólo pueden asignarse a unidades alquilables activas.

No puede crearse para:

- un inmueble subdividido de tipo **T**;
- un inmueble inactivo;
- un período que se solape con otro contrato del mismo inmueble.

Al editar un contrato existente se permite conservar su inmueble
original aunque haya pasado a estar inactivo.

El contrato recoge:

- fecha de inicio;
- fecha de vencimiento orientativa, opcional;
- fecha de resolución, cuando exista;
- fecha desde la que comienza la facturación o previsión de ingresos;
- titulares;
- fianza;
- renta;
- revisiones previstas;
- datos necesarios para facturar;
- destino del local, cuando resulte útil para identificar su actividad.

La finalización de un contrato no elimina su información. Permite conservar la relación histórica mínima necesaria para contabilidad e informes.

Desde **Nuevo contrato** pueden registrarse contratos históricos
ya finalizados, indicando su fecha de resolución, sin necesidad
de introducirlos en orden cronológico.

## Fechas del contrato
----------------------

Las fechas deben mantener una secuencia coherente:

- el vencimiento no puede ser anterior al inicio;
- la facturación no puede comenzar antes del contrato;
- la fecha de inicio de facturación debe ser el primer día de un mes;
- la finalización no puede ser anterior al inicio;
- una revisión no puede ser anterior al comienzo del contrato.

La fecha de vencimiento es orientativa y opcional. Cuando
se indica, debe respetar las prórrogas registradas.

Al crear, editar o finalizar un contrato, Contab comprueba
que su período de vigencia no se solape con el de otro
contrato del mismo inmueble. El vencimiento orientativo
no interviene en esta comprobación.

Las opciones Editar y Finalizar aplican las mismas restricciones
sobre la fecha de finalización. No se permite establecer una fecha
que deje fuera de la vigencia del contrato rentas posteriores,
revisiones resueltas, ajustes, anexos o períodos de alquiler
ya facturados o contabilizados.

Las revisiones pendientes no impiden finalizar un contrato.

Cuando existen gastos imputados o solicitudes de reembolso,
se muestra una advertencia sobre las posibles consecuencias
de modificar la fecha de finalización.

## Contratos con y sin factura
------------------------------

Cada contrato indica si genera factura.

Cuando genera factura, son obligatorios los datos necesarios
para emitirla, así como la fecha y el método de la primera
revisión de renta.

Cuando no genera factura:

- los datos de facturación son opcionales;
- la primera revisión puede dejarse sin definir;
- si se indica una revisión, deben cumplimentarse tanto
  su fecha como su método;
- el contrato sigue generando ingresos contables y
  movimientos previstos para conciliación.

El formulario actualiza los asteriscos de los campos obligatorios
al marcar o desmarcar la opción Genera factura.

Los datos fiscales y de facturación pueden corregirse desde
la edición del contrato. Las modificaciones no alteran las
facturas ya registradas.

## Edición de contratos

Desde el listado de contratos, la opción **Editar** permite corregir los datos registrados.

Para conservar la coherencia del histórico, algunos campos dejan de ser modificables cuando existen determinadas operaciones:

| Campo | Cuándo queda protegido |
|---|---|
| Inmueble y titulares | Cuando existen anexos u operaciones económicas asociadas. |
| Fecha de inicio | Cuando existe histórico contractual posterior al inicial o histórico económico. |
| Inicio de facturación y Genera factura | Cuando existen alquileres facturados o contabilizados. |
| Renta inicial | Cuando existen alquileres registrados, revisiones resueltas, rentas posteriores o anexos de cambio de renta. |
| Fecha y método de primera revisión | Cuando existen revisiones resueltas o posteriores. |

El formulario muestra los campos protegidos como no editables. Se permite reordenar los titulares existentes, pero no sustituirlos, añadirlos ni eliminarlos cuando el contrato está protegido.

Para corregir el nombre o NIF de un titular existente debe utilizarse la opción **Editar** del listado de inquilinos.

La fianza y los datos fiscales y de facturación pueden seguir corrigiéndose.

La edición del contrato no permite eliminar una revisión de renta existente ni modifica las operaciones económicas ya registradas.

## Concepto y destino
---------------------

El concepto de factura describe el alquiler y se completará posteriormente con el período facturado.

El destino identifica el uso o negocio desarrollado en el local, por ejemplo, ferretería. Es un dato diferente del concepto de factura y puede resultar útil en documentos e informes.

## Rentas
---------

La renta se mantiene separada del contrato para poder conservar sus cambios a lo largo del tiempo.

Cada renta tiene una fecha de efecto. La renta vigente en una fecha es la última cuyo inicio no sea posterior a dicha fecha.

El contrato comienza con una renta inicial y las revisiones o anexos posteriores pueden generar nuevas rentas.

Los importes se manejan siempre como cantidades monetarias positivas.

## Revisiones de renta
----------------------

Un contrato puede contener la fecha de su primera revisión
de renta y el método que debe utilizarse.

Estos datos son obligatorios en contratos que generan factura
y opcionales en los demás. Cuando inicialmente no se ha definido
una revisión, puede incorporarse posteriormente desde la edición
del contrato.

Los métodos previstos incluyen:

- IPC nacional;
- IPC autonómico;
- IRAV;
- actualización fija.

Los tres índices externos tienen el mismo tratamiento en Contab. Su nombre sólo ayuda al usuario a saber qué porcentaje debe buscar e introducir. La aplicación no descarga índices automáticamente.

La revisión detallada se integrará con la facturación cuando exista un caso real de uso. Debe actualizar la renta contractual y, cuando corresponda, calcular atrasos.

## Anexos de contrato
---------------------

Los cambios contractuales formalizados mediante un anexo se conservan separados del contrato original para mantener el histórico de sus modificaciones.

Actualmente se contemplan los siguientes tipos:

- **PRORROGA**, para ampliar la fecha de vencimiento;
- **CAMBIO_RENTA**, para cambios permanentes o temporales de la renta;
- **CARENCIA**, para establecer un período durante el que no debe prepararse la facturación ordinaria del alquiler.

Cada anexo registra como mínimo:

- el contrato al que pertenece;
- la fecha del anexo;
- su tipo;
- una descripción opcional.

Los datos específicos dependen del tipo de anexo.

### Prórroga

Una prórroga establece una nueva fecha de vencimiento del contrato,
aunque anteriormente no se hubiera indicado ninguna.

La nueva fecha debe ser posterior a los vencimientos ya registrados.


### Cambio de renta

Un cambio permanente genera una nueva `RentaContrato` desde la fecha indicada.

Un cambio temporal utiliza un `AjusteRenta` durante un período delimitado sin alterar permanentemente la renta contractual.

### Carencia

Un anexo de tipo `CARENCIA` establece un período completo de meses durante el cual no debe prepararse la factura ordinaria del contrato.

Registra:

```text
fecha_desde
fecha_hasta
```

Las reglas actuales son:

- `fecha_desde` debe ser el primer día de un mes;
- `fecha_hasta` debe ser el último día de un mes;
- `fecha_hasta` no puede ser anterior a `fecha_desde`;
- la carencia no puede comenzar antes del contrato;
- dos períodos de carencia del mismo contrato no pueden solaparse;
- un contrato puede tener varias carencias si sus períodos están separados.

La fecha del propio anexo no puede ser anterior al inicio del contrato.

La carencia no se representa como una renta de importe cero ni como un ajuste temporal de renta. Su significado es distinto: durante esos meses no existe una factura ordinaria que preparar.

Una vez terminado el período de carencia, el contrato vuelve a seguir las reglas normales de facturación a partir del mes siguiente.

Por ahora este tratamiento está integrado únicamente en los contratos que generan factura. No se ha extendido a la sección **Otros**, porque no existe actualmente un caso real que requiera anexos de carencia en contratos sin factura.

## Carga inicial de contratos antiguos
---------------------------------------

Contab no pretende reconstruir la historia completa de contratos anteriores a su implantación.

Para la carga inicial se adopta una solución práctica:

- si no hay anexos relevantes, la renta inicial registrada puede ser la renta vigente;
- si existen anexos, el último puede reflejar la renta vigente;
- una nota puede aclarar la renta que figuraba realmente en el documento y que el importe introducido corresponde a la situación actual;
- la próxima revisión se registra con su fecha futura real.

No se crean anexos ficticios, estados especiales de carga ni procesos de reconstrucción histórica.

La trazabilidad completa se mantendrá para los contratos y cambios realizados a partir del uso efectivo de Contab.

## Corrección de datos
----------------------

Los datos maestros deben corregirse en su lugar de origen:

- los datos personales, en el inquilino;
- los datos físicos y fiscales, en el inmueble;
- las condiciones del alquiler, en el contrato;
- los cambios económicos, mediante rentas, revisiones o anexos.

Así, facturación, contabilidad, conciliación e informes utilizan una fuente común y no necesitan pantallas específicas para corregir copias de los mismos datos.

## Alcance actual
-----------------

Actualmente Contab permite:

- crear y modificar inmuebles;
- representar inmuebles subdivididos y sus partes;
- mostrar su jerarquía en el listado;
- crear y reutilizar inquilinos;
- detectar conflictos entre NIF y nombre;
- crear y editar contratos con varios titulares;
- impedir contratos incompatibles o solapados;
- distinguir contratos con y sin factura;
- mantener rentas y revisiones previstas;
- registrar anexos de prórroga y cambios de renta;
- registrar anexos de carencia con un período de meses completos;
- evitar la preparación de facturas ordinarias durante una carencia contractual;
- consultar el histórico de anexos del contrato;
- utilizar estos datos en contabilidad e informes.
- consultar e imprimir la situación económica individual
  y el resumen de todos los contratos;


## Situación económica de los contratos

Desde **Informes** se puede acceder a las siguientes consultas.
La situación económica individual también está accesible desde
**Contratos**:

- **Situación económica:** muestra las obligaciones, los cobros,
  las devoluciones y el saldo de un contrato entre dos fechas.
- **Resumen económico:** muestra la situación de los contratos
  desde el comienzo del ejercicio hasta la fecha seleccionada,
  incluyendo los saldos acumulados y los reembolsos pendientes
  de solicitar.

Ambas consultas utilizan por defecto la fecha actual como fecha
final y se pueden imprimir.

Desde el resumen se puede acceder al detalle de cada contrato,
conservando el período consultado, y a **Revisar conciliación**.


## Evolución prevista
---------------------

Las ampliaciones se harán únicamente cuando sean necesarias para facturación, conciliación o informes.

Entre las necesidades previsibles están:

- completar el tratamiento automático de revisiones de renta;
- utilizar el destino del local en documentos e informes;
- incorporar los valores catastrales a informes fiscales;
- emplear las rutas documentales al generar facturas;
- utilizar las distribuciones e imputaciones ya registradas en los informes fiscales que lo requieran.

El criterio rector es mantener un modelo suficientemente previsor, pero desarrollar sólo la interfaz y los procesos que aporten utilidad real al cliente.
