(function () {
  const form = document.getElementById("chat-form");
  const textarea = document.getElementById("chat-message");
  const windowEl = document.getElementById("chat-window");
  const sendBtn = document.getElementById("chat-send");

  function scrollToBottom() {
    windowEl.scrollTop = windowEl.scrollHeight;
  }

  function addBubble(role, text) {
    const empty = windowEl.querySelector(".chat__empty");
    if (empty) empty.remove();

    const div = document.createElement("div");
    div.className = "bubble bubble--" + role;

    const label = document.createElement("span");
    label.className = "bubble__label";
    label.textContent = role === "user" ? "You" : "Coach";

    const p = document.createElement("p");
    p.textContent = text;

    div.appendChild(label);
    div.appendChild(p);
    windowEl.appendChild(div);
    scrollToBottom();
    return div;
  }

  function addTyping() {
    const div = document.createElement("div");
    div.className = "bubble bubble--assistant bubble--typing";
    div.id = "typing-indicator";
    div.innerHTML =
      '<span class="bubble__label">Coach</span>' +
      '<p><span class="dot"></span><span class="dot"></span><span class="dot"></span></p>';
    windowEl.appendChild(div);
    scrollToBottom();
  }

  function removeTyping() {
    const el = document.getElementById("typing-indicator");
    if (el) el.remove();
  }

  textarea.addEventListener("input", function () {
    this.style.height = "auto";
    this.style.height = Math.min(this.scrollHeight, 160) + "px";
  });

  textarea.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      form.requestSubmit();
    }
  });

  form.addEventListener("submit", async function (e) {
    e.preventDefault();
    const text = textarea.value.trim();
    if (!text) return;

    addBubble("user", text);
    textarea.value = "";
    textarea.style.height = "auto";
    sendBtn.disabled = true;
    addTyping();

    try {
      const res = await fetch("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text }),
      });
      const data = await res.json();
      removeTyping();

      if (!res.ok) {
        addBubble("assistant", data.error || "Something went wrong. Please try again.");
      } else {
        addBubble("assistant", data.reply);
      }
    } catch (err) {
      removeTyping();
      addBubble("assistant", "Network error — is the Flask server running?");
    } finally {
      sendBtn.disabled = false;
      textarea.focus();
    }
  });

  scrollToBottom();
  textarea.focus();
})();
