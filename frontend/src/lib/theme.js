import { useEffect } from "react";

// racing-green status strip and warm page background while a green-header page is shown
export function useGreenTop(bg = "#f8f7f2") {
  useEffect(() => {
    const r = document.documentElement.style, b = document.body.style;
    r.setProperty("--ya-status", "#1f3a2e"); b.backgroundColor = bg;
    return () => { r.removeProperty("--ya-status"); b.backgroundColor = ""; };
  }, [bg]);
}
