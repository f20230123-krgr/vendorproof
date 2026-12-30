// Runs before the page is drawn, so there is no flash of the wrong theme. "system" follows the computer's setting.
const themeQuery = matchMedia("(prefers-color-scheme: dark)");
const themeChoice = () => { try { return localStorage.getItem("theme") || "system"; } catch { return "system"; } };
function applyTheme() {
  const pick = themeChoice(), dark = pick === "dark" || (pick === "system" && themeQuery.matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}
themeQuery.addEventListener("change", applyTheme);
addEventListener("storage", applyTheme);
applyTheme();
function themePicker() {
  const label = document.createElement("label"), select = document.createElement("select");
  label.className = "theme"; label.append("Theme", select);
  for (const t of ["System", "Light", "Dark"]) select.append(new Option(t, t.toLowerCase()));
  select.value = themeChoice();
  select.addEventListener("change", () => { try { localStorage.setItem("theme", select.value); } catch { /* private mode: lasts until reload */ } applyTheme(); });
  return label;
}
