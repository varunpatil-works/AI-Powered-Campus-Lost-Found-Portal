document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("form[data-ai-submit]").forEach((form) => {
    form.addEventListener("submit", () => {
      if (!form.checkValidity()) return;
      const button = form.querySelector('button[type="submit"]');
      if (!button) return;
      button.disabled = true;
      button.innerHTML = '<span class="spinner-border spinner-border-sm me-2" aria-hidden="true"></span>Saving report and searching photos…';
    });
  });

  document.querySelectorAll("[data-confirm]").forEach((button) => {
    button.addEventListener("click", (event) => {
      if (!window.confirm(button.dataset.confirm)) event.preventDefault();
    });
  });

  const imageInput = document.querySelector('input[type="file"][multiple]');
  const preview = document.getElementById("image-preview");
  if (imageInput && preview) {
    imageInput.addEventListener("change", () => {
      preview.replaceChildren();
      Array.from(imageInput.files || []).slice(0, 5).forEach((file) => {
        if (!file.type.startsWith("image/")) return;
        const image = document.createElement("img");
        image.alt = `Preview: ${file.name}`;
        image.className = "rounded-3";
        image.style.cssText = "width:88px;height:72px;object-fit:cover;border:1px solid #e7ebf3";
        image.src = URL.createObjectURL(file);
        image.onload = () => URL.revokeObjectURL(image.src);
        preview.append(image);
      });
    });
  }
});
