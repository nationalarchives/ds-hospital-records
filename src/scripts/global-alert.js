import Cookies from "@nationalarchives/cookies";

const normaliseId = (id) => {
  const numericId = Number(id);
  if (/^\d+$/.test(id) && Number.isSafeInteger(numericId)) {
    return numericId;
  }
  return id;
};

const parseDismissals = (cookie, dismissed) => {
  try {
    const value = JSON.parse(decodeURIComponent(cookie));
    if (
      !Array.isArray(value) ||
      !value.every((id) => typeof id === "string" || Number.isSafeInteger(id))
    ) {
      throw new Error("Expected a list of notification IDs");
    }
    value.forEach((id) => dismissed.set(String(id), id));
  } catch (error) {
    // eslint-disable-next-line no-console -- Report invalid cookies without breaking dismissal.
    console.warn("Invalid dismissed notifications cookie:", error);
  }
};

const readDismissals = () => {
  const dismissed = new Map();
  document.cookie
    .split("; ")
    .filter((item) => item.startsWith("dismissed_notifications="))
    .forEach((item) =>
      parseDismissals(item.slice("dismissed_notifications=".length), dismissed),
    );
  return dismissed;
};

const saveDismissals = (cookies, dismissed, previousDismissals) => {
  document.cookie = "dismissed_notifications=; Path=/; Max-Age=0; SameSite=Lax";
  const cookieValue = JSON.stringify([...dismissed.values()].map(normaliseId));
  cookies.set("dismissed_notifications", cookieValue, { session: true });
  if (cookies.get("dismissed_notifications") === cookieValue) {
    return true;
  }
  if (previousDismissals.length) {
    document.cookie = `dismissed_notifications=${encodeURIComponent(JSON.stringify(previousDismissals))}; Path=/; SameSite=Lax`;
  }
  // eslint-disable-next-line no-console -- Keep failed cookie writes visible to developers.
  console.error("Failed to save dismissed notifications cookie.");
  return false;
};

const dismissAlert = (cookies, button) => {
  if (!cookies.preference("settings")) {
    return;
  }
  const dismissed = readDismissals();
  const previousDismissals = [...dismissed.values()];
  dismissed.set(button.value, button.value);
  if (saveDismissals(cookies, dismissed, previousDismissals)) {
    button.closest(".etna-global-alert").remove();
  }
};

export const initGlobalAlertDismissal = (cookies) => {
  const button = document.querySelector(".etna-global-alert__dismiss");
  if (!button) {
    return;
  }
  const cookieHandler = cookies ?? new Cookies();
  button.hidden = !cookieHandler.preference("settings");
  cookieHandler.on("changePreference", (preferences) => {
    if ("settings" in preferences) {
      button.hidden = !preferences.settings;
    }
  });
  button.addEventListener("click", () => dismissAlert(cookieHandler, button));
};
