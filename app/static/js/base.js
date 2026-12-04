(() => {
    const header = document.querySelector(".site-header");
    const menuButton = document.querySelector("#mobile-menu-toggle");
    const menu = document.querySelector("#header-menu");

    if (!header || !menuButton || !menu) {
        return;
    }

    // Same breakpoint as the narrow header in base.css
    const mobileQuery = window.matchMedia("(max-width: 860px)");
    const firstMenuLink = menu.querySelector("a");

    const setMenuOpen = (isOpen, moveFocus = false) => {
        const canOpen = mobileQuery.matches;
        const nextOpen = canOpen && isOpen;

        header.classList.toggle("is-menu-open", nextOpen);
        menuButton.setAttribute("aria-expanded", String(nextOpen));
        menuButton.setAttribute(
            "aria-label",
            nextOpen ? menuButton.dataset.closeLabel : menuButton.dataset.openLabel,
        );
        menu.hidden = canOpen && !nextOpen;

        if (nextOpen && moveFocus) {
            firstMenuLink?.focus();
        }
    };

    header.classList.add("has-mobile-menu");

    menuButton.addEventListener("click", () => {
        setMenuOpen(!header.classList.contains("is-menu-open"), true);
    });

    menu.addEventListener("click", (event) => {
        if (event.target.closest("a")) {
            setMenuOpen(false);
        }
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && header.classList.contains("is-menu-open")) {
            setMenuOpen(false);
            menuButton.focus();
        }
    });

    document.addEventListener("click", (event) => {
        if (
            header.classList.contains("is-menu-open")
            && !header.contains(event.target)
        ) {
            setMenuOpen(false);
        }
    });

    mobileQuery.addEventListener("change", () => {
        setMenuOpen(false);
    });

    setMenuOpen(false);
})();

(() => {
    // Account menu in the header is a <details>: close it on a click outside and on Escape.
    const accountMenu = document.querySelector(".account-menu");

    if (!accountMenu) {
        return;
    }

    document.addEventListener("click", (event) => {
        if (accountMenu.open && !accountMenu.contains(event.target)) {
            accountMenu.open = false;
        }
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && accountMenu.open) {
            accountMenu.open = false;
            accountMenu.querySelector("summary").focus();
        }
    });
})();

(() => {
    const errorSummary = document.querySelector("[data-error-summary]");

    if (errorSummary) {
        const focusSummary = () => window.setTimeout(() => errorSummary.focus(), 0);

        if (document.readyState === "complete") {
            focusSummary();
        } else {
            window.addEventListener("load", focusSummary, {once: true});
        }
    }
})();

(() => {
    document.addEventListener("submit", (event) => {
        const form = event.target.closest("[data-confirm-action]");

        if (form && !window.confirm(form.dataset.confirmAction)) {
            event.preventDefault();
        }
    });
})();
