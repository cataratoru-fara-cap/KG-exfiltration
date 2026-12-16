// Portail MemeAtlas — un peu de JavaScript, sans chaîne de compilation.
// - l'éditeur SPARQL (YASQE, de YASGUI) remplace les <textarea class="sparql"> ;
// - htmx envoie le texte de l'éditeur ;
// - les boutons data-confirmer demandent confirmation ;
// - les liens data-exemple chargent une requête d'exemple dans l'éditeur.
(function () {
  "use strict";
  const editeurs = new Map();

  function monter(racine) {
    if (typeof Yasqe === "undefined") return;           // sans JS : simple textarea
    racine.querySelectorAll("textarea.sparql:not([data-yasqe])").forEach((ta) => {
      ta.setAttribute("data-yasqe", "1");
      const hote = document.createElement("div");
      hote.className = "hote-yasqe";
      ta.parentNode.insertBefore(hote, ta);
      ta.hidden = true;
      const y = new Yasqe(hote, {
        value: ta.value,
        persistenceId: null,             // le serveur fournit le texte, pas localStorage
        showQueryButton: false,          // la soumission passe par la file, pas par YASQE
        consumeShareLink: null,
        createShareableLink: null,
        // Yasqe's own checker does not know SPARQL-star (<< … >>) and flags valid
        // queries: the server validates with Jena's parser and gives line and column.
        syntaxErrorCheck: false,
        resizeable: true,
        editorHeight: ta.dataset.hauteur || "260px",
        readOnly: ta.readOnly ? "nocursor" : false,
      });
      ["property", "class"].forEach((c) => { try { y.disableCompleter(c); } catch (e) {} });
      y.on("change", () => { ta.value = y.getValue(); });
      editeurs.set(ta, y);
    });
  }

  document.addEventListener("DOMContentLoaded", () => monter(document));
  document.addEventListener("htmx:afterSwap", (e) => monter(e.target));

  // htmx lit les champs du formulaire : on s'assure que le textarea suit l'éditeur.
  document.addEventListener("htmx:configRequest", (e) => {
    const form = e.detail.elt.closest ? e.detail.elt.closest("form") : null;
    if (!form) return;
    form.querySelectorAll("textarea.sparql").forEach((ta) => {
      const y = editeurs.get(ta);
      if (y && ta.name) e.detail.parameters[ta.name] = y.getValue();
    });
  });
  document.addEventListener("submit", (e) => {
    e.target.querySelectorAll("textarea.sparql").forEach((ta) => {
      const y = editeurs.get(ta);
      if (y) ta.value = y.getValue();
    });
  }, true);

  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-confirmer]");
    if (b && !window.confirm(b.dataset.confirmer)) {
      e.preventDefault();
      e.stopImmediatePropagation();
    }
    const enr = e.target.closest("[data-enregistrer]");
    if (enr) {
      const ta = document.querySelector(enr.dataset.enregistrer);
      const y = ta && editeurs.get(ta);
      const texte = y ? y.getValue() : (ta ? ta.value : "");
      e.preventDefault();
      window.location = enr.href + "?texte=" + encodeURIComponent(texte);
    }
    const ex = e.target.closest("[data-exemple]");
    if (ex) {
      const ta = document.querySelector("#console-texte");
      const src = document.getElementById(ex.dataset.exemple);
      if (ta && src) {
        e.preventDefault();
        const y = editeurs.get(ta);
        const q = src.content ? src.content.textContent : src.textContent;
        if (y) y.setValue(q); else ta.value = q;
      }
    }
  }, true);
})();
