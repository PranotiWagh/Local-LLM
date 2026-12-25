const TOKEN_KEY = "localchat_token";

function showAuthAlert(message, kind = "error") {
  const alert = document.getElementById("auth-alert");
  alert.textContent = message;
  alert.className = `alert alert-${kind}`;
  alert.hidden = false;
}

async function submitAuth(event) {
  event.preventDefault();
  const form = event.currentTarget;
  if (!form.checkValidity()) {
    const invalidField = [...form.elements].find((field) => !field.checkValidity());
    showAuthAlert(invalidField.validationMessage);
    invalidField.focus();
    return;
  }
  const values = Object.fromEntries(new FormData(form).entries());
  const endpoint = form.id === "register-form" ? "/api/register" : "/api/login";
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  button.textContent = "Please wait…";

  try {
    const response = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(values),
    });
    const result = await response.json();
    if (!response.ok) {
      const detail = result.detail;
      throw new Error(typeof detail === "string" ? detail : "Please check the form and try again.");
    }
    localStorage.setItem(TOKEN_KEY, result.token);
    showAuthAlert("Account ready. Opening your chats…", "success");
    window.location.assign("/chat");
  } catch (error) {
    showAuthAlert(error.message || "Could not connect to the local server.");
    button.disabled = false;
    button.textContent = form.id === "register-form" ? "Create account →" : "Log in →";
  }
}

document.addEventListener("DOMContentLoaded", () => {
  if (localStorage.getItem(TOKEN_KEY)) {
    window.location.replace("/chat");
    return;
  }
  const form = document.querySelector("#login-form, #register-form");
  if (form) form.addEventListener("submit", submitAuth);
});
