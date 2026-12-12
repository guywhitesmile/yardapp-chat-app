let label;
// iPhone Safari has no vibrate API; toggling a hidden "switch" checkbox gives the system tap feel (iOS 18+).
export function haptic() {
  if (navigator.vibrate) { navigator.vibrate(12); return; }
  try {
    if (!label) {
      label = document.createElement("label");
      label.ariaHidden = "true";
      label.style.display = "none";
      const input = document.createElement("input");
      input.type = "checkbox";
      input.setAttribute("switch", "");
      label.appendChild(input);
      document.body.appendChild(label);
    }
    label.click();
  } catch { /* no haptics on this device */ }
}
