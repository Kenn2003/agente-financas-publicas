(function () {
    const scriptUrl = "https://vlibras.gov.br/app/vlibras-plugin.js";
    let scriptElement = null;
    let loading = false;

    function officialButton() {
        return (window.VLibrasWidget && window.VLibrasWidget.initBtn)
            || document.querySelector("#vlibras-button");
    }

    function prepareOfficialButton() {
        const button = officialButton();
        if (!button) return null;
        button.style.setProperty("display", "none", "important");
        button.setAttribute("aria-hidden", "true");
        button.setAttribute("tabindex", "-1");
        return button;
    }

    function waitForWidget(launcher, attempts) {
        const button = prepareOfficialButton();
        if (button) {
            loading = false;
            launcher.disabled = false;
            launcher.removeAttribute("aria-busy");
            launcher.title = "VLibras carregado. Use o X do painel para fechar.";
            button.click();
            return;
        }

        if (attempts >= 150) {
            loading = false;
            launcher.disabled = false;
            launcher.removeAttribute("aria-busy");
            launcher.title = "VLibras não carregou. Clique para tentar novamente.";
            return;
        }
        window.setTimeout(function () {
            waitForWidget(launcher, attempts + 1);
        }, 100);
    }

    document.addEventListener("click", function (event) {
        const launcher = event.target.closest("#vlibras-launcher");
        if (!launcher) return;

        const button = prepareOfficialButton();
        if (button) {
            button.click();
            return;
        }
        if (loading) return;

        loading = true;
        launcher.disabled = true;
        launcher.setAttribute("aria-busy", "true");

        if (!scriptElement) {
            scriptElement = document.createElement("script");
            scriptElement.src = scriptUrl;
            scriptElement.async = true;
            scriptElement.onload = function () {
                waitForWidget(launcher, 0);
            };
            scriptElement.onerror = function () {
                loading = false;
                launcher.disabled = false;
                launcher.removeAttribute("aria-busy");
                launcher.title = "VLibras não carregou. Clique para tentar novamente.";
                scriptElement.remove();
                scriptElement = null;
            };
            document.head.appendChild(scriptElement);
        } else {
            waitForWidget(launcher, 0);
        }
    });
})();
