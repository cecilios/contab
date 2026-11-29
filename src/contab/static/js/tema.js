/* Preferencia de presentación local al navegador. */
(function () {
    "use strict";

    const clave = "contab-tema";
    const raiz = document.documentElement;
    let tema = "claro";

    try {
        if (localStorage.getItem(clave) === "oscuro") {
            tema = "oscuro";
        }
    } catch (error) {
        // El almacenamiento puede estar deshabilitado.
    }

    raiz.dataset.tema = tema;

    document.addEventListener("DOMContentLoaded", function () {
        const boton = document.getElementById("selector-tema");
        if (!boton) {
            return;
        }

        const luna = document.getElementById("tema-luna");
        const sol = document.getElementById("tema-sol");

        function actualizarBoton() {
            const oscuro = tema === "oscuro";
            const etiqueta = oscuro
                ? "Cambiar a modo claro"
                : "Cambiar a modo oscuro";
            boton.title = etiqueta;
            boton.setAttribute("aria-label", etiqueta);
            luna.toggleAttribute("hidden", oscuro);
            sol.toggleAttribute("hidden", !oscuro);
        }

        boton.addEventListener("click", function () {
            tema = tema === "oscuro" ? "claro" : "oscuro";
            raiz.dataset.tema = tema;
            actualizarBoton();

            try {
                localStorage.setItem(clave, tema);
            } catch (error) {
                // El cambio sigue siendo válido en la página actual.
            }
        });

        actualizarBoton();
        boton.hidden = false;
    });
}());
