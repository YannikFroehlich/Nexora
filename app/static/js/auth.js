// Focus the error summary so screen readers announce it (same as base.js on the other pages).
const errorSummary = document.querySelector("[data-error-summary]");
if (errorSummary) addEventListener("load", () => errorSummary.focus(), {once: true});
